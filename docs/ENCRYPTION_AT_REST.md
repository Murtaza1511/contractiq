# Encryption at rest

Status: design and host procedure. Unverified. This phase did not enable FileVault, did not create a LUKS volume, did not encrypt a backup archive, and did not add SQLCipher.

`fdesetup status` on this Mac on 13 December 2026 printed `FileVault is Off.` Docker named volumes live in the Docker Desktop disk image on that host disk. Those volumes are not encrypted by ContractIQ.

## Threat model

The data to protect is the serving SQLite files (jobs, API-key hashes, budget ledger, extraction JSON), the original PDF blobs, and backup archives.

| Attacker | What host encryption changes |
| --- | --- |
| Someone with the powered-off disk or a stolen laptop that is locked | FileVault or LUKS, if enabled and if the key is not stored on the disk, stops offline reading. |
| Host root, the Docker daemon, or the unlocked desktop session | The volume is unlocked. They can read SQLite, blobs, backups, and a running worker's provider key. |
| A copy of a backup on another disk | Host encryption does not cover that copy. The archive needs its own key. |
| The ContractIQ uid 10001 process | It must read the database and the blobs to serve jobs. Encryption of the open files does not hide them from that process. |

SQLCipher would encrypt pages inside the database file and would require a migration and a key in the API and worker environment. A stolen unlocked host would still see the key. This phase does not add it.

## Host setup (unverified)

On this Mac, the operator enables FileVault and stores the recovery key outside the machine:

```bash
fdesetup status
sudo fdesetup enable
```

The recovery key is printed once. Put it in an offline store. After a reboot, the disk stays encrypted until an account unlocks it. Docker volumes on that disk are then covered only in the powered-off or locked state.

On a Linux host, the equivalent is a LUKS volume for the Docker data root (`/var/lib/docker` or the data-root from `docker info`), unlocked at boot with a key that is not sitting in the same volume. This machine is macOS, so that layout was not created here.

ContractIQ does not change directory modes on the parent of the data directory. The container init still only prepares `/var/lib/contractiq`.

## Backup encryption (unverified)

Host encryption does not follow a backup that is copied to another disk. After `python -m contractiq.ops.schedule` succeeds, encrypt the completed backup directory as one archive and delete the plaintext copy if the destination is outside the encrypted disk.

Using `age`, which was not installed or run in this phase:

```bash
tar -C /var/lib/contractiq/serving/backups -cf - 20261213T045549125549Z \
  | age -r AGE-RECIPIENT -o /secure/contractiq-20261213T045549125549Z.tar.age
```

The recipient identity stays offline, separate from the FileVault recovery key. Rotation means a new recipient and a new archive of the latest completed backup. Old archives stay readable with the previous identity until their retention ends. Losing the identity loses those archives. ContractIQ cannot reconstruct a backup from the provider.

Restore decrypts into an empty directory on the encrypted disk, then `restore_serving` copies into an empty serving directory. The procedure in `docs/ROLLBACK_PROCEDURE.md` still applies after decryption.

## Key rotation and recovery

- FileVault: `sudo fdesetup changerecovery` rotates the recovery key. Applications do not restart. The new key replaces the offline copy.
- Backup identity: generate a new age identity, encrypt the newest completed backup to it, and keep the old identity until the old archives are destroyed.
- Serving API keys are independent. Rotate them with `create-key` and `revoke-key`. That does not re-encrypt SQLite.
- The provider key is rotated at OpenRouter, written into `docker/staging.worker.env`, and applied by recreating the worker. The API does not receive it.

## What remains true after encryption is enabled

An unlocked machine still lets host root read contracts and results. A process running as the service user still reads the blobs it is asked to extract. Encryption at rest is not a substitute for tenant isolation, the serving budget, or keeping the published ports on loopback.
