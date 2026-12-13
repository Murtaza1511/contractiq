"""Extraction code must not import gold labels or the evaluator."""

import ast
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1] / "src" / "contractiq"
GUARDED = (
    "api",
    "catalog",
    "config.py",
    "cost.py",
    "extraction",
    "identity.py",
    "ingestion",
    "logging.py",
    "ops",
    "parsing",
    "schema",
    "validation",
)
FORBIDDEN = ("contractiq.gold", "contractiq.evaluation")


def _imports(path: Path) -> list[str]:
    tree = ast.parse(path.read_text(encoding="utf-8"))
    found: list[str] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.Import):
            found.extend(alias.name for alias in node.names)
        elif isinstance(node, ast.ImportFrom) and node.module:
            found.append(node.module)
    return found


def test_extraction_modules_do_not_import_gold_or_evaluation() -> None:
    violations: list[str] = []
    for name in GUARDED:
        entry = ROOT / name
        files = [entry] if entry.is_file() else list(entry.rglob("*.py"))
        for path in files:
            for imported in _imports(path):
                if imported.startswith(FORBIDDEN):
                    violations.append(f"{path.relative_to(ROOT)} imports {imported}")
    assert violations == []
