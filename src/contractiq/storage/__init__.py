"""Provider-neutral object storage. API routes do not construct bucket keys."""

from contractiq.storage.base import ObjectStat, ObjectStore, StorageError, validate_object_key
from contractiq.storage.factory import open_object_store
from contractiq.storage.local import LocalObjectStore
from contractiq.storage.s3 import S3ObjectStore

__all__ = [
    "LocalObjectStore",
    "ObjectStat",
    "ObjectStore",
    "S3ObjectStore",
    "StorageError",
    "open_object_store",
    "validate_object_key",
]
