"""Host environment and fork preflight for repository-book conversion."""

import json
import subprocess

from . import Preflight


def _probe(cmd):
    try:
        return subprocess.run(cmd, capture_output=True, text=True, timeout=20)
    except (OSError, subprocess.TimeoutExpired):
        return None


def detect_notepix(vault_roots):
    """Find the NotePix plugin config under any candidate Obsidian vault root."""
    from pathlib import Path

    candidates = []
    for root in vault_roots:
        root = Path(root).expanduser()
        candidates.append(root / ".obsidian" / "plugins" / "notepix" / "data.json")
        candidates.append(root / ".obsidian" / "plugins" / "NotePix" / "data.json")
    for path in candidates:
        if not path.is_file():
            continue
        try:
            data = json.loads(path.read_text(encoding="utf-8"))
        except (OSError, ValueError):
            continue
        return bool(data.get("plainToken") or data.get("encryptedToken")), data
    return False, {}


def preflight(vault_roots=(), upstream_owner_repo=""):
    git = _probe(["git", "--version"])
    gh = _probe(["gh", "--version"])
    pandoc = _probe(["pandoc", "--version"])
    gh_account = ""
    gh_authenticated = False
    gh_scopes = ()
    fork_url = ""
    fork_exists = False
    if gh and gh.returncode == 0:
        auth = _probe(["gh", "auth", "status", "--json", "hosts"])
        if auth and auth.returncode == 0:
            try:
                payload = json.loads(auth.stdout or "{}")
                entries = (payload.get("hosts") or {}).get("github.com") or []
                for entry in entries:
                    if entry.get("active"):
                        gh_account = entry.get("login", "")
                        scopes = entry.get("scopes") or ""
                        gh_scopes = tuple(item.strip() for item in scopes.split(",") if item.strip())
                        gh_authenticated = entry.get("state") == "success"
                        break
            except ValueError:
                pass
        if gh_authenticated and upstream_owner_repo and "/" in upstream_owner_repo:
            view = _probe(["gh", "repo", "view", upstream_owner_repo, "--json", "name"])
            if view and view.returncode == 0:
                fork_url = "git@github.com:{}/{}.git".format(gh_account, upstream_owner_repo.split("/", 1)[1])
                fork_exists = True
    has_notepix, notepix_data = detect_notepix(vault_roots)
    return Preflight(
        git=bool(git and git.returncode == 0),
        gh=bool(gh and gh.returncode == 0),
        gh_account=gh_account,
        gh_authenticated=gh_authenticated,
        gh_scopes=gh_scopes,
        pandoc=bool(pandoc and pandoc.returncode == 0),
        notepix=has_notepix,
        notepix_user=notepix_data.get("githubUser", ""),
        notepix_repo=notepix_data.get("repoName", ""),
        notepix_branch=notepix_data.get("branchName", "main") or "main",
        notepix_folder=(notepix_data.get("folderPath", "images/") or "images/").rstrip("/") + "/",
        fork_url=fork_url,
        fork_exists=fork_exists,
    )


def summary(preflight, fork_checked=False):
    lines = []
    lines.append("git: {}".format("ok" if preflight.git else "缺失"))
    lines.append("gh: {}{}".format("ok" if preflight.gh else "缺失", " ({})".format(preflight.gh_account) if preflight.gh_account else ""))
    lines.append("pandoc: {}".format("ok" if preflight.pandoc else "缺失"))
    lines.append("NotePix 插件: {}".format("已配置（{}/{}）".format(preflight.notepix_user, preflight.notepix_repo) if preflight.notepix else "未安装"))
    if fork_checked:
        lines.append("fork: {}{}".format("已存在" if preflight.fork_exists else "未 fork", " ({})".format(preflight.fork_url) if preflight.fork_url else ""))
    return "\n".join(lines)
