"""CLI entry: repo-book pipeline helper (preflight/plan/extract/publish stages).

The agent drives this module; each stage prints machine-readable facts.
Remote writes (fork upload, force push, submodule pointer update) are performed
by the agent with explicit user approval, never by this script.
"""

import argparse
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

from document_to_markdown.repo_book import (  # noqa: E402
    IMAGE_EXTENSIONS,
    MAX_AUTO_PACK_BYTES,
    PublishReport,
)
from document_to_markdown.repo_book import catalog, extract, plan as plan_mod, preflight as preflight_mod, publish as publish_mod, snapshot  # noqa: E402


def cmd_preflight(args):
    result = preflight_mod.preflight(vault_roots=args.vault or [], upstream_owner_repo=args.upstream or "")
    print(preflight_mod.summary(result, fork_checked=bool(args.upstream)))
    return 0


def cmd_plan(args):
    repo_dir = Path(args.repo)
    plan = plan_mod.plan(repo_dir, args.url or "", upstream_public=not args.private)
    print(json.dumps({
        "repo_url": plan.repo_url,
        "pack_mb": round(plan.pack_size / 1048576, 2),
        "worktree_mb": round(plan.worktree_size / 1048576, 2),
        "blob_mb": round(plan.blob_size / 1048576, 2),
        "merge_mode": plan.merge_mode,
        "needs_slim": plan.needs_slim,
        "threshold_mb": round(MAX_AUTO_PACK_BYTES / 1048576, 1),
        "notes": list(plan.notes),
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_extract(args):
    repo_dir = Path(args.repo)
    image_map = {}
    if args.cdn_base:
        images = extract.collect_images(repo_dir, IMAGE_EXTENSIONS)
        image_map = extract.build_image_map(images, args.cdn_base, repo_dir)
    text = extract.merge_sources(repo_dir, args.title, image_map=image_map, include_glossary=not args.no_glossary)
    out = Path(args.out)
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text(text, encoding="utf-8")
    print(json.dumps({"out": str(out), "bytes": out.stat().st_size, "images_mapped": len(image_map)}, ensure_ascii=False))
    return 0


def cmd_publish(args):
    export_dir = Path(args.export_dir)
    repo_dir = Path(args.repo)
    text = Path(args.md).read_text(encoding="utf-8")
    report, head = publish_mod.publish(
        export_dir=export_dir,
        repo_dir=repo_dir,
        book_md_text=text,
        book_filename=args.filename,
        upstream_url=args.upstream_url,
        commit_message=args.message,
    )
    print(json.dumps({
        "head": head,
        "md": str(report.md_path),
        "worktree_mb": round(report.worktree_bytes / 1048576, 2),
        "pack_mb": round(report.pack_bytes / 1048576, 2),
        "next": report.commands,
    }, ensure_ascii=False, indent=2))
    return 0


def cmd_fork(args):
    url, state = snapshot.fork_upstream(args.repo, args.account, dry_run=args.dry_run)
    print(json.dumps({"fork_url": url, "state": state}, ensure_ascii=False))
    return 0


def cmd_snapshot(args):
    target = snapshot.fetch_snapshot(args.repo, args.work_dir, branch=args.branch, depth=args.depth)
    print(json.dumps({"checkout": str(target)}, ensure_ascii=False))
    return 0


def cmd_export(args):
    target = snapshot.export_head(args.repo, args.export_dir)
    print(json.dumps({"export_dir": str(target)}, ensure_ascii=False))
    return 0


def cmd_catalog(args):
    repo_dir = Path(args.repo)
    kind = catalog.classify_repo(repo_dir)
    files = catalog.collect_source_files(repo_dir)
    print(json.dumps({
        "kind": kind,
        "sources": len(files),
        "first": [str(p.relative_to(repo_dir)) for p in files[:5]],
        "glossary_terms": len(catalog.glossary_terms(repo_dir)),
    }, ensure_ascii=False, indent=2))
    return 0


def build_parser():
    parser = argparse.ArgumentParser(description="repo-book：开源仓库 → 单文件 Markdown 书籍")
    sub = parser.add_subparsers(dest="cmd", required=True)

    p = sub.add_parser("preflight", help="检测 git/gh/pandoc/NotePix 与 fork 状态")
    p.add_argument("--vault", action="append", default=[], help="Obsidian vault 根目录，可重复")
    p.add_argument("--upstream", help="上游 owner/repo，用于 fork 探测")
    p.set_defaults(func=cmd_preflight)

    p = sub.add_parser("plan", help="测量仓库并给出瘦身决策")
    p.add_argument("repo")
    p.add_argument("--url", default="")
    p.add_argument("--private", action="store_true", help="上游为私有库")
    p.set_defaults(func=cmd_plan)

    p = sub.add_parser("catalog", help="识别仓库结构与章节源文件")
    p.add_argument("repo")
    p.set_defaults(func=cmd_catalog)

    p = sub.add_parser("snapshot", help="clone/更新 fork 快照")
    p.add_argument("repo")
    p.add_argument("work_dir")
    p.add_argument("--branch")
    p.add_argument("--depth", type=int, default=1)
    p.set_defaults(func=cmd_snapshot)

    p = sub.add_parser("export", help="git archive HEAD 导出干净工作树")
    p.add_argument("repo")
    p.add_argument("export_dir")
    p.set_defaults(func=cmd_export)

    p = sub.add_parser("extract", help="合并章节为单文件 Markdown")
    p.add_argument("repo")
    p.add_argument("--title", required=True)
    p.add_argument("--out", required=True)
    p.add_argument("--cdn-base", default="")
    p.add_argument("--no-glossary", action="store_true")
    p.set_defaults(func=cmd_extract)

    p = sub.add_parser("publish", help="生成纯文本仓库并单提交")
    p.add_argument("repo")
    p.add_argument("export_dir")
    p.add_argument("--md", required=True)
    p.add_argument("--filename", required=True)
    p.add_argument("--upstream-url", required=True)
    p.add_argument("--message", required=True)
    p.set_defaults(func=cmd_publish)

    p = sub.add_parser("fork", help="gh repo fork（探测或执行）")
    p.add_argument("repo")
    p.add_argument("--account", required=True)
    p.add_argument("--dry-run", action="store_true")
    p.set_defaults(func=cmd_fork)

    return parser


def main(argv=None):
    args = build_parser().parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
