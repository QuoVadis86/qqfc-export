import importlib
import re
import subprocess
import sys
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]


class LayoutTests(unittest.TestCase):
    def test_entry_points_only_at_package_root(self):
        allowed = {"__init__", "example", "qr", "replay", "serve", "viewer"}
        self.assertEqual({p.stem for p in (ROOT / "qqfc").glob("*.py")}, allowed)
        self.assertFalse(list((ROOT / "tests").glob("test_*.py")))

    def test_docs_index_and_relative_links(self):
        docs = ROOT / "docs"
        index = docs / "README.md"
        links = set()
        for page in [ROOT / "README.md", ROOT / "CONTRIBUTING.md", *docs.rglob("*.md")]:
            for ref in re.findall(r"\]\(([^)]+)\)", page.read_text("utf8")):
                path = ref.partition("#")[0]
                if not path or ":" in path:
                    continue
                target = (page.parent / path).resolve()
                self.assertTrue(target.exists(), f"{page.name} -> {ref}")
                if page == index:
                    links.add(target)
        for page in docs.rglob("*.md"):
            if page != index:
                self.assertNotEqual(page.parent, docs, page)
                self.assertIn(page, links, page)

    def test_legacy_imports_share_one_module(self):
        for shim in (ROOT / "qqfc/_compat").glob("*.py"):
            if shim.stem == "__init__":
                continue
            with self.subTest(module=shim.stem):
                old = importlib.import_module(f"qqfc.{shim.stem}")
                self.assertNotIn("_compat", old.__file__)
                self.assertIs(old, importlib.import_module(old.__name__))
                self.assertEqual(old.__name__.split(".")[-1], shim.stem)

    def test_old_and_new_commands_match(self):
        def help_text(module):
            return subprocess.check_output([sys.executable, "-m", module, "--help"], cwd=ROOT)

        self.assertEqual(help_text("qqfc.dataset"), help_text("qqfc.training.dataset"))
