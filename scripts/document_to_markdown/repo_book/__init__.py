"""Repository-book pipeline: git repo -> single-file Markdown (text-only).

Splits one book repo conversion into independently verifiable stages:

1. preflight   -- probe host environment (git / gh / pandoc / Obsidian NotePix plugin / fork already existing).
2. plan        -- measure the repo (pack size, blob size, upstream visibility), pick merge mode, image mode, whether slim rebuild is required, and surface decisions to the user.
3. snapshot    -- clone/fetch the fork into a temp working dir and export HEAD with `git archive` (no history inheritance).
4. extract     -- merge rst/md source chapters into one chapter-h1 Markdown and normalize images/links.
5. publish     -- emit the text-only working tree (book md + LICENSE + attachment README + .gitignore), commit on an orphan branch.
6. report      -- size before/after (worktree + pack) and next-step commands (upload images / force push / update submodule pointer).

Deterministic scripts never call model APIs and never rewrite remote refs;
pushing, force-push, and repo recreation are agent steps gated by user approval.
"""

from dataclasses import dataclass, field
from pathlib import Path

MAX_AUTO_PACK_BYTES = 20 * 1024 * 1024
IMAGE_EXTENSIONS = {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".svg"}
TEXT_EXTENSIONS = {".md", ".rst", ".txt", ".adoc", ".org", ".html"}
EXCLUDED_TOP_DIRS = {"temp", ".git", ".github", ".gitlab-ci", "node_modules", "__pycache__", ".vscode", ".idea", ".worktrees"}
GLOSSARY_MARKERS = ("glossary", "术语表")


@dataclass(frozen=True)
class Preflight:
    git: bool
    gh: bool
    gh_account: str
    gh_authenticated: bool
    gh_scopes: tuple
    pandoc: bool
    noteppix: bool = False
    notepix: bool = False
    notepix_user: str = ""
    notepix_repo: str = ""
    notepix_branch: str = "main"
    notepix_folder: str = "images/"
    fork_url: str = ""
    fork_exists: bool = False


@dataclass(frozen=True)
class RepoPlan:
    repo_url: str
    pack_size: int
    worktree_size: int
    blob_size: int
    upstream_public: bool
    merge_mode: str
    image_mode: str
    needs_slim: bool
    notes: tuple = ()


@dataclass
class PublishReport:
    md_path: Path = None
    worktree_bytes: int = 0
    pack_bytes: int = 0
    skipped_blobs: list = field(default_factory=list)
    commands: list = field(default_factory=list)
