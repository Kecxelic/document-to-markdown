"""Ordered book-source discovery for repository conversion.

The order must reflect reading order, not alphabetical paths. Recognition rules
combine documentation-directory preference, filename prefixes, and index files;
ambiguous repos are reported back for agent/user judgment instead of guessing.
"""

import re
from pathlib import Path

from . import EXCLUDED_TOP_DIRS, TEXT_EXTENSIONS


DOC_DIR_NAMES = {"documentation", "doc", "docs", "book", "manual", "content", "guide"}
INDEX_BASENAMES = {"index", "readme", "toc", "目录", "summary"}
ORDERED_PREFIX_RE = re.compile(r"^(\d+)[-_.\s]")
# rst Sphinx toctree-driven repos rely on index.rst ordering; prefer the root
# documentation index when present so part order follows the authored toc.
PREFER_ROOT_INDEX_SUBTREES = True


def _is_excluded_dir(name):
    return name.lower() in EXCLUDED_TOP_DIRS or name.startswith(".")


def _natural_key(path):
    return [int(part) if part.isdigit() else part.lower() for part in re.split(r"(\d+)", str(path))]


def _toctree_sections(index_path):
    """Parse rst toctree directives into ordered section blocks.

    Returns [(caption, [entry, ...]), ...] following document order; entries are
    raw toctree lines (globs and `#commented` entries preserved as-is).
    """
    sections = []
    current_caption = ""
    current_entries = []
    in_tree = False
    for raw in Path(index_path).read_text(encoding="utf-8", errors="replace").splitlines():
        stripped = raw.strip()
        if ".. toctree::" in raw:
            if current_entries:
                sections.append((current_caption, current_entries))
            current_caption = ""
            current_entries = []
            in_tree = True
            continue
        if not in_tree:
            continue
        if stripped.startswith(":caption:"):
            current_caption = stripped.split(":", 2)[-1].strip()
            continue
        if stripped.startswith((":", "..")):
            continue
        if not stripped:
            # blank line inside a toctree block does not necessarily end it;
            # a new directive or a non-indented rst heading does (handled above)
            continue
        if raw and not raw[0].isspace():
            # non-indented content: toctree block ended
            in_tree = False
            if current_entries:
                sections.append((current_caption, current_entries))
                current_entries = []
            continue
        token = stripped.split()[0] if stripped.split() else stripped
        if token.startswith("#"):
            continue
        current_entries.append(token)
    if current_entries:
        sections.append((current_caption, current_entries))
    return sections


def _expand_entry(index_path, entry, excluded_stems):
    """Expand one toctree entry to concrete files (glob, dir, or stem)."""
    import glob as _glob

    index_dir = Path(index_path).parent
    base = index_dir / entry
    candidates = []
    if str(entry).endswith("*"):
        candidates = [Path(p) for p in sorted(_glob.glob(str(base) + "*"))]
    elif base.is_dir():
        nested = base / "index.rst"
        if nested.is_file():
            candidates = [nested]
        else:
            candidates = sorted(p for p in base.glob("*.rst"))
    elif base.with_suffix(".rst").is_file():
        candidates = [base.with_suffix(".rst")]
    elif base.is_file():
        candidates = [base]
    return [
        candidate
        for candidate in candidates
        if candidate.is_file()
        and candidate.suffix.lower() in TEXT_EXTENSIONS
        and candidate.stem.lower() not in excluded_stems
    ]


def discover_book_sources(repo_dir, explicit_subtree=None):
    """Return ordered candidate source files plus an ambiguity report.

    Returns (ordered_files, report). When explicit_subtree is given, only files
    under that directory are collected (paths are taken relative to repo root).
    """
    repo_dir = Path(repo_dir)
    all_text = []
    for path in repo_dir.rglob("*"):
        if not path.is_file() or path.suffix.lower() not in TEXT_EXTENSIONS:
            continue
        relative = path.relative_to(repo_dir)
        if explicit_subtree and not str(relative).startswith(explicit_subtree):
            continue
        if any(_is_excluded_dir(part) for part in relative.parts[:-1]):
            continue
        all_text.append(path)

    if explicit_subtree:
        scoped = all_text
    else:
        doc_dirs = [p for p in all_text if any(part.lower() in DOC_DIR_NAMES for part in p.relative_to(repo_dir).parts[:-1])]
        scoped = doc_dirs if len(doc_dirs) >= max(3, len(all_text) // 4) else all_text

    chapters = []
    indexes = []
    prefaces = []
    for path in scoped:
        relative = path.relative_to(repo_dir).as_posix()
        name = path.stem.lower()
        if name in INDEX_BASENAMES:
            indexes.append(path)
        elif ORDERED_PREFIX_RE.match(path.name):
            chapters.append(path)
        elif any(word in name for word in ("preface", "前言", "序言", "introduction")):
            prefaces.append(path)
        else:
            chapters.append(path)

    # Sphinx-style repos: the root documentation index's toctree defines the
    # authored reading order; use it when it resolves, else fall back to natural sort.
    ordered = []
    toc_used = False
    sections_meta = []
    index_candidates = [p for p in scoped if p.stem.lower() == "index" and len(p.relative_to(repo_dir).parts) <= (2 if explicit_subtree else 3)]
    root_index = min(index_candidates, key=lambda p: len(p.parts)) if index_candidates else None
    if root_index and root_index.is_file():
        sections = _toctree_sections(root_index)
        excluded_stems = set(INDEX_BASENAMES) | {"about_us", "contribute/how_to_contribute"}
        for caption, entries in sections:
            expanded = []
            for entry in entries:
                expanded.extend(_expand_entry(root_index, entry, excluded_stems))
            if expanded:
                sections_meta.append({"caption": caption, "files": len(expanded)})
                ordered.extend(expanded)
        if len(ordered) >= 3:
            toc_used = True
    if not ordered:
        ordered = (
            sorted(indexes, key=_natural_key)
            + sorted(prefaces, key=_natural_key)
            + sorted(chapters, key=_natural_key)
        )
    # stable de-dup while keeping order
    seen = set()
    ordered = [p for p in ordered if not (p in seen or seen.add(p))]

    report = {
        "total_text_files": len(all_text),
        "selected": len(ordered),
        "indexes": [p.name for p in indexes[:5]],
        "toc_used": toc_used,
        "toc_sections": sections_meta,
        "doc_dir_scoped": bool(explicit_subtree) or (scoped is not all_text and scoped),
        "ambiguous": len(indexes) == 0 and len(ordered) > 3,
    }
    return ordered, report
