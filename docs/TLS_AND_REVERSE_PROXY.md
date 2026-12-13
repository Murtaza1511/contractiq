# TLS and reverse proxy

Phase 11 places Caddy in front of the API on one machine. The certificate is Caddy's local internal CA. No public certificate was requested, and the host ports are bound to loopback.

## Choice

Caddy 2.10.2 (`sha256:c3d7ee5d2b11f9dc54f947f68a734c84e9c9666c92c88a7f30b9cba5da182adb`) issues a local certificate for `contractiq.localhost` with `tls internal`. Nginx would require a separate local CA and more configuration for the same loopback test. Caddy was the smaller addition. The image is pinned by digest. The site config is `docker/Caddyfile`, mounted read-only.

`contractiq.localhost` resolves to `127.0.0.1` through the `.localhost` name. The machine was not placed on the public internet.

## What the proxy does

- HTTP on port 8080 returns `301` to `https://contractiq.localhost:8443` with the same path and query.
- HTTPS on port 8443 terminates TLS and reverse-proxies to `api:8000`.
- Response headers set HSTS (`max-age=31536000`), `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, and `Content-Security-Policy: default-src 'none'`. The `Server` header is removed.
- Request body limit in the adapted config is `max_size` 64000000 (64 decimal megabytes).
- Timeouts: read body 30s, read header 10s, write 30s, idle 60s, upstream dial 3s, upstream response header 30s.
- The Caddy admin endpoint is off.

`auto_https` stays on. Turning it off disables certificate issuance even when `tls internal` is set, and HTTPS then fails inside the handshake. With `auto_https` left on, Caddy also opens port 80 inside the container for its own redirect. That port is not published.

The API still listens on `0.0.0.0:8000` inside its network namespace. Compose does not publish it. The worker is on the `egress` network and has no listener. `storage-init` uses `network_mode: none`.

## How the proxy process starts

The official binary is `/usr/bin/caddy`, owned by uid 1001, with file capability `cap_net_bind_service=ep`. `cap_drop: ALL` plus `no-new-privileges` cannot execute that file (`operation not permitted`). The Compose command copies it to `/tmp/caddy` and execs the copy. The copy has no file capability. The proxy tmpfs is `mode=1777,exec`. A default noexec tmpfs fails with `Permission denied`.

The proxy container therefore runs as root with every capability dropped, a read-only root, and no new privileges. The API and the worker stay uid 10001. Installing the local CA into the container trust store fails because the root filesystem is read-only (`failed to execute tee`). Clients pass the certificate file instead.

## Operator commands

Start the stack, then copy the local root:

```bash
docker compose up -d
docker compose cp proxy:/data/caddy/pki/authorities/local/root.crt /tmp/contractiq-caddy-root.crt
curl -fsS -o /dev/null -D - http://contractiq.localhost:8080/health
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/health
curl -fsS --cacert /tmp/contractiq-caddy-root.crt https://contractiq.localhost:8443/ready
```

The host trust store is left unchanged. `curl` without `--cacert` does not trust this CA.

## Validation on 13 December 2026

Observed with the stack running and the certificate file above:

- `GET http://contractiq.localhost:8080/health` returned `301` to `https://contractiq.localhost:8443/health`. The response had no `Server` header.
- `GET https://contractiq.localhost:8443/health` with that CA returned `{"status":"ok"}`.
- `GET https://contractiq.localhost:8443/ready` returned `{"status":"ready"}`.
- The HTTPS response included `strict-transport-security`, `x-content-type-options: nosniff`, `x-frame-options: DENY`, `referrer-policy: no-referrer`, `content-security-policy: default-src 'none'`, and `via: 1.1 Caddy`.
- `HEAD /health` returned `405` with `allow: GET`. The route is GET-only. The proxy still forwarded it.
- An authenticated `POST` of 70,000,000 bytes to `/api/v1/documents` returned `413` with an empty body. That is the proxy limit. The API's own cap remains 64 MiB (`67108864`) for any request that reaches the upload reader.
- `curl` to `127.0.0.1:8000` was refused while the stack was up.
- The worker container had no published ports. `docker inspect` showed the API volume and the worker volume both as `contractiq_contractiq-data`.

Public health responses stay `{"status": ...}`. Operator detail is `python -m contractiq.ops.health` inside the data directory.
