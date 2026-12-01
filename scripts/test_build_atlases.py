import importlib.util
from pathlib import Path
import tempfile
import unittest

from PIL import Image

spec = importlib.util.spec_from_file_location("atlas_builder", Path(__file__).with_name("build_atlases.py"))
builder = importlib.util.module_from_spec(spec)
spec.loader.exec_module(builder)


class AtlasTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="poster-tests-")
        self.root = Path(self.temp.name)
        for category in builder.GROUPS:
            (self.root / category).mkdir()

    def tearDown(self):
        self.temp.cleanup()

    def picture(self, category, name, size=(20, 20)):
        path = self.root / category / name
        image = Image.new("RGB", size, "red")
        for y in range(size[1] // 2):
            for x in range(size[0]):
                image.putpixel((x, y), (0, 0, 255))
        image.save(path)
        image.close()
        return path

    def test_overflow_coverage_orientation_gutter_and_stale_cleanup(self):
        for i in range(3):
            self.picture("Small Posters", f"square-{i}.png")
        for i in range(5):
            self.picture("Medium Posters", f"portrait-{i}.png", (7, 10))
        for i in range(3):
            self.picture("Large Posters", f"landscape-{i}.png", (20, 10))
        output = self.root / "generated"
        manifest = builder.build(self.root, output)
        self.assertEqual(manifest["unique_images_included"], 11)
        self.assertEqual(len(manifest["pages"]), 4)
        page = manifest["pages"][0]
        with Image.open(output / page["file"]) as atlas:
            r = page["slots"][4]["rect_top_left"]
            self.assertEqual(atlas.size, (4096, 4096))
            x, y = r["x"], r["y"]
            self.assertEqual(atlas.getpixel((x + 600, y + 100)), (0, 0, 255))
            self.assertEqual(atlas.getpixel((x + 600, y + 1100)), (255, 0, 0))
            self.assertEqual(atlas.getpixel((x - 2, y + 100)), atlas.getpixel((x, y + 100)))
        for category in builder.GROUPS:
            for path in (self.root / category).iterdir():
                path.unlink()
        empty = builder.build(self.root, output)
        self.assertEqual(empty["pages"], [])
        self.assertEqual(list(output.glob("*.png")), [])

    def test_corrupt_input_preserves_previous_build(self):
        output = self.root / "generated"
        builder.build(self.root, output)
        previous = (output / "manifest.json").read_bytes()
        (self.root / "Small Posters" / "broken.png").write_text("not an image")
        with self.assertRaises(ValueError):
            builder.build(self.root, output)
        self.assertEqual((output / "manifest.json").read_bytes(), previous)

    def test_refuses_unowned_or_source_output(self):
        output = self.root / "unowned"
        output.mkdir()
        (output / "important.txt").write_text("keep")
        with self.assertRaises(ValueError):
            builder.build(self.root, output)
        with self.assertRaises(ValueError):
            builder.build(self.root, self.root / "Small Posters")
        self.assertTrue((output / "important.txt").exists())

    def test_contain_transparency_and_exif(self):
        path = self.root / "Small Posters" / "transparent.png"
        image = Image.new("RGBA", (40, 10), (0, 255, 0, 128))
        image.save(path)
        image.close()
        atlas = Image.new("RGB", (4096, 4096), "black")
        rect = (10, 10, 100, 100)
        content = builder.paste_slot(atlas, path, rect, 2)
        self.assertEqual(content, (0, 37, 100, 25))
        self.assertEqual(atlas.getpixel((60, 3990)), (255, 255, 255))
        self.assertEqual(atlas.getpixel((60, 4030)), (127, 255, 127))
        atlas.close()
        jpeg = self.root / "Medium Posters" / "oriented.jpg"
        image = Image.new("RGB", (30, 10), "red")
        exif = image.getexif()
        exif[274] = 6
        image.save(jpeg, exif=exif)
        image.close()
        with builder.load_image(jpeg) as loaded:
            self.assertEqual(loaded.size, (10, 30))

    def test_small_gap_and_equal_sizes(self):
        self.assertEqual(builder.MEDIUM[1][0] - (builder.MEDIUM[0][0] + builder.MEDIUM[0][2]), 4)
        self.assertEqual(builder.MEDIUM[2][1] - (builder.MEDIUM[0][1] + builder.MEDIUM[0][3]), 4)
        self.assertEqual(builder.SMALL[1][1] - (builder.SMALL[0][1] + builder.SMALL[0][3]), 4)
        self.assertEqual({r[2:] for r in builder.MEDIUM}, {(1430, 2040)})
        self.assertEqual({r[2:] for r in builder.SMALL}, {(1212, 1212)})


if __name__ == "__main__":
    unittest.main()
