"""Stage 2: merge repo sources into one chapter-h1 Markdown with CDN-ready links."""

import re
import unicodedata
from pathlib import Path

from .catalog import glossary_terms
from .discover import discover_book_sources


MD_HEADING_LINE = re.compile(r"^(#{1,6}) (.+)$")
RST_HEADING_UNDERLINE = re.compile(r"^(=+|-+|~+|\^+|\"+)\s*$")
RST_IMAGE = re.compile(r"^\.\.\s+image::\s*(\S+)")
RST_FIGURE = re.compile(r"^\.\.\s+figure::\s*(\S+)")


def _clean_title(value):
    value = re.sub(r"\s+", " ", value).strip()
    return value.strip("`*_").strip()


def rst_to_markdown(text, chapter_h1=False):
    """rst subset: underlined headings, literal blocks, image directives, inline literals.

    chapter_h1=True maps `=` to H1 so each file becomes a chapter; the default
    keeps `=` at H2 since files are usually sections below a toctree part.
    """
    level_map = {"=": 1 if chapter_h1 else 2, "-": 3 if chapter_h1 else 2, "~": 4 if chapter_h1 else 3, "^": 5 if chapter_h1 else 4, '"': 6 if chapter_h1 else 5}
    out = []
    lines = text.split("\n")
    i = 0
    in_literal = False
    literal_indent = ""
    while i < len(lines):
        line = lines[i]
        if in_literal:
            if line.strip() == "" and i + 1 < len(lines) and not lines[i + 1].startswith(literal_indent):
                in_literal = False
                out.append("```")
                continue
            out.append(line)
            i += 1
            continue
        if i + 1 < len(lines) and RST_HEADING_UNDERLINE.match(lines[i + 1]) and line.strip():
            title = _clean_title(line)
            underline = lines[i + 1]
            level = level_map.get(underline[0], 6)
            out.append("{} {}".format("#" * level, title))
            i += 2
            continue
        directive = RST_IMAGE.match(line) or RST_FIGURE.match(line)
        if not directive:
            indented = re.match(r"^(\s+)\.\.\s+(?:image|figure)::\s*(\S+)", line)
            if indented:
                directive = indented
        if directive:
            path = directive.group(2) if directive.lastindex and directive.lastindex >= 2 else directive.group(1)
            indent = directive.group(1) if directive.lastindex and directive.lastindex >= 2 and directive.group(1).startswith(" ") else ""
            out.append("{}![{}]({})".format(indent, Path(path).stem, path))
            i += 1
            # consume indented directive option lines like `:align: center`
            while i < len(lines) and re.match(r"^\s+:[a-zA-Z-]+:", lines[i]):
                i += 1
            continue
        if line.strip().endswith("::") and i + 1 < len(lines) and lines[i + 1].startswith((" ", "\t")):
            out.append("```")
            in_literal = True
            literal_indent = lines[i + 1][: len(lines[i + 1]) - len(lines[i + 1].lstrip())]
            i += 1
            # consume directive option lines (`:emphasize-lines:` etc.) that
            # sit between the directive and the literal content
            while i < len(lines) and re.match(r"^\s+:[a-zA-Z-]+:", lines[i]):
                i += 1
            continue
        # remaining rst directives (code/attention/hint/table/... at any indent)
        # are dropped: their indented content is preserved verbatim as a fenced
        # block (code directives) or plain indented text (admonitions).
        # rst modeline (`.. vim: syntax=rst`) and similar chrome at any indent
        if re.match(r"^\s*\.\.\s+vim:", line):
            i += 1
            continue
        directive_any = re.match(r"^(\s*)\.\.\s+(code-block|code|sourcecode|highlight)::(\s*(\S+))?$", line)
        if directive_any:
            out.append("{}```".format(directive_any.group(1) or ""))
            in_literal = True
            literal_indent = ""
            i += 1
            while i < len(lines) and re.match(r"^\s+:[a-zA-Z-]+:", lines[i]):
                i += 1
            continue
        directive_other = re.match(r"^(\s*)\.\.\s+[a-zA-Z_-]+::", line)
        if directive_other and not line.strip().endswith("::"):
            i += 1
            while i < len(lines) and re.match(r"^\s+:[a-zA-Z-]+:", lines[i]):
                i += 1
            continue
        # rst substitution-image definitions: `.. |name| image:: path` + options
        subst_image = re.match(r"^\.\.\s+\|([^|]+)\|\s+image::\s*(\S+)", line)
        if subst_image:
            out.append("![{}]({})".format(subst_image.group(1).strip(), subst_image.group(2)))
            i += 1
            while i < len(lines) and re.match(r"^\s+:[a-zA-Z-]+:", lines[i]):
                i += 1
            continue
        if re.match(r"^\.\.\s+[a-zA-Z_-]+::$", line) or re.match(r"^\.\.\s+[a-zA-Z_-]+::", line):
            i += 1
            continue
        out.append(re.sub(r"``([^`]+)``", r"`\1`", line))
        i += 1
    if in_literal:
        out.append("```")
    return "\n".join(out)


def _slug(value, used):
    value = unicodedata.normalize("NFKC", value)
    value = re.sub(r"[^\w\u4e00-\u9fff-]+", "-", value).strip("-").lower() or "section"
    candidate = value
    index = 2
    while candidate in used:
        candidate = "{}-{}".format(value, index)
        index += 1
    used.add(candidate)
    return candidate


def merge_sources(repo_dir, book_title, upstream_url="", image_map=None, include_glossary=True, subtree=None):
    """Merge ordered rst/md sources into one markdown string (chapter-h1 style)."""
    repo_dir = Path(repo_dir)
    image_map = image_map or {}
    parts = [
        "---",
        "type: book",
        "书名: {}".format(book_title),
        "来源: {}".format(upstream_url or repo_dir.name),
        "heading_policy: chapter-h1",
        "---",
        "",
        "> 原仓库 {}，由 document-to-markdown repo-book 流水线合并整理；图片与配套代码以外链或上游链接引用，见《附件与代码说明》。".format(upstream_url or repo_dir.name),
        "",
    ]
    ordered_sources, _source_report = discover_book_sources(repo_dir, explicit_subtree=subtree)
    seen_sources = set()
    for source in ordered_sources:
        if source in seen_sources:
            continue
        seen_sources.add(source)
        text = source.read_text(encoding="utf-8", errors="replace")
        if source.suffix.lower() in (".rst", ".rest"):
            body = rst_to_markdown(text, chapter_h1=False)
        else:
            body = text
        for line in body.split("\n"):
            heading = MD_HEADING_LINE.match(line)
            if heading:
                line = "{} {}".format("#" * len(heading.group(1)), _clean_title(heading.group(2)))
            for rel, cdn in image_map.items():
                if rel in line:
                    line = line.replace(rel, cdn)
            parts.append(line)
        parts.append("")
    if include_glossary:
        entries = glossary_entries(repo_dir)
        if entries:
            parts.append("# 术语表")
            parts.append("")
            parts.extend("- {}".format(entry) for entry in entries)
            parts.append("")
    return "\n".join(parts) + "\n"


def glossary_entries(repo_dir, max_entries=60):
    """Glossary terms from a dedicated glossary file, kept verbatim."""
    return glossary_terms(repo_dir, max_entries)


def repo_origin_url(repo_dir):
    import subprocess

    try:
        result = subprocess.run(
            ["git", "remote", "get-url", "origin"],
            cwd=str(repo_dir), capture_output=True, text=True, timeout=15,
        )
        return result.stdout.strip() if result.returncode == 0 and result.stdout.strip() else Path(repo_dir).name
    except Exception:
        return Path(repo_dir).name


def build_image_map(image_files, cdn_base, repo_dir, subtree=""):
    """Map repo-relative image path -> CDN url, keeping original directory layout."""
    repo_dir = Path(repo_dir)
    mapping = {}
    for image in image_files:
        relative = Path(image).relative_to(repo_dir).as_posix()
        if subtree and relative.startswith(subtree):
            relative = relative[len(subtree):]
        mapping[relative] = cdn_base.rstrip("/") + "/" + relative
    return mapping


def collect_images(export_dir, extensions):
    export_dir = Path(export_dir)
    found = []
    for path in export_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in extensions:
            found.append(path)
    return sorted(found)
