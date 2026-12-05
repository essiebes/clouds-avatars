import importlib.util
import json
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
        config = Path(__file__).resolve().parents[1] / "atlas-layout.json"
        self.layout = builder.load_layout(config)
        self.folders = [g["folder"] for a in self.layout["atlases"] for g in a["groups"]]
        (self.root / "atlas-layout.json").write_bytes(config.read_bytes())
        for category in self.folders:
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
        self.assertEqual(len(manifest["pages"]), 8)
        small_pages = [p for p in manifest["pages"] if p["file"].startswith("posters-small-")]
        for page in small_pages:
            with Image.open(output / page["file"]) as atlas:
                r = page["slots"][4]["rect_top_left"]
                self.assertEqual(atlas.size, (page["atlas_size"], page["atlas_size"]))
                x, y = r["x"], r["y"]
                scale = page["atlas_size"] // 2048
                self.assertEqual(atlas.getpixel((x + 300 * scale, y + 50 * scale)), (0, 0, 255))
                self.assertEqual(atlas.getpixel((x + 300 * scale, y + 550 * scale)), (255, 0, 0))
                self.assertEqual(atlas.getpixel((x - scale, y + 50 * scale)),
                                 atlas.getpixel((x, y + 50 * scale)))
        self.assertEqual(small_pages[0]["slots"][0]["uv_rect"], small_pages[2]["slots"][0]["uv_rect"])
        for category in self.folders:
            for path in (self.root / category).iterdir():
                path.unlink()
        empty = builder.build(self.root, output)
        self.assertEqual(empty["pages"], [])
        self.assertEqual(list(output.glob("*.png")), [])

    def test_2k_only_and_scaled_layout(self):
        self.layout["output_sizes"] = [2048]
        (self.root / "atlas-layout.json").write_text(json.dumps(self.layout))
        self.picture("Small Posters", "square.png")
        manifest = builder.build(self.root, self.root / "generated")
        self.assertEqual(len(manifest["pages"]), 1)
        page = manifest["pages"][0]
        self.assertEqual(page["file"], "posters-small-2k-001.png")
        self.assertEqual(page["gap_pixels"], 2)
        self.assertEqual(page["padding_pixels"], 1)
        self.assertEqual(page["slots"][0]["rect_bottom_left"],
                         {"x": 2, "y": 2, "width": 715, "height": 1020})
        self.assertFalse(list((self.root / "generated").glob("*-4k-*.png")))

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
        content = builder.paste_slot(atlas, path, rect, 2, background="#262626")
        self.assertEqual(content, (0, 37, 100, 25))
        self.assertEqual(atlas.getpixel((60, 3990)), (38, 38, 38))
        self.assertEqual(atlas.getpixel((60, 4030)), (19, 147, 19))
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
        groups = {g["folder"]: g["islands"] for a in self.layout["atlases"] for g in a["groups"]}
        medium, small = groups["Medium Posters"], groups["Small Posters"]
        self.assertEqual(medium[1][0] - (medium[0][0] + medium[0][2]), 4)
        self.assertEqual(medium[2][1] - (medium[0][1] + medium[0][3]), 4)
        self.assertEqual(small[1][1] - (small[0][1] + small[0][3]), 4)
        self.assertEqual({tuple(r[2:]) for r in medium}, {(1430, 2040)})
        self.assertEqual({tuple(r[2:]) for r in small}, {(1212, 1212)})

    def test_cover_crops_without_distortion(self):
        path = self.root / "Small Posters" / "wide.png"
        with Image.new("RGB", (300, 100), "red") as image:
            image.paste("blue", (100, 0, 200, 100))
            image.save(path)
        with Image.new("RGB", (100, 100), "white") as atlas:
            content = builder.paste_slot(atlas, path, (0, 0, 100, 100), 0, "cover")
            self.assertEqual(content, (0, 0, 100, 100))
            self.assertEqual(atlas.getpixel((50, 50)), (0, 0, 255))
            self.assertEqual(atlas.getpixel((10, 10)), (0, 0, 255))
            builder.paste_slot(atlas, path, (0, 0, 100, 100), 0, "cover", (0, 0.5))
            self.assertEqual(atlas.getpixel((50, 50)), (255, 0, 0))

    def test_rejects_invalid_layout(self):
        path = self.root / "atlas-layout.json"
        self.layout["atlases"][0]["groups"][0]["fit"] = "stretch"
        path.write_text(json.dumps(self.layout))
        with self.assertRaises(ValueError):
            builder.load_layout(path)
        self.layout["atlases"][0]["groups"][0]["fit"] = "cover"
        self.layout["atlases"][0]["groups"][0]["islands"][1][0] -= 1
        path.write_text(json.dumps(self.layout))
        with self.assertRaises(ValueError):
            builder.load_layout(path)

    def test_config_controls_rendered_layout_and_fit(self):
        self.layout["size"] = 128
        self.layout["output_sizes"] = [128]
        for atlas in self.layout["atlases"]:
            atlas["gap"], atlas["padding"] = 4, 2
            for index, group in enumerate(atlas["groups"]):
                group["fit"] = "fit"
                group["islands"] = [[4 + 60 * index, 4, 40, 40]]
        (self.root / "atlas-layout.json").write_text(json.dumps(self.layout))
        self.picture("Small Posters", "wide.png", (80, 20))
        manifest = builder.build(self.root, self.root / "generated")
        slot = manifest["pages"][0]["slots"][1]
        self.assertEqual(slot["content_rect_in_slot_top_left"], [0, 15, 40, 10])
        self.assertEqual(slot["rect_bottom_left"]["x"], 64)
        self.assertEqual(slot["fit"], "fit")
        with Image.open(self.root / "generated" / manifest["pages"][0]["file"]) as atlas:
            self.assertEqual(atlas.size, (128, 128))


if __name__ == "__main__":
    unittest.main()
