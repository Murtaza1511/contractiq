# Scheduled backups

The schedule is an operating-system job that runs one command. The observable result is `serving/backups/latest.json` plus the process exit code. A cron line by itself is not a successful backup.

## Command

```bash
python -m contractiq.ops.schedule
```

The process must have `CONTRACTIQ_DATA_DIR`, `CONTRACTIQ_SERVING_BUDGET_USD` is not required for this command, and `CONTRACTIQ_BACKUP_RETENTION` defaults to 7. The command prints `backup_status=ok` or `backup_status=failed` and exits 0 only after a completed directory has been published.

Each run:

1. Writes into `serving/backups/.<timestamp>.partial`.
2. Copies both SQLite databases with the SQLite backup API.
3. Copies blob files that sit inside `blobs/`, are not symlinks, and match `document_id` and `sha256`.
4. Runs `PRAGMA integrity_check` on both databases.
5. Sets the partial tree to `0700` / `0600`.
6. Renames the partial directory to `serving/backups/<timestamp>`.
7. Writes `latest.json` with `status`, `backup_id`, `finished_at`, and `error_type`.

The rename is the publication step. A crash before it leaves a dot-partial directory and does not replace the previous completed backup. `latest.json` then has `status` `failed` and `error_type` set to the exception class name, not to a message that could contain contract text.

Retention deletes older completed directories until the count matches the setting. It never deletes a directory when that would leave zero completed backups. Partial directories are not counted as completed.

## macOS launchd

Save this as `~/Library/LaunchAgents/com.contractiq.backup.plist` for the service account. Replace the paths. `WorkingDirectory` must be the checkout so the package imports.

```xml
<?xml version="1.0" encoding="UTF-8"?>
<!DOCTYPE plist PUBLIC "-//Apple//DTD PLIST 1.0//EN" "http://www.apple.com/DTDs/PropertyList-1.0.dtd">
<plist version="1.0">
<dict>
  <key>Label</key>
  <string>com.contractiq.backup</string>
  <key>ProgramArguments</key>
  <array>
    <string>/usr/bin/python3</string>
    <string>-m</string>
    <string>contractiq.ops.schedule</string>
  </array>
  <key>WorkingDirectory</key>
  <string>/opt/contractiq</string>
  <key>EnvironmentVariables</key>
  <dict>
    <key>CONTRACTIQ_DATA_DIR</key>
    <string>/var/lib/contractiq</string>
    <key>CONTRACTIQ_BACKUP_RETENTION</key>
    <string>7</string>
  </dict>
  <key>StartCalendarInterval</key>
  <dict>
    <key>Hour</key>
    <integer>2</integer>
    <key>Minute</key>
    <integer>15</integer>
  </dict>
  <key>StandardOutPath</key>
  <string>/var/lib/contractiq/serving/backups/schedule.out</string>
  <key>StandardErrorPath</key>
  <string>/var/lib/contractiq/serving/backups/schedule.err</string>
</dict>
</plist>
```

Use the virtualenv interpreter instead of `/usr/bin/python3` when the package is installed there. Load it with `launchctl bootstrap gui/$UID ~/Library/LaunchAgents/com.contractiq.backup.plist`.

After the first scheduled run, `latest.json` must contain `"status": "ok"`. If the plist is loaded and that file is missing or `failed`, the schedule is not healthy.

## cron

```cron
15 2 * * * cd /opt/contractiq && CONTRACTIQ_DATA_DIR=/var/lib/contractiq /opt/contractiq/.venv/bin/python -m contractiq.ops.schedule
```

Cron mail and the shell status show the exit code. Still read `latest.json` before treating the night as successful. A command that did not run leaves the previous file in place, so also check `finished_at` against the expected window. `python -m contractiq.ops.health` reports `backup_age_seconds`.
