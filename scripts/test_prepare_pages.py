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
        self.avatars = self.root / "avatars.csv"
        self.avatars.write_bytes(b"name;id\n# No mappings yet.\n")
        self.sha = "a" * 40
        self.filename = "posters-small-2k-001.png"
        with Image.new("RGB", (2048, 2048), "red") as image:
            image.save(self.generated / self.filename)
        self.write_manifest(self.filename)

    def prepare(self, generated, output, revision):
        return pages.prepare(generated, output, revision, self.avatars)

    def write_manifest(self, filename):
        (self.generated / "manifest.json").write_text(json.dumps({"pages": [{"file": filename, "atlas_size": 2048}]}))

    def tearDown(self):
        self.temp.cleanup()

    def test_static_paths_and_crawler_directives(self):
        manifest = self.prepare(self.generated, self.output, self.sha)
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

    def test_avatar_csv_is_copied_unchanged_and_updated_at_root(self):
        content = ("﻿# Pedestal mappings\r\n\r\nname;id\r\n"
                   "Entrée;avtr_12345678-1234-1234-1234-123456789abc\r\n").encode("utf-8")
        self.avatars.write_bytes(content)
        self.prepare(self.generated, self.output, self.sha)
        self.assertEqual((self.output / "avatars.csv").read_bytes(), content)
        self.assertEqual(self.avatars.read_bytes(), content)
        self.assertEqual((self.generated / self.filename).read_bytes(),
                         (self.output / self.filename).read_bytes())
        replacement = b"name;id\n# All mappings removed.\n"
        self.avatars.write_bytes(replacement)
        self.prepare(self.generated, self.output, "b" * 40)
        self.assertEqual((self.output / "avatars.csv").read_bytes(), replacement)

    def test_avatar_csv_is_published_without_any_atlases(self):
        (self.generated / "manifest.json").write_text(json.dumps({"pages": []}))
        manifest = self.prepare(self.generated, self.output, self.sha)
        self.assertEqual(manifest["pages"], [])
        self.assertEqual((self.output / "avatars.csv").read_bytes(), self.avatars.read_bytes())
        self.assertEqual(list(self.output.glob("*.png")), [])

    def test_default_repository_csv_is_published(self):
        pages.prepare(self.generated, self.output, self.sha)
        self.assertEqual((self.output / "avatars.csv").read_bytes(), pages.AVATARS.read_bytes())

    def test_avatar_csv_validation(self):
        avatar_id = "avtr_12345678-1234-1234-1234-123456789abc"
        for content in ("", "# Empty mappings\n\n", "name;id\n", f"Lobby;{avatar_id}\n",
                        f"# Header after comment\n\nname;id\n Lobby ; {avatar_id} \n",
                        f" NaMe ; ID \nLobby;{avatar_id}\n",
                        "left;", ";", " ; \n;\n", ";\nname;id\nleft; \n",
                        f"name;id\nleft;\n;\nright;{avatar_id}\n"):
            with self.subTest(valid=content):
                pages.validate_avatars(content.encode("utf-8"))
        for content in ("Lobby,id", "Lobby;not-an-avatar", f";{avatar_id}",
                        f"Lobby;{avatar_id};extra", f'"Lobby;West";{avatar_id}',
                        f'"Lobby\nWest";{avatar_id}', f'Lobby;"{avatar_id}"',
                        f"Lobby;{avatar_id}\nLobby;{avatar_id}",
                        f"Lobby;{avatar_id}\n lobby ;{avatar_id}",
                        f"Entrée;{avatar_id}\n ENTRÉE ;{avatar_id}",
                        f"Lobby;{avatar_id.upper()}", "name;id\nname;id",
                        "left;\n LEFT ;", f"left;\nleft;{avatar_id}",
                        f"left;{avatar_id}\nLEFT;", ";invalid", "left", ";;",
                        f"name;id\nleft;bad;extra\nright;{avatar_id}\n",
                        f"name;id\nleft\nright;{avatar_id}\n",
                        f"name;id\nleft;bad\nright;{avatar_id}\n"):
            with self.subTest(loader_handled=content):
                original = content.encode("utf-8")
                pages.validate_avatars(original)
                self.avatars.write_bytes(original)
                self.prepare(self.generated, self.output, self.sha)
                self.assertEqual((self.output / "avatars.csv").read_bytes(), original)
        with self.assertRaises(UnicodeDecodeError):
            pages.validate_avatars(b"\xff")

    def test_fallback_csv_variants_are_published_unchanged(self):
        for content in (b"", b"name;id\n", b"\n ; \r\n;\r",
                        b"name;id\nleft;\n;\nright;avtr_12345678-1234-1234-1234-123456789abc\n"):
            with self.subTest(content=content):
                self.avatars.write_bytes(content)
                self.prepare(self.generated, self.output, self.sha)
                self.assertEqual((self.output / "avatars.csv").read_bytes(), content)
                self.assertEqual((self.generated / self.filename).read_bytes(),
                                 (self.output / self.filename).read_bytes())

    def test_avatar_csv_utf16_character_limit(self):
        for content in ("#" + "x" * 65_535, "#x" + "\U0001f600" * 32_767):
            with self.subTest(boundary=content[:2]):
                pages.validate_avatars(content.encode("utf-8"))
                with self.assertRaisesRegex(ValueError, "65,536 UTF-16 characters"):
                    pages.validate_avatars((content + "x").encode("utf-8"))
        # The BOM also occupies one UTF-16 character in the downloaded text.
        with self.assertRaisesRegex(ValueError, "65,536 UTF-16 characters"):
            pages.validate_avatars(("﻿#" + "x" * 65_535).encode("utf-8"))

    def test_avatar_csv_line_limit(self):
        for newline in ("\n", "\r\n", "\r"):
            with self.subTest(newline=newline):
                pages.validate_avatars((newline.join(["# Comment"] * 512)).encode("utf-8"))
                pages.validate_avatars((newline * 511).encode("utf-8"))
                with self.assertRaisesRegex(ValueError, "512 lines"):
                    pages.validate_avatars((newline * 512).encode("utf-8"))
        pages.validate_avatars(("\r\n\r\n\n\r" * 100).encode("utf-8"))
        with self.assertRaisesRegex(ValueError, "512 lines"):
            pages.validate_avatars(("\r\n\r\n\n\r" * 128).encode("utf-8"))

    def test_oversized_avatar_csv_preserves_previous_output(self):
        self.prepare(self.generated, self.output, self.sha)
        before = {path.name: path.read_bytes() for path in self.output.iterdir()}
        for content in (b"#" + b"x" * 65_536, b"\n" * 512):
            with self.subTest(limit=content[:1]):
                self.avatars.write_bytes(content)
                with self.assertRaisesRegex(ValueError, "avatars.csv exceeds"):
                    self.prepare(self.generated, self.output, "b" * 40)
                self.assertEqual({path.name: path.read_bytes() for path in self.output.iterdir()}, before)

    def test_invalid_or_missing_avatar_csv_preserves_previous_output(self):
        self.prepare(self.generated, self.output, self.sha)
        before = {path.name: path.read_bytes() for path in self.output.iterdir()}
        self.avatars.write_bytes(b"Lobby;\xff\n")
        with self.assertRaises(UnicodeDecodeError):
            self.prepare(self.generated, self.output, "b" * 40)
        self.avatars.unlink()
        with self.assertRaisesRegex(ValueError, "Missing or linked avatar CSV"):
            self.prepare(self.generated, self.output, "b" * 40)
        self.assertEqual({path.name: path.read_bytes() for path in self.output.iterdir()}, before)

    def test_refuses_avatar_input_inside_output(self):
        self.prepare(self.generated, self.output, self.sha)
        with self.assertRaisesRegex(ValueError, "must not be inside Pages output"):
            pages.prepare(self.generated, self.output, self.sha, self.output / "avatars.csv")
        self.assertTrue(self.avatars.is_file())

    def test_4k_is_published_without_resizing(self):
        name = "posters-large-4k-001.png"
        with Image.new("RGB", (4096, 4096), "green") as image:
            image.save(self.generated / name)
        manifest = {"pages": [{"file": self.filename, "atlas_size": 2048},
                              {"file": name, "atlas_size": 4096}]}
        (self.generated / "manifest.json").write_text(json.dumps(manifest))
        self.prepare(self.generated, self.output, self.sha)
        self.assertEqual((self.generated / name).read_bytes(), (self.output / name).read_bytes())
        self.assertEqual((self.generated / self.filename).read_bytes(),
                         (self.output / self.filename).read_bytes())
        self.assertFalse((self.output / "posters-small-001.png").exists())

    def test_rejects_resolution_mismatch(self):
        with Image.new("RGB", (4096, 4096), "red") as image:
            image.save(self.generated / self.filename)
        with self.assertRaises(ValueError):
            self.prepare(self.generated, self.output, self.sha)

    def test_replaces_content_without_changing_url(self):
        self.prepare(self.generated, self.output, self.sha)
        with Image.new("RGB", (2048, 2048), "blue") as image:
            image.save(self.generated / self.filename)
        manifest = self.prepare(self.generated, self.output, "b" * 40)
        self.assertEqual(manifest["pages"][0]["file"], self.filename)
        with Image.open(self.output / self.filename) as image:
            self.assertEqual(image.getpixel((100, 100)), (0, 0, 255))
        self.assertFalse((self.output / "builds").exists())

    def test_invalid_input_preserves_previous_output(self):
        self.prepare(self.generated, self.output, self.sha)
        before = (self.output / "manifest.json").read_bytes()
        self.write_manifest("../secret.png")
        with self.assertRaises(ValueError):
            self.prepare(self.generated, self.output, "b" * 40)
        self.assertEqual((self.output / "manifest.json").read_bytes(), before)
        with self.assertRaises(ValueError):
            self.prepare(self.generated, self.output, "not-a-sha")

    def test_refuses_unowned_or_overlapping_directory(self):
        self.output.mkdir()
        (self.output / "important.txt").write_text("keep")
        with self.assertRaises(ValueError):
            self.prepare(self.generated, self.output, self.sha)
        with self.assertRaises(ValueError):
            self.prepare(self.generated, self.generated, self.sha)
        self.assertTrue((self.output / "important.txt").exists())


if __name__ == "__main__":
    unittest.main()
