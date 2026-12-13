#!/bin/sh
# Own only the designated data mount, then prepare it as the service account.
set -eu
data=/var/lib/contractiq
if [ "${CONTRACTIQ_DATA_DIR:-/var/lib/contractiq}" != "$data" ]; then
  echo "storage_init=refused" >&2
  exit 1
fi
if [ -L "$data" ] || [ ! -d "$data" ]; then
  echo "storage_init=refused" >&2
  exit 1
fi
chown contractiq:contractiq "$data"
chmod 755 "$data"
exec setpriv --reuid=contractiq --regid=contractiq --init-groups --inh-caps=-all \
  /bin/sh -c 'umask 077; exec python -m contractiq.ops.permissions prepare'
