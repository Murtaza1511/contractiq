#!/bin/sh
# Runtime entrypoint. The process is already the service account.
set -eu
umask 077
exec "$@"
