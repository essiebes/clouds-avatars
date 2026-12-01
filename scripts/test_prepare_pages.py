import importlib.util
import json
from pathlib import Path
import tempfile
import unittest

from PIL import Image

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
        self.filename = "posters-small-2k-001.png"
        with Image.new("RGB", (2048, 2048), "red") as image:
            image.save(self.generated / self.filename)
        self.write_manifest(self.filename)

    def write_manifest(self, filename):
        (self.generated / "manifest.json").write_text(json.dumps({"pages": [{"file": filename, "atlas_size": 2048}]}))

    def tearDown(self):
        self.temp.cleanup()

    def test_static_paths_and_crawler_directives(self):
        manifest = pages.prepare(self.generated, self.output, self.sha)
        image_path = self.filename
        self.assertEqual(manifest["pages"][0]["file"], image_path)
        with Image.open(self.output / image_path) as image:
            self.assertEqual(image.size, (2048, 2048))
            self.assertEqual(image.getpixel((100, 100)), (255, 0, 0))
        with Image.open(self.generated / self.filename) as original:
            self.assertEqual(original.size, (2048, 2048))
        self.assertEqual(manifest["build_revision"], self.sha)
        self.assertIn("noindex, nofollow, noarchive, noimageindex", (self.output / "index.html").read_text())
        self.assertNotIn("href=", (self.output / "index.html").read_text())
        self.assertEqual((self.output / "robots.txt").read_text(), "User-agent: *\nDisallow: /\n")
        self.assertTrue((self.output / ".nojekyll").is_file())
        original = json.loads((self.generated / "manifest.json").read_text())
        self.assertEqual(original["pages"][0]["file"], self.filename)

    def test_4k_is_published_without_resizing(self):
        name = "posters-large-4k-001.png"
        with Image.new("RGB", (4096, 4096), "green") as image:
            image.save(self.generated / name)
        manifest = {"pages": [{"file": self.filename, "atlas_size": 2048},
                              {"file": name, "atlas_size": 4096}]}
        (self.generated / "manifest.json").write_text(json.dumps(manifest))
        pages.prepare(self.generated, self.output, self.sha)
        self.assertEqual((self.generated / name).read_bytes(), (self.output / name).read_bytes())
        self.assertEqual((self.generated / self.filename).read_bytes(),
                         (self.output / self.filename).read_bytes())
        self.assertFalse((self.output / "posters-small-001.png").exists())

    def test_rejects_resolution_mismatch(self):
        with Image.new("RGB", (4096, 4096), "red") as image:
            image.save(self.generated / self.filename)
        with self.assertRaises(ValueError):
            pages.prepare(self.generated, self.output, self.sha)

    def test_replaces_content_without_changing_url(self):
        pages.prepare(self.generated, self.output, self.sha)
        with Image.new("RGB", (2048, 2048), "blue") as image:
            image.save(self.generated / self.filename)
        manifest = pages.prepare(self.generated, self.output, "b" * 40)
        self.assertEqual(manifest["pages"][0]["file"], self.filename)
        with Image.open(self.output / self.filename) as image:
            self.assertEqual(image.getpixel((100, 100)), (0, 0, 255))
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
