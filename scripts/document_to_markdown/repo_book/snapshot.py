"""Stage 1: clone or refresh the fork snapshot, export HEAD into a working tree.

No history is inherited: the final repo is rebuilt from a single orphan commit.
Pushing or force-pushing is never done here; the agent performs remote writes
after explicit user approval.
"""

import subprocess
import sys
from pathlib import Path


def _run(cmd, cwd=None, check=True):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=1800)
    if check and result.returncode != 0:
        raise RuntimeError("{} failed: {}".format(" ".join(cmd), (result.stderr or result.stdout).strip()[:500]))
    return result


def fork_upstream(repo_url, gh_account, dry_run=False):
    """Ensure the user's GitHub fork of repo_url exists; return fork URL (agent confirms)."""
    owner_repo = repo_url.rstrip("/").removeprefix("https://github.com/").removeprefix("git@github.com:").removesuffix(".git")
    fork_url = "https://github.com/{}/{}.git".format(gh_account, owner_repo.split("/", 1)[1])
    probe = subprocess.run(["gh", "repo", "view", owner_repo, "--json", "name"], capture_output=True, text=True, timeout=60)
    if probe.returncode == 0:
        return fork_url, "already-exists"
    if dry_run:
        return fork_url, "would-fork"
    _run(["gh", "repo", "fork", owner_repo, "--clone=false"])
    return fork_url, "forked"


def fetch_snapshot(repo_url, work_dir, branch=None, depth=None):
    """Clone (shallow by default) and return the checkout path."""
    work_dir = Path(work_dir)
    work_dir.mkdir(parents=True, exist_ok=True)
    target = work_dir / "upstream"
    if (target / ".git").exists():
        _run(["git", "fetch", "--all", "--prune"], cwd=target)
        _run(["git", "checkout", branch or "master", "--"], cwd=target, check=False)
        _run(["git", "pull", "--ff-only"], cwd=target, check=False)
    else:
        cmd = ["git", "clone"]
        if depth:
            cmd += ["--depth", str(depth)]
        if branch:
            cmd += ["--branch", branch]
        cmd += [repo_url, str(target)]
        _run(cmd)
    info = _run(["git", "rev-parse", "HEAD"], cwd=target)
    print("snapshot HEAD: {}".format(info.stdout.strip()), file=sys.stderr)
    return target


def export_head(repo_dir, export_dir):
    """`git archive HEAD` into export_dir: a clean working tree, zero git history."""
    export_dir = Path(export_dir)
    export_dir.mkdir(parents=True, exist_ok=True)
    _run(["git", "archive", "HEAD"], cwd=repo_dir)
    archive = subprocess.run(["git", "archive", "HEAD"], cwd=repo_dir, capture_output=True, timeout=600, check=True)
    _run(["tar", "-x", "-C", str(export_dir)], check=False)
    untar = subprocess.run(["tar", "-x", "-C", str(export_dir)], input=archive.stdout, capture_output=True, timeout=600)
    if untar.returncode != 0:
        raise RuntimeError("git archive 解包失败: {}".format(untar.stderr.decode("utf-8", "replace")[:300]))
    return export_dir
