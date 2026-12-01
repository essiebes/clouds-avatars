import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

spec = importlib.util.spec_from_file_location("pages_builder", Path(__file__).with_name("prepare_pages.py"))
pages = importlib.util.module_from_spec(spec)
spec.loader.exec_module(pages)


class PagesTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="pages-tests-")
        self.root = Path(self.temp.name)
        self.generated = self.root / "generated"
        self.generated.mkdir()
        self.output = self.root / "pages-site"
        self.sha = "a" * 40
        self.filename = "posters-small-001.png"
        (self.generated / self.filename).write_bytes(b"sample atlas bytes")
        self.write_manifest(self.filename)

    def write_manifest(self, filename):
        (self.generated / "manifest.json").write_text(json.dumps({"pages": [{"file": filename}]}))

    def tearDown(self):
        self.temp.cleanup()

    def test_static_paths_and_crawler_directives(self):
        manifest = pages.prepare(self.generated, self.output, self.sha)
        image_path = self.filename
        self.assertEqual(manifest["pages"][0]["file"], image_path)
        self.assertEqual((self.output / image_path).read_bytes(), b"sample atlas bytes")
        self.assertEqual(manifest["build_revision"], self.sha)
        self.assertIn("noindex, nofollow, noarchive, noimageindex", (self.output / "index.html").read_text())
        self.assertNotIn("href=", (self.output / "index.html").read_text())
        self.assertEqual((self.output / "robots.txt").read_text(), "User-agent: *\nDisallow: /\n")
        self.assertTrue((self.output / ".nojekyll").is_file())
        original = json.loads((self.generated / "manifest.json").read_text())
        self.assertEqual(original["pages"][0]["file"], self.filename)

    def test_replaces_content_without_changing_url(self):
        pages.prepare(self.generated, self.output, self.sha)
        (self.generated / self.filename).write_bytes(b"updated atlas bytes")
        manifest = pages.prepare(self.generated, self.output, "b" * 40)
        self.assertEqual(manifest["pages"][0]["file"], self.filename)
        self.assertEqual((self.output / self.filename).read_bytes(), b"updated atlas bytes")
        self.assertFalse((self.output / "builds").exists())

    def test_invalid_input_preserves_previous_output(self):
        pages.prepare(self.generated, self.output, self.sha)
        before = (self.output / "manifest.json").read_bytes()
        self.write_manifest("../secret.png")
        with self.assertRaises(ValueError):
            pages.prepare(self.generated, self.output, "b" * 40)
        self.assertEqual((self.output / "manifest.json").read_bytes(), before)
        with self.assertRaises(ValueError):
            pages.prepare(self.generated, self.output, "not-a-sha")

    def test_refuses_unowned_or_overlapping_directory(self):
        self.output.mkdir()
        (self.output / "important.txt").write_text("keep")
        with self.assertRaises(ValueError):
            pages.prepare(self.generated, self.output, self.sha)
        with self.assertRaises(ValueError):
            pages.prepare(self.generated, self.generated, self.sha)
        self.assertTrue((self.output / "important.txt").exists())


if __name__ == "__main__":
    unittest.main()
