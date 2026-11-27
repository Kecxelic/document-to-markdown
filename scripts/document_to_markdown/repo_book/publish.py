"""Stage 3: build the text-only book repo (orphan single commit) and report sizes.

The publish step never pushes; the agent reviews the report and pushes
(with user approval) afterwards.
"""

import subprocess
from pathlib import Path

from . import PublishReport
from .extract import collect_images


DEFAULT_GITIGNORE = """# 只收文本：附件走图床，代码与安装包走上游库
*.exe
*.run
*.zip
*.7z
*.pdf
*.docx
*.pptx
"""


def _run(cmd, cwd=None, check=True):
    result = subprocess.run(cmd, cwd=cwd, capture_output=True, text=True, timeout=900)
    if check and result.returncode != 0:
        raise RuntimeError("{} failed: {}".format(" ".join(cmd), (result.stderr or result.stdout).strip()[:400]))
    return result


def attachment_readme(upstream_url, image_notes=""):
    lines = [
        "# 附件与配套代码说明",
        "",
        "本仓库只保存全书 Markdown 正文，二进制附件一律不进 Git。",
        "",
        "## 配图",
        "",
        "- 正文图片以外链引用，离线阅读时图片不显示；需要离线请整份缓存图床目录。",
        image_notes,
        "",
        "## 配套代码与安装包",
        "",
        "本仓库不再保存，改指向上游公开库：",
        "",
        "<{}>".format(upstream_url),
        "",
        "## 版权",
        "",
        "正文与图片版权归原作者所有；仅限个人学习使用，不得商用。",
        "原始文档与全部历史见上游库 <{}>。".format(upstream_url),
        "",
    ]
    return "\n".join(line for line in lines if line is not None)


def publish(export_dir, repo_dir, book_md_text, book_filename, upstream_url, commit_message, commit_author=None):
    """Write the text-only tree into repo_dir and commit on an orphan branch."""
    repo_dir = Path(repo_dir)
    md_path = repo_dir / book_filename
    md_path.write_text(book_md_text, encoding="utf-8")

    images = collect_images(export_dir, {".png", ".jpg", ".jpeg", ".gif", ".webp", ".svg"})
    for top in ("documentation", "base_code", "content", "docs", "static", "archetypes"):
        target = repo_dir / top
        if target.is_dir() and top not in ("docs",):
            shutil_skip = True
    # binary assets stay out of the book repo: remove tracked media dirs kept by the export
    for path in repo_dir.rglob("*"):
        if path.is_file() and path.suffix.lower() in {".png", ".jpg", ".jpeg", ".gif", ".webp", ".bmp", ".exe", ".run", ".zip", ".7z"}:
            path.unlink()

    (repo_dir / "附件与代码说明.md").write_text(attachment_readme(upstream_url), encoding="utf-8")
    (repo_dir / ".gitignore").write_text(DEFAULT_GITIGNORE, encoding="utf-8")

    author = commit_author or []
    _run(["git", "add", "-A"], cwd=repo_dir)
    commit_cmd = ["git", "-c", "user.name={}".format(author[0] if author else "Kecxelic"), "-c", "user.email={}".format(author[1] if len(author) > 1 else "770997591@qq.com"), "commit", "-qm", commit_message]
    _run(commit_cmd, cwd=repo_dir, check=False)

    worktree_bytes = sum(p.stat().st_size for p in repo_dir.rglob("*") if p.is_file() and ".git" not in p.parts)
    probe = _run(["git", "count-objects", "-v"], cwd=repo_dir)
    pack_bytes = 0
    for line in probe.stdout.splitlines():
        if line.startswith("size-pack:"):
            pack_bytes = int(line.split(":", 1)[1].strip()) * 1024
    head = _run(["git", "rev-parse", "HEAD"], cwd=repo_dir).stdout.strip()
    return PublishReport(
        md_path=md_path,
        worktree_bytes=worktree_bytes,
        pack_bytes=pack_bytes,
        commands=[
            "git push --force origin HEAD:master  # 强推覆盖远端历史（需人工确认）",
            "git -C <parent_repo> add <submodule_path> && git -C <parent_repo> commit -m 'chore: 更新 {} 子模块指针'".format(book_filename),
        ],
    ), head
