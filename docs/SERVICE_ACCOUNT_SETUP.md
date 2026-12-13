# Service account setup

The serving tree must be owned by one account and unreadable by other local users. ContractIQ does not create operating-system users and does not change ownership. Changing ownership needs root, and the process must not `chown` a directory it was merely pointed at.

## Account

Create a dedicated account with the operating system's own tools, for example a user named `contractiq` whose shell cannot be used for interactive login. Do not run the API or the worker as a personal login. Do not point `CONTRACTIQ_DATA_DIR` at a home directory used for other work.

Create the parent directory yourself, give it to that account, and leave its mode alone if other people must not have it rewritten by this program. The setup command does not create that parent, does not change its mode, and does not `chown` anything.

```bash
sudo mkdir -p /var/lib/contractiq
sudo chown contractiq:staff /var/lib/contractiq
```

Mode `0755` on the parent lets other users traverse to the name `serving`. The serving directory itself is `0700`, so they cannot list or open it. Set the parent to `0700` yourself when the parent should be invisible too. The application will not do that.

Then, as that account:

```bash
export CONTRACTIQ_DATA_DIR=/var/lib/contractiq
export CONTRACTIQ_SERVICE_USER=contractiq
export CONTRACTIQ_SERVING_BUDGET_USD=2
python -m contractiq.ops.permissions prepare
python -m contractiq.ops.permissions check
```

`prepare` creates only:

- `$CONTRACTIQ_DATA_DIR/serving` at mode `0700`
- `serving/blobs` at mode `0700`
- `serving/backups` at mode `0700`

Existing `serving.sqlite` and `documents.sqlite` files, including WAL and SHM sidecars, are set to `0600` when they are regular files. Symlinks are rejected. The worker sets its umask to `077` before it creates new database files.

## What fails closed

The worker exits before it constructs a provider client when any of these are true:

- `CONTRACTIQ_SERVICE_USER` is set and `getpass.getuser()` is a different name. Leave the variable empty for a local checkout. Set it on a host that has the account.
- `serving`, `blobs`, or `backups` is missing, is a symlink, is not owned by the current uid, or allows group or other access.
- A SQLite file in that directory is a symlink or allows group or other access.

`permissions check` reports the same conditions. Neither command changes a directory outside `serving/`.

## What this does not do

- It does not install a launch daemon.
- It does not encrypt the disk.
- It does not prove that a compromised root user is kept out. Root can still read the tree.
- It does not move an existing data directory. Copy with the backup command, restore as the service account, then `prepare` again.
