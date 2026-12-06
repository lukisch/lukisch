from __future__ import annotations

from pathlib import Path

from tools.check_profile_health import (
    check_badges,
    check_bilingual_parity_and_dates,
    check_local_assets,
    extract_github_repo_slugs,
)

REPO_ROOT = Path(__file__).resolve().parent.parent


def test_current_repository_passes_offline_health_checks() -> None:
    assert check_local_assets(REPO_ROOT) == []
    assert check_badges(REPO_ROOT) == []
    assert check_bilingual_parity_and_dates(REPO_ROOT) == []


def test_open_ocean_and_core_public_ecosystem_present_across_docs() -> None:
    readme_en = (REPO_ROOT / "README.md").read_text(encoding="utf-8")
    readme_de = (REPO_ROOT / "README_de.md").read_text(encoding="utf-8")
    llms_txt = (REPO_ROOT / "llms.txt").read_text(encoding="utf-8")

    expected_public = {
        "ellmos-ai/open-ocean",
        "ellmos-ai/bach",
        "ellmos-ai/ellmos-system-gui",
        "ellmos-ai/ocean-resources",
        "ellmos-ai/ellmos-scheduler",
        "ellmos-ai/agents-heart",
        "ellmos-ai/doc-keeper",
        "ellmos-ai/ellmos-tray",
        "dev-bricks/githubbot-core",
        "dev-bricks/automation-master",
        "file-bricks/absorber",
        "research-line/eth-dependency-atlas",
    }
    for doc_name, text in (("README.md", readme_en), ("README_de.md", readme_de), ("llms.txt", llms_txt)):
        slugs = extract_github_repo_slugs(text)
        missing = expected_public - slugs
        assert not missing, f"{doc_name} missing public repos: {sorted(missing)}"
        assert "research-line/rfep-framework" not in slugs, f"{doc_name} still lists archived rfep-framework"


def test_bilingual_parity_detects_link_and_date_drift(tmp_path: Path) -> None:
    (tmp_path / "README.md").write_text(
        "<!-- last-checked: 2026-12-06 -->\nhttps://github.com/ellmos-ai/open-ocean\n",
        encoding="utf-8",
    )
    (tmp_path / "README_de.md").write_text(
        "<!-- last-checked: 2026-11-02 -->\nhttps://github.com/ellmos-ai/bach\n",
        encoding="utf-8",
    )
    (tmp_path / "llms.txt").write_text("- Last checked: 2026-12-06\n", encoding="utf-8")

    errors = check_bilingual_parity_and_dates(tmp_path)
    assert any("nur in README.md" in e for e in errors)
    assert any("nur in README_de.md" in e for e in errors)
    assert any("Inkonsistente Prüfzeitstempel" in e for e in errors)
