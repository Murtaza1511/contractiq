# Blob garbage collection

`python -m contractiq.ops.blobs` lists blob files that the document index does not reference. The default is a dry run. Deletion requires `--delete`.

An upload that passes the size check and then fails a quota can leave a content-addressed PDF that no document row owns. Abandoned upload temp files (`.upload-*.pdf`) and partial writes (`.{64 hex}.pdf.partial`) can also remain if the process stops before the rename. Those are the files this command is for.

## Rules

- A regular file named `{64 hex}.pdf` is a candidate when that hash is neither a `document_id` nor a `sha256` in `documents`.
- A temp or partial name is a candidate when its age is greater than `CONTRACTIQ_BLOB_GRACE_SECONDS` (default 3600).
- Newer temp files are left in place so an upload that is still writing is not removed.
- Symlinks are counted and skipped. They are not followed and not deleted.
- A path that resolves outside the blob directory is skipped.
- Any other name is ignored.
- If `documents.sqlite` cannot be opened, the command raises `BlobGcError` and deletes nothing.
- Immediately before `os.remove`, the command reads the index again. A hash that gained a row is kept.
- The report lists the file name, byte size, and kind. It does not read PDF bytes into the report.

The CLI prints one JSON object. `dry_run` is true unless `--delete` is present.

```bash
python -m contractiq.ops.blobs
python -m contractiq.ops.blobs --delete
```

Inside Compose, with the stack able to read the volume:

```bash
docker compose exec -T worker python -m contractiq.ops.blobs
```

Run the dry run first. `--delete` is the operator confirmation.

## Tests

`tests/test_phase11_operations.py::test_orphan_cleanup_is_dry_by_default_and_keeps_referenced_blobs` uses a temporary database and blob directory. The dry run deleted nothing. The confirmed delete removed an old unreferenced hash file and an old partial. It left a referenced blob, a recent temp file, a symlink, and the file outside the directory that the symlink pointed at. The report did not contain the sentinel bytes written into the files.
