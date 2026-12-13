"""Load a versioned prompt file and fill field blocks from the catalog.

Field definitions are not stored in this module. The markdown file carries
the instructions and the field template. The catalog supplies the text.
"""

import hashlib
from dataclasses import dataclass
from pathlib import Path

from contractiq.catalog.fields import FieldSpec

_HEADINGS = ("System", "User", "Field")


@dataclass(frozen=True)
class PromptTemplate:
    version: str
    system: str
    user: str
    field: str
    path: Path
    content_sha1: str = ""


def repository_root() -> Path:
    return Path(__file__).resolve().parents[3]


def prompt_path(version: str, root: Path | None = None) -> Path:
    return (root or repository_root()) / "prompts" / "extraction" / f"{version}.md"


def lexicon_path(version: str, root: Path | None = None) -> Path:
    return (root or repository_root()) / "prompts" / "extraction" / f"{version}_lexicon.json"


def load_prompt(version: str, root: Path | None = None) -> PromptTemplate:
    path = prompt_path(version, root)
    if not path.is_file():
        raise FileNotFoundError(path)
    raw = path.read_bytes()
    sections = _sections(raw.decode("utf-8"))
    missing = [name for name in _HEADINGS if not sections.get(name, "").strip()]
    if missing:
        raise ValueError(f"{path.name} is missing sections {missing}")
    return PromptTemplate(
        version=version,
        system=sections["System"].strip(),
        user=sections["User"].strip(),
        field=sections["Field"].strip(),
        path=path,
        content_sha1=hashlib.sha1(raw).hexdigest(),
    )


def render_fields(template: PromptTemplate, fields: list[FieldSpec]) -> str:
    blocks: list[str] = []
    for spec in fields:
        blocks.append(
            template.field.replace("{{field_id}}", spec.field_id)
            .replace("{{task}}", spec.task.value)
            .replace("{{description}}", spec.description)
            .replace("{{answer_format}}", spec.answer_format)
            .replace("{{notes}}", spec.notes or "none")
        )
    return "\n\n".join(blocks)


def render_user(template: PromptTemplate, fields: list[FieldSpec], contract_text: str) -> str:
    return (
        template.user.replace("{{fields}}", render_fields(template, fields)).replace(
            "{{contract}}", contract_text
        )
    )


def _sections(text: str) -> dict[str, str]:
    current: str | None = None
    chunks: dict[str, list[str]] = {name: [] for name in _HEADINGS}
    for line in text.splitlines():
        if line.startswith("# "):
            heading = line[2:].strip()
            current = heading if heading in chunks else None
            continue
        if current is not None:
            chunks[current].append(line)
    return {name: "\n".join(lines).strip() for name, lines in chunks.items()}
