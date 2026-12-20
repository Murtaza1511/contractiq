"""S3-compatible object store using signed HTTP requests. No public ACLs are set."""

from __future__ import annotations

import hashlib
import hmac
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import quote, urlparse
from xml.etree import ElementTree

import httpx

from contractiq.security.tls import TlsConfigError, require_https_endpoint
from contractiq.storage.base import ObjectStat, StorageError, sha256_file, validate_object_key
from contractiq.storage.credentials import S3CredentialProvider, StaticS3CredentialProvider

_CHUNK = 1024 * 1024


class S3ObjectStore:
    def __init__(
        self,
        *,
        endpoint: str,
        bucket: str,
        access_key: str = "",
        secret_key: str = "",
        session_token: str = "",
        credential_provider: S3CredentialProvider | None = None,
        region: str = "us-east-1",
        timeout_s: float = 30.0,
        sse: str = "",
        kms_key_id: str = "",
        require_tls: bool = False,
    ) -> None:
        if not endpoint or not bucket:
            raise StorageError("S3-compatible storage requires endpoint, bucket, and credentials")
        if credential_provider is None:
            if not access_key or not secret_key:
                raise StorageError("S3-compatible storage requires endpoint, bucket, and credentials")
            credential_provider = StaticS3CredentialProvider(
                access_key,
                secret_key,
                session_token or None,
            )
        if sse and sse not in {"AES256", "aws:kms"}:
            raise StorageError("S3 server-side encryption must be AES256 or aws:kms")
        if sse == "aws:kms" and not kms_key_id:
            raise StorageError("SSE-KMS requires a key id")
        try:
            require_https_endpoint(endpoint, require_tls=require_tls)
        except TlsConfigError as exc:
            raise StorageError(str(exc)) from exc
        self.endpoint = endpoint.rstrip("/")
        self.bucket = bucket
        self._credentials = credential_provider
        self.region = region
        self.timeout_s = timeout_s
        self.sse = sse
        self.kms_key_id = kms_key_id
        self.require_tls = require_tls

    def put_file(self, key: str, source: Path) -> ObjectStat:
        validate_object_key(key)
        digest, size = sha256_file(source)
        url = self._url(key)
        headers = self._signed_headers(
            "PUT",
            url,
            payload_hash=digest,
            content_type="application/pdf",
            content_length=size,
            private_acl=True,
            sse=True,
        )
        try:
            with source.open("rb") as handle:
                response = httpx.request("PUT", url, content=handle, headers=headers, timeout=self.timeout_s)
        except httpx.HTTPError as exc:
            raise StorageError("S3-compatible storage is unavailable") from exc
        if response.status_code not in {200, 201}:
            raise StorageError("object upload failed")
        return ObjectStat(key=key, byte_size=size, sha256=digest)

    def get_bytes(self, key: str) -> bytes:
        chunks: list[bytes] = []
        for chunk in self._iter_object(key):
            chunks.append(chunk)
        return b"".join(chunks)

    def download(self, key: str, destination: Path) -> ObjectStat:
        digest = hashlib.sha256()
        size = 0
        with destination.open("wb") as handle:
            for chunk in self._iter_object(key):
                handle.write(chunk)
                digest.update(chunk)
                size += len(chunk)
        return ObjectStat(key=key, byte_size=size, sha256=digest.hexdigest())

    def head(self, key: str) -> ObjectStat | None:
        response = self._request("HEAD", key)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise StorageError("object metadata could not be read")
        size = int(response.headers.get("content-length") or "0")
        return ObjectStat(key=key, byte_size=size)

    def encryption_status(self, key: str) -> str | None:
        """Return the provider encryption header when present. This is not a bucket-policy proof."""
        response = self._request("HEAD", key)
        if response.status_code == 404:
            return None
        if response.status_code != 200:
            raise StorageError("object metadata could not be read")
        value = response.headers.get("x-amz-server-side-encryption")
        return value

    def delete(self, key: str) -> None:
        response = self._request("DELETE", key)
        if response.status_code not in {200, 204, 404}:
            raise StorageError("object delete failed")

    def exists(self, key: str) -> bool:
        return self.head(key) is not None

    def ping(self) -> None:
        response = self._request("HEAD", key=None, bucket_only=True)
        if response.status_code not in {200, 204}:
            raise StorageError("S3-compatible bucket is not available")

    def ensure_bucket(self) -> None:
        """Create the private bucket in a disposable test service. Production buckets are pre-provisioned."""
        response = self._request("PUT", key=None, bucket_only=True)
        if response.status_code not in {200, 201, 409}:
            listed = self._request("HEAD", key=None, bucket_only=True)
            if listed.status_code not in {200, 204}:
                raise StorageError(
                    "S3-compatible bucket could not be created "
                    f"(put={response.status_code}, head={listed.status_code})"
                )

    def list_keys(self, prefix: str) -> list[str]:
        validate_object_key(prefix.rstrip("/") or prefix)
        # Scality S3 Server implements the legacy list API. AWS ListObjectsV2 remains unvalidated.
        url = f"{self._url(None)}?prefix={quote(prefix, safe='/')}"
        headers = self._signed_headers("GET", url, payload_hash=hashlib.sha256(b"").hexdigest())
        try:
            response = httpx.get(url, headers=headers, timeout=self.timeout_s)
        except httpx.HTTPError as exc:
            raise StorageError("S3-compatible storage is unavailable") from exc
        if response.status_code != 200:
            raise StorageError("object listing failed")
        keys: list[str] = []
        try:
            root = ElementTree.fromstring(response.content)
        except ElementTree.ParseError as exc:
            raise StorageError("object listing failed") from exc
        for node in root.iter():
            if node.tag.endswith("Key") and node.text:
                keys.append(node.text)
        return keys

    def unsigned_get_status(self, key: str) -> int:
        """Return the status of an unauthenticated GET. Private buckets must refuse this."""
        validate_object_key(key)
        url = self._url(key)
        response = httpx.get(url, timeout=self.timeout_s)
        return response.status_code

    def _iter_object(self, key: str):
        validate_object_key(key)
        url = self._url(key)
        headers = self._signed_headers("GET", url, payload_hash=hashlib.sha256(b"").hexdigest())
        try:
            with httpx.stream("GET", url, headers=headers, timeout=self.timeout_s) as response:
                if response.status_code == 404:
                    raise StorageError("object is missing")
                if response.status_code != 200:
                    raise StorageError("object download failed")
                for chunk in response.iter_bytes(_CHUNK):
                    if chunk:
                        yield chunk
        except httpx.HTTPError as exc:
            raise StorageError("S3-compatible storage is unavailable") from exc

    def _request(
        self,
        method: str,
        key: str | None,
        *,
        bucket_only: bool = False,
    ) -> httpx.Response:
        if key is not None:
            validate_object_key(key)
        url = self._url(None if bucket_only else key)
        headers = self._signed_headers(method, url, payload_hash=hashlib.sha256(b"").hexdigest())
        try:
            return httpx.request(method, url, headers=headers, timeout=self.timeout_s)
        except httpx.HTTPError as exc:
            raise StorageError("S3-compatible storage is unavailable") from exc

    def _url(self, key: str | None) -> str:
        if key is None:
            return f"{self.endpoint}/{self.bucket}"
        encoded = "/".join(quote(part, safe="") for part in key.split("/"))
        return f"{self.endpoint}/{self.bucket}/{encoded}"

    def _signed_headers(
        self,
        method: str,
        url: str,
        *,
        payload_hash: str,
        content_type: str | None = None,
        content_length: int | None = None,
        private_acl: bool = False,
        sse: bool = False,
    ) -> dict[str, str]:
        credentials = self._credentials.resolve()
        parsed = urlparse(url)
        now = datetime.now(UTC)
        amz_date = now.strftime("%Y%m%dT%H%M%SZ")
        date_stamp = now.strftime("%Y%m%d")
        headers = {
            "host": parsed.netloc,
            "x-amz-content-sha256": payload_hash,
            "x-amz-date": amz_date,
        }
        if credentials.token:
            headers["x-amz-security-token"] = credentials.token
        if content_type:
            headers["content-type"] = content_type
        if content_length is not None:
            headers["content-length"] = str(content_length)
        if private_acl:
            headers["x-amz-acl"] = "private"
        if sse and self.sse:
            headers["x-amz-server-side-encryption"] = self.sse
            if self.sse == "aws:kms":
                headers["x-amz-server-side-encryption-aws-kms-key-id"] = self.kms_key_id
        signed_header_names = ";".join(sorted(headers))
        canonical_headers = "".join(f"{name}:{headers[name]}\n" for name in sorted(headers))
        canonical_uri = parsed.path or "/"
        canonical_query = _canonical_query(parsed.query)
        canonical_request = "\n".join(
            [method, canonical_uri, canonical_query, canonical_headers, signed_header_names, payload_hash]
        )
        scope = f"{date_stamp}/{self.region}/s3/aws4_request"
        string_to_sign = "\n".join(
            [
                "AWS4-HMAC-SHA256",
                amz_date,
                scope,
                hashlib.sha256(canonical_request.encode()).hexdigest(),
            ]
        )
        signing_key = _signing_key(credentials.secret_key, date_stamp, self.region)
        signature = hmac.new(signing_key, string_to_sign.encode(), hashlib.sha256).hexdigest()
        headers["authorization"] = (
            f"AWS4-HMAC-SHA256 Credential={credentials.access_key}/{scope}, "
            f"SignedHeaders={signed_header_names}, Signature={signature}"
        )
        return headers


def _canonical_query(query: str) -> str:
    if not query:
        return ""
    pairs = []
    for item in query.split("&"):
        if not item:
            continue
        name, _, value = item.partition("=")
        pairs.append((quote(name, safe="-_.~"), quote(value, safe="-_.~")))
    pairs.sort()
    return "&".join(f"{name}={value}" for name, value in pairs)


def _signing_key(secret: str, date_stamp: str, region: str) -> bytes:
    def _hmac(key: bytes, message: str) -> bytes:
        return hmac.new(key, message.encode(), hashlib.sha256).digest()

    date_key = _hmac(("AWS4" + secret).encode(), date_stamp)
    region_key = _hmac(date_key, region)
    service_key = _hmac(region_key, "s3")
    return _hmac(service_key, "aws4_request")


def parse_error_code(body: bytes) -> str | None:
    try:
        root = ElementTree.fromstring(body)
    except ElementTree.ParseError:
        return None
    node = root.find("Code")
    return None if node is None else node.text
