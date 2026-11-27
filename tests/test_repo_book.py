"""Unit tests for the repo-book pipeline (deterministic stages only)."""

import sys
import tempfile
import unittest
from pathlib import Path

SKILL_DIR = Path(__file__).resolve().parents[1]
SCRIPTS_DIR = SKILL_DIR / "scripts"
sys.path.insert(0, str(SCRIPTS_DIR))

from document_to_markdown.repo_book import MAX_AUTO_PACK_BYTES  # noqa: E402
from document_to_markdown.repo_book.catalog import classify_repo, glossary_terms  # noqa: E402
from document_to_markdown.repo_book.discover import discover_book_sources  # noqa: E402
from document_to_markdown.repo_book.extract import merge_sources, rst_to_markdown  # noqa: E402
from document_to_markdown.repo_book.plan import measure, plan  # noqa: E402


def _git(repo, *args):
    import subprocess

    subprocess.run(["git", "-c", "user.email=a@b", "-c", "user.name=t", *args], cwd=repo, capture_output=True, check=True)


def _make_repo(root, files, commit=True):
    root = Path(root)
    for relative, content in files.items():
        path = root / relative
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(content, encoding="utf-8")
    if commit:
        _git(root, "init", "-q")
        _git(root, "add", "-A")
        _git(root, "commit", "-qm", "init")
    return root


class RstConversionTests(unittest.TestCase):
    def test_underline_headings_map_to_markdown(self):
        md = rst_to_markdown("标题\n----\n\n正文\n\n子标题\n~~~~\n\n内容\n")
        self.assertIn("## 标题", md)
        self.assertIn("### 子标题", md)

    def test_chapter_h1_promotes_equal_underline(self):
        md = rst_to_markdown("第一章\n====\n\n正文\n", chapter_h1=True)
        self.assertIn("# 第一章", md)

    def test_image_directive_and_options(self):
        md = rst_to_markdown(".. image:: media/a.png\n   :align: center\n   :alt: 图\n\n正文\n")
        self.assertIn("![a](media/a.png)", md)
        self.assertNotIn(":align", md)

    def test_indented_image_inside_list(self):
        md = rst_to_markdown("1. 步骤\n\n   .. image:: media/b.jpg\n      :align: center\n\n#. 下一项\n")
        self.assertIn("![b](media/b.jpg)", md)

    def test_code_block_and_options(self):
        md = rst_to_markdown("示例::\n\n   .. code-block:: sh\n      :emphasize-lines: 1\n      :linenos:\n\n      ls -l\n")
        self.assertIn("```", md)
        self.assertIn("ls -l", md)
        self.assertNotIn(":emphasize-lines", md)

    def test_substitution_image_definition(self):
        md = rst_to_markdown(".. |img| image:: media/c.png\n   :width: 3in\n\n使用 |img| 占位\n")
        self.assertIn("![img](media/c.png)", md)

    def test_vim_modeline_dropped(self):
        md = rst_to_markdown(".. vim: syntax=rst\n\n正文\n")
        self.assertNotIn("vim:", md)


class DiscoverTests(unittest.TestCase):
    def test_toctree_order_follows_authored_structure(self):
        with tempfile.TemporaryDirectory() as tmp:
            index = [
                "书名\n====\n",
                ".. toctree::\n   :caption: 第一部分\n\n   part1/intro\n   part1/setup\n\n",
                ".. toctree::\n   :caption: 第二部分\n\n   part2/usage\n",
            ]
            files = {
                "documentation/index.rst": "".join(index),
                "documentation/part1/intro.rst": "介绍\n----\n内容\n",
                "documentation/part1/setup.rst": "安装\n----\n内容\n",
                "documentation/part2/usage.rst": "使用\n----\n内容\n",
                "base_code/demo/readme.md": "代码说明",
            }
            repo = _make_repo(tmp, files)
            ordered, report = discover_book_sources(repo, explicit_subtree="documentation/")
            names = [p.name for p in ordered]
            self.assertEqual(names, ["intro.rst", "setup.rst", "usage.rst"])
            self.assertTrue(report["toc_used"])
            self.assertEqual(len(report["toc_sections"]), 2)

    def test_plain_repo_falls_back_to_natural_order(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {
                "docs/1-开篇.md": "# 开篇",
                "docs/2-进阶.md": "# 进阶",
                "docs/10-高级.md": "# 高级",
            }
            repo = _make_repo(tmp, files)
            ordered, report = discover_book_sources(repo)
            names = [p.name for p in ordered]
            self.assertEqual(names[0], "1-开篇.md")
            self.assertLess(names.index("2-进阶.md"), names.index("10-高级.md"))
            self.assertFalse(report["toc_used"])


class PlanTests(unittest.TestCase):
    def test_measure_and_slim_decision(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {"documentation/a.rst": "x" * 100, "base_code/sdk.exe": "B" * 4096}
            repo = _make_repo(tmp, files)
            pack, worktree, blob = measure(repo)
            self.assertGreater(blob, 0)
            repo_plan = plan(repo, "https://example.com/demo")
            self.assertIn(repo_plan.merge_mode, ("plain", "hugo"))
            self.assertIsInstance(repo_plan.needs_slim, bool)

    def test_small_repo_not_slimmed(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {"docs/a.md": "# A\n内容"}
            repo = _make_repo(tmp, files)
            repo_plan = plan(repo, "https://example.com/small")
            self.assertFalse(repo_plan.needs_slim)


class ClassifyTests(unittest.TestCase):
    def test_hugo_site_detected(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {
                "hugo.toml": "baseURL = 'x'",
                "content/book/index.md": "# Book",
                "archetypes/default.md": "---\n---\n",
            }
            repo = _make_repo(tmp, files)
            self.assertEqual(classify_repo(repo), "hugo-site")

    def test_plain_repo(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {"documentation/a.rst": "内容"}
            repo = _make_repo(tmp, files)
            self.assertEqual(classify_repo(repo), "plain")

    def test_glossary_terms(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {
                "docs/glossary.md": "# 术语表\n\nMMU: 内存管理单元\nDMA: 直接内存访问\n",
                "docs/1-正文.md": "# 正文",
            }
            repo = _make_repo(tmp, files)
            terms = glossary_terms(repo)
            self.assertTrue(any("MMU" in term for term in terms))


class MergeTests(unittest.TestCase):
    def test_merge_uses_frontmatter_and_chapter_h1(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {
                "docs/index.rst": "书名\n====\n\n.. toctree::\n\n   ch1\n",
                "docs/ch1.rst": "第一章\n----\n\n正文含 .. image:: img/a.png\n",
                "img/a.png": "fake",
            }
            repo = _make_repo(tmp, files)
            md = merge_sources(repo, "测试书", upstream_url="https://example.com/demo")
            self.assertIn("type: book", md)
            self.assertIn("heading_policy: chapter-h1", md)
            self.assertIn("img/a.png", md)

    def test_image_map_rewrites_links(self):
        with tempfile.TemporaryDirectory() as tmp:
            files = {"docs/ch1.rst": "第一章\n----\n\n看图 .. image:: img/a.png\n"}
            repo = _make_repo(tmp, files)
            md = merge_sources(repo, "测试书", image_map={"img/a.png": "https://cdn.example/x/img/a.png"})
            self.assertIn("https://cdn.example/x/img/a.png", md)


if __name__ == "__main__":
    unittest.main()
