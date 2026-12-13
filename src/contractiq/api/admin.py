"""Local administration. The plaintext API key is printed once and is not stored."""

import argparse
from datetime import UTC, datetime
from pathlib import Path

from contractiq.api.executor import reconcile_job
from contractiq.api.store import ServingStore
from contractiq.config import get_settings
from contractiq.ingestion.store import DocumentRepository
from contractiq.parsing.pypdfium_parser import PdfiumParser


def main(argv: list[str] | None = None) -> None:
    parser = argparse.ArgumentParser(description="Administer ContractIQ API keys and uncertain jobs.")
    sub = parser.add_subparsers(dest="command", required=True)
    create = sub.add_parser("create-key", help="Print a new API key once.")
    create.add_argument("--tenant", required=True)
    create.add_argument("--label", required=True)
    revoke = sub.add_parser("revoke-key", help="Revoke a key by its id.")
    revoke.add_argument("--key-id", required=True)
    sub.add_parser("recover", help="Expire leases. Uncertain provider calls are not queued again.")
    reconcile = sub.add_parser("reconcile", help="Finish one uncertain job from a stored response.")
    reconcile.add_argument("--job-id", required=True)
    reconcile.add_argument("--generation-id", default=None)
    args = parser.parse_args(argv)
    settings = get_settings()
    root = settings.data_dir / "serving"
    store = ServingStore(root / "serving.sqlite")
    if args.command == "create-key":
        key_id, plaintext = store.create_key(args.tenant, args.label)
        print(f"key_id={key_id}")
        print(f"api_key={plaintext}")
        return
    if args.command == "revoke-key":
        store.revoke_key(args.key_id)
        print(f"revoked={args.key_id}")
        return
    if args.command == "recover":
        actions = store.recover(now=datetime.now(UTC))
        for action in actions:
            print(action)
        print(f"recovered={len(actions)}")
        return
    documents = DocumentRepository(root / "documents.sqlite", root / "blobs")
    reconcile_job(
        args.job_id,
        store=store,
        documents=documents,
        settings=settings,
        parser=PdfiumParser(),
        expected_generation_id=args.generation_id,
    )
    print(f"reconciled={args.job_id}")


def serving_root(data_dir: Path) -> Path:
    return data_dir / "serving"


if __name__ == "__main__":
    main()
