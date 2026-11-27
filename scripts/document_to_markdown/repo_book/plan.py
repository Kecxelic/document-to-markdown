"""Repository measurement and conversion planning (no network mutation)."""

import subprocess
from pathlib import Path

from . import MAX_AUTO_PACK_BYTES, RepoPlan


def _run(cmd, cwd=None):
    return subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=60)


def measure(repo_dir):
    """Return (pack_bytes, worktree_bytes, blob_bytes) for a local repo."""
    probe = _run(["git", "count-objects", "-v"], cwd=repo_dir)
    pack_size = 0
    if probe.returncode == 0:
        for line in probe.stdout.splitlines():
            if line.startswith("size-pack:"):
                pack_size = int(line.split(":", 1)[1].strip()) * 1024
    worktree = sum(p.stat().st_size for p in Path(repo_dir).rglob("*") if p.is_file() and ".git" not in p.parts)
    ls_tree = _run(["git", "ls-tree", "-r", "-l", "HEAD"], cwd=repo_dir)
    blob_size = 0
    if ls_tree.returncode == 0:
        for line in ls_tree.stdout.splitlines():
            fields = line.split()
            # `git ls-tree -l` puts the blob size at index 3, but symlinks show a '-'.
            if len(fields) >= 4 and fields[3].isdigit():
                blob_size += int(fields[3])
    return pack_size, worktree, blob_size


def plan(repo_dir, repo_url, upstream_public=True, max_auto_pack_bytes=MAX_AUTO_PACK_BYTES):
    """Decide merge mode / image mode / slim rebuild from observed facts."""
    pack_size, worktree_size, blob_size = measure(repo_dir)
    from .catalog import classify_repo

    kind = classify_repo(repo_dir)
    merge_mode = "hugo" if kind == "hugo-site" else "plain"
    needs_slim = blob_size > max_auto_pack_bytes or pack_size > max_auto_pack_bytes * 3
    notes = []
    if needs_slim:
        notes.append("HEAD 内容 {} MB / pack {} MB 超过阈值，按瘦身流程重建".format(round(blob_size / 1048576, 1), round(pack_size / 1048576, 1)))
    else:
        notes.append("HEAD 内容 {} MB / pack {} MB，无需瘦身重建".format(round(blob_size / 1048576, 1), round(pack_size / 1048576, 1)))
    if kind == "hugo-site":
        notes.append("检测到 Hugo 站点结构，按文档章节合并")
    return RepoPlan(
        repo_url=repo_url,
        pack_size=pack_size,
        worktree_size=worktree_size,
        blob_size=blob_size,
        upstream_public=upstream_public,
        merge_mode=merge_mode,
        image_mode="pending-user",
        needs_slim=needs_slim,
        notes=tuple(notes),
    )
