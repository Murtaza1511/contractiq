"""CI and release-gate files. These tests do not call a provider."""

from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


def test_ci_workflow_is_least_privilege_and_has_no_secrets() -> None:
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "permissions:" in text
    assert "contents: read" in text
    assert "secrets." not in text
    assert "OPENROUTER_API_KEY" in text
    assert "pull_request_target" not in text
    assert "packages: write" not in text
    assert "id-token: write" not in text


def test_private_local_files_stay_ignored() -> None:
    ignored = (ROOT / ".gitignore").read_text(encoding="utf-8")
    dockerignored = (ROOT / ".dockerignore").read_text(encoding="utf-8")
    for name in (".env", "docker/staging.env", "docker/staging.worker.env", "data/", "experiments/"):
        assert name in ignored
    for name in (".env", "docker/staging.env", "docker/staging.worker.env", "data", "experiments"):
        assert name in dockerignored


def test_gitleaks_allowlist_does_not_exclude_source_directories() -> None:
    text = (ROOT / ".gitleaks.toml").read_text(encoding="utf-8")
    assert "src/" not in text
    assert "tests/" not in text
    assert "docs/" not in text
    assert "sk-or-phase16-dummy" in text


def test_production_lock_still_requires_hashes() -> None:
    text = (ROOT / "requirements.lock").read_text(encoding="utf-8")
    assert "--hash=sha256:" in text
    assert "pip install --require-hashes --no-deps -r requirements.lock" in text


def test_ci_scripts_do_not_upgrade_or_publish() -> None:
    audit = (ROOT / "scripts" / "ci" / "dependency_audit.py").read_text(encoding="utf-8")
    container = (ROOT / "scripts" / "ci" / "container_validate.sh").read_text(encoding="utf-8")
    assert "--fix" not in audit
    assert "docker push" not in container
    assert "OPENROUTER_API_KEY" not in container or "provider key" in container


def test_ci_installs_the_local_project_without_reinstalling_locked_dependencies() -> None:
    text = (ROOT / ".github" / "workflows" / "ci.yml").read_text(encoding="utf-8")
    assert "pip install --require-hashes --no-deps -r requirements.lock" in text
    assert "pip install --require-hashes --no-deps -r requirements-ci.lock" in text
    assert "pip install --no-deps --no-build-isolation ." in text
    lock = (ROOT / "requirements-ci.lock").read_text(encoding="utf-8")
    assert "setuptools==" in lock
    script = (ROOT / "scripts" / "ci" / "run_tests.sh").read_text(encoding="utf-8")
    assert "PYTHONPATH=" in script


def test_secret_scan_allows_only_manifests_and_the_sample_pdf() -> None:
    text = (ROOT / "scripts" / "ci" / "secret_scan.sh").read_text(encoding="utf-8")
    assert "data/manifests/" in text
    assert "demo/fixtures/lumen_harbor_services_agreement.pdf" in text
    assert "git ls-files -- data" in text
    assert "git ls-files -- '*.pdf'" in text
    assert ".env" in text
    assert "experiments" in text
