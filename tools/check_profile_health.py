#!/usr/bin/env python3
"""check_profile_health.py — Validiert Profil-Vollständigkeit, Asset-Integrität, Badges und Repo-Index von lukisch/lukisch."""

from __future__ import annotations

import json
import logging
import os
import re
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path

logger = logging.getLogger(__name__)


def check_local_assets(repo_root: Path) -> list[str]:
    errors = []
    for doc in ["README.md", "README_de.md"]:
        readme_path = repo_root / doc
        if not readme_path.exists():
            errors.append(f"{doc} existiert nicht!")
            continue

        content = readme_path.read_text(encoding="utf-8", errors="replace")

        # Finde alle relativen Asset-Pfade wie src="assets/..." oder (assets/...)
        asset_refs = re.findall(r'(?:src=["\']|\]\()((?:assets/[^"\'\)]+))', content)
        for ref in asset_refs:
            target = repo_root / ref
            if not target.exists():
                errors.append(f"Fehlendes Asset in {doc}: {ref}")
            elif target.stat().st_size == 0:
                errors.append(f"Leeres Asset in {doc}: {ref}")

    return errors


def check_badges(repo_root: Path) -> list[str]:
    """Validiert Shield-Badges und lokale SVG-Badges in README.md und README_de.md."""
    errors = []
    for doc in ["README.md", "README_de.md"]:
        readme_path = repo_root / doc
        if not readme_path.exists():
            errors.append(f"{doc} existiert nicht!")
            continue

        content = readme_path.read_text(encoding="utf-8", errors="replace")

        # 1. Prüfe img.shields.io Badges
        shields = re.findall(r'https://img\.shields\.io/badge/([^"\'\s>]+)', content)
        for badge in shields:
            # Format ist typischerweise label-message-color
            parts = badge.split("?")[0].split("-")
            if len(parts) < 2:
                errors.append(f"Ungültige Shield-Badge-Syntax in {doc}: {badge}")

    # 2. Prüfe lokale Badge-Assets
    badge_assets = list((repo_root / "assets").glob("badge-*.svg"))
    if not badge_assets:
        errors.append("Keine lokalen badge-*.svg Dateien in assets/ gefunden.")
    else:
        for b in badge_assets:
            if b.stat().st_size == 0:
                errors.append(f"Badge-Datei ist leer: {b.name}")

    return errors


def extract_github_repo_slugs(text: str) -> set[str]:
    """Extrahiert normalisierte owner/repo-Slugs aus GitHub-URLs eines Dokuments."""
    raw = re.findall(r"https://github\.com/([A-Za-z0-9_.-]+/[A-Za-z0-9_.-]+)", text)
    return {slug.lower() for slug in raw}


def check_bilingual_parity_and_dates(repo_root: Path) -> list[str]:
    """Prüft 100 % Link-Parität zwischen README.md und README_de.md sowie synchrone Prüfdaten."""
    errors: list[str] = []
    readme_en = repo_root / "README.md"
    readme_de = repo_root / "README_de.md"
    llms_txt = repo_root / "llms.txt"

    for p in (readme_en, readme_de, llms_txt):
        if not p.exists():
            errors.append(f"Pflichtdatei fehlt: {p.name}")
    if errors:
        return errors

    text_en = readme_en.read_text(encoding="utf-8", errors="replace")
    text_de = readme_de.read_text(encoding="utf-8", errors="replace")
    text_llms = llms_txt.read_text(encoding="utf-8", errors="replace")

    slugs_en = extract_github_repo_slugs(text_en)
    slugs_de = extract_github_repo_slugs(text_de)
    only_en = sorted(slugs_en - slugs_de)
    only_de = sorted(slugs_de - slugs_en)
    if only_en:
        errors.append(f"GitHub-Links nur in README.md (fehlen in README_de.md): {', '.join(only_en)}")
    if only_de:
        errors.append(f"GitHub-Links nur in README_de.md (fehlen in README.md): {', '.join(only_de)}")

    date_en = re.search(r"<!--\s*last-checked:\s*(\d{4}-\d{2}-\d{2})\s*-->", text_en)
    date_de = re.search(r"<!--\s*last-checked:\s*(\d{4}-\d{2}-\d{2})\s*-->", text_de)
    date_llms = re.search(r"^-\s*Last checked:\s*(\d{4}-\d{2}-\d{2})\s*$", text_llms, re.MULTILINE)

    if not date_en:
        errors.append("Zeitstempel '<!-- last-checked: YYYY-MM-DD -->' fehlt in README.md.")
    if not date_de:
        errors.append("Zeitstempel '<!-- last-checked: YYYY-MM-DD -->' fehlt in README_de.md.")
    if not date_llms:
        errors.append("Zeitstempel '- Last checked: YYYY-MM-DD' fehlt in llms.txt.")

    if date_en and date_de and date_llms:
        dates = {date_en.group(1), date_de.group(1), date_llms.group(1)}
        if len(dates) != 1:
            errors.append(
                f"Inkonsistente Prüfzeitstempel: README.md={date_en.group(1)}, "
                f"README_de.md={date_de.group(1)}, llms.txt={date_llms.group(1)}"
            )

    return errors


def check_public_repos_index(repo_root: Path) -> list[str]:
    """Prüft, ob alle öffentlichen lukisch-Repositories im README oder llms.txt gelistet sind."""
    errors = []
    readme_path = repo_root / "README.md"
    readme_de_path = repo_root / "README_de.md"
    llms_path = repo_root / "llms.txt"

    content_en = readme_path.read_text(encoding="utf-8", errors="replace") if readme_path.exists() else ""
    content_de = readme_de_path.read_text(encoding="utf-8", errors="replace") if readme_de_path.exists() else ""
    content_llms = llms_path.read_text(encoding="utf-8", errors="replace") if llms_path.exists() else ""

    token = os.environ.get("GITHUB_TOKEN") or os.environ.get("GH_TOKEN")
    repos = []

    # Prüfe ob gh CLI vorhanden ist (strikt nicht-interaktiv, schließt stdin gegen TTY-Hänger)
    try:
        gh_env = {**os.environ, "GH_PROMPT_DISABLED": "1"}
        res = subprocess.run(
            ["gh", "repo", "list", "lukisch", "--limit", "100", "--visibility", "public", "--json", "name"],
            stdin=subprocess.DEVNULL,
            env=gh_env,
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if res.returncode == 0:
            data = json.loads(res.stdout)
            repos = [r["name"] for r in data]
    except (subprocess.SubprocessError, json.JSONDecodeError, OSError) as e:
        logger.debug("gh CLI Aufruf fehlgeschlagen: %s", e)

    if not repos and token:
        # Fallback auf GitHub REST API
        try:
            req = urllib.request.Request(
                "https://api.github.com/users/lukisch/repos?type=public&per_page=100",
                headers={"Authorization": f"Bearer {token}", "User-Agent": "lukisch-profile-health"}
            )
            with urllib.request.urlopen(req, timeout=15) as resp:
                data = json.loads(resp.read().decode("utf-8"))
                repos = [r["name"] for r in data]
        except (urllib.error.URLError, TimeoutError, json.JSONDecodeError, OSError) as e:
            print(f"[WARNUNG] GitHub API nicht erreichbar: {e}")

    if repos:
        for r in repos:
            if r.lower() == "lukisch":  # Profil-Repo selbst muss nicht zwingend im eigenen Text verlinkt sein
                continue
            if r not in content_en and r not in content_llms:
                print(f"[DRIFT] Öffentliches Repository '{r}' fehlt möglicherweise im englischen Profil-Index.")
            if r not in content_de:
                print(f"[DRIFT] Öffentliches Repository '{r}' fehlt möglicherweise im deutschen Profil-Index.")

    return errors


def main() -> int:
    repo_root = Path(__file__).resolve().parent.parent
    print(f"=== Prüfe Profile Health in {repo_root} ===")

    asset_errors = check_local_assets(repo_root)
    if asset_errors:
        print("[FEHLER] Lokale Asset-Fehler:")
        for err in asset_errors:
            print(f"  - {err}")
        return 1
    print("[OK] Alle referenzierten Assets existieren und sind nicht leer.")

    badge_errors = check_badges(repo_root)
    if badge_errors:
        print("[FEHLER] Badge-Fehler:")
        for err in badge_errors:
            print(f"  - {err}")
        return 1
    print("[OK] Alle Badges (Shields & lokale SVGs) sind syntaktisch valide.")

    parity_errors = check_bilingual_parity_and_dates(repo_root)
    if parity_errors:
        print("[FEHLER] Paritäts- oder Zeitstempel-Fehler:")
        for err in parity_errors:
            print(f"  - {err}")
        return 1
    print("[OK] Bilinguale Link-Parität (EN/DE) und Prüfzeitstempel sind synchron.")

    repo_errors = check_public_repos_index(repo_root)
    if repo_errors:
        print("[FEHLER] Repo-Index-Fehler:")
        for err in repo_errors:
            print(f"  - {err}")
        return 1

    print("[OK] Profile Health Check erfolgreich abgeschlossen.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
