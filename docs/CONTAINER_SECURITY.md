# Container security

The API and worker containers use the settings below. They were read back with `docker inspect` on this machine.

| Control | Setting |
| --- | --- |
| User | `10001:10001` (`contractiq`) |
| Root filesystem | read-only |
| Writable paths | the data volume and a `/tmp` tmpfs |
| Capabilities | `cap_drop: ALL` |
| Privilege | `privileged: false`, `no-new-privileges:true` |
| PID limit | 256 |
| Memory | 1 GiB |
| CPU | 1 |
| Published ports | `127.0.0.1:8080` and `127.0.0.1:8443` on the proxy only |
| Docker socket | not mounted |

The worker has no published port and no listener. It is on the `egress` network. The API is on the `proxy` network and is not published to the host. Secrets are not build arguments and are not copied from `.env`. The image has no `/app/.env`. `pip` is removed from the runtime virtualenv after the hashed install.

The proxy container runs as root with `cap_drop: ALL` because the upstream Caddy binary has a file capability that cannot be executed after that drop. The process that serves traffic is a copy on `/tmp` with no file capability. See `docs/TLS_AND_REVERSE_PROXY.md`.

`storage-init` is the exception. It runs as root with `CHOWN`, `DAC_OVERRIDE`, `FOWNER`, `SETUID`, and `SETGID`, drops those capabilities with `setpriv`, and exits. It refuses any data directory other than `/var/lib/contractiq`.

## Compose is not a secret store

`docker/staging.worker.env` is a gitignored file on the host. Compose puts it into the worker environment. That is not encryption, not an access-controlled secret, and not a substitute for a deployment secret manager. Anyone who can read the file or inspect the running container can read the placeholder, and later the real key if you replace it.

Do not interpolate `OPENROUTER_API_KEY` from the repository `.env`. Compose uses that file for `${...}` substitution, and this repository's `.env` is a local credential file. The Compose project references only `docker/staging.env` and `docker/staging.worker.env`.

## Limits

- Host root can read the named volume.
- TLS is the local Caddy CA on loopback. It is not a public certificate. FileVault is off, so the volume is not encrypted at rest. See `docs/ENCRYPTION_AT_REST.md`.
- The root filesystem being read-only does not encrypt SQLite or the blobs.
- A compromised worker can still open the provider key in its own environment.
- This stack is one machine. It is not a public deployment.
