"""Repo-shape classification: decide how chapters are ordered for merging."""

import re
from pathlib import Path

from . import EXCLUDED_TOP_DIRS, GLOSSARY_MARKERS, TEXT_EXTENSIONS


def _is_excluded_dir(name):
    return name.lower() in EXCLUDED_TOP_DIRS or name.startswith(".")


def _sort_key(path):
    """Natural sort so chapter2 < chapter10."""
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", str(path))]


def collect_source_files(repo_dir):
    """Ordered text sources of the book (rst/md/txt/adoc), excluding docs scaffolding."""
    repo_dir = Path(repo_dir)
    candidates = []
    for path in repo_dir.rglob("*"):
        if not path.is_file():
            continue
        if path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        relative = path.relative_to(repo_dir)
        if any(_is_excluded_dir(part) for part in relative.parts[:-1]):
            continue
        name = path.name.lower()
        if name in ("license", "license.md", "license.rst", "readme.rst", "todo.rst", "todo.md", "contributing.md"):
            continue
        candidates.append(path)
    return sorted(candidates, key=_sort_key)


def classify_repo(repo_dir):
    """Return 'hugo-site' when a Hugo docs layout is detected, else 'plain'."""
    repo_dir = Path(repo_dir)
    markers = 0
    if (repo_dir / "config.toml").is_file() or (repo_dir / "hugo.toml").is_file() or (repo_dir / "config.yaml").is_file():
        markers += 1
    content_dir = repo_dir / "content"
    if content_dir.is_dir() and any(content_dir.rglob("*.md")):
        markers += 1
    if list(repo_dir.glob("archetypes")) or (repo_dir / "static").is_dir():
        markers += 1
    return "hugo-site" if markers >= 2 else "plain"


def glossary_terms(repo_dir, max_entries=40):
    """Glossary terms from a dedicated glossary file, if any (kept verbatim)."""
    entries = []
    for path in collect_source_files(repo_dir):
        name = path.stem.lower()
        if not any(marker in name for marker in GLOSSARY_MARKERS):
            continue
        for line in path.read_text(encoding="utf-8", errors="replace").splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            if len(entries) >= max_entries:
                break
            entries.append(line)
        break
    return entries
