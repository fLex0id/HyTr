"""R09: static generation, exact ownership and safe update."""
import contextlib
import io
from html.parser import HTMLParser
from pathlib import Path
import tempfile
import unittest

ROOT = Path(__file__).resolve().parents[1]
NS = {}
for part in ("common", "server"):
    path = ROOT / "src/hytr/py" / (part + ".py")
    exec(compile(path.read_text(encoding="utf-8"), str(path), "exec"), NS)


class Links(HTMLParser):
    def __init__(self):
        super().__init__()
        self.urls = []
    def handle_starttag(self, tag, attrs):
        attrs = dict(attrs)
        for key in ("href", "src"):
            if key in attrs:
                self.urls.append(attrs[key])


class DecoyTests(unittest.TestCase):
    def render(self, root, *args):
        with contextlib.redirect_stdout(io.StringIO()) as out:
            NS["decoy"]([str(root), *args])
        return out.getvalue().strip()

    def test_themes_and_links(self):
        for theme in ("studio", "blog", "workshop"):
            files, selected, brand = NS["decoy_files"]("example.test", theme)
            self.assertEqual(selected, theme)
            self.assertIn("404.html", files)
            self.assertIn("prefers-color-scheme:dark", files["style.css"])
            for name, data in files.items():
                if not name.endswith(".html"):
                    continue
                self.assertNotIn("<script", data)
                self.assertNotIn("mailto:", data)
                parser = Links()
                parser.feed(data)
                for url in parser.urls:
                    self.assertTrue(url.startswith("/") and not url.startswith("//"), url)
                    self.assertIn(url.lstrip("/") or "index.html", files)
        self.assertEqual(NS["decoy_files"]("example.test", "random"),
                         NS["decoy_files"]("example.test", "random"))
        self.assertEqual(len([p for p in NS["decoy_files"]("example.test", "blog")[0]
                              if p.startswith("post-")]), 3)

    def test_exact_legacy_upgrade_and_custom_preservation(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "site"
            root.mkdir()
            for name, data in NS["legacy_decoy_files"]("example.test", "random", 2025).items():
                (root / name).write_text(data, encoding="utf-8")
            self.assertNotEqual(self.render(root, "example.test", "random"), "PRESERVED")
            self.assertTrue(NS["decoy_owned"](str(root), "example.test", "random", "v2"))
            (root / "index.html").write_text("owner content", encoding="utf-8")
            self.assertEqual(self.render(root, "example.test", "blog", "example.test", "random", "v2", "safe"), "PRESERVED")
            self.assertEqual((root / "index.html").read_text(), "owner content")
            self.assertNotEqual(self.render(root, "example.test", "blog", "example.test", "random", "v2", "force"), "PRESERVED")
            self.assertTrue(NS["decoy_owned"](str(root), "example.test", "blog", "v2"))

    def test_extra_file_and_symlink_are_not_owned(self):
        with tempfile.TemporaryDirectory() as tmp:
            root = Path(tmp) / "site"
            self.render(root, "example.test", "studio")
            (root / "custom.html").write_text("owner content")
            self.assertEqual(self.render(root, "example.test", "workshop", "example.test", "studio", "v2", "safe"), "PRESERVED")
            self.assertTrue((root / "custom.html").is_file())
            alias = Path(tmp) / "alias"
            alias.symlink_to(root, target_is_directory=True)
            with self.assertRaises(SystemExit):
                self.render(alias, "example.test", "blog")
