#!/usr/bin/env python3
"""Build fixed-layout atlas pages matching the existing Unity poster UVs."""
from __future__ import annotations

import argparse
import hashlib
import json
import math
from pathlib import Path
import shutil
import sys
import tempfile
import warnings

from PIL import Image, ImageOps

SIZE = 4096
EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
# Rectangles use Unity's bottom-left pixel origin. Images are always upright.
MEDIUM = [(4, 4, 1430, 2040), (1438, 4, 1430, 2040),
          (4, 2048, 1430, 2040), (1438, 2048, 1430, 2040)]
SMALL = [(2872, 4, 1212, 1212), (2872, 1220, 1212, 1212)]
# Keep the existing large-poster UVs unchanged (8px gap, 4px extrusion each).
LARGE = [(4, 4, 4088, 2040), (4, 2052, 4088, 2040)]
GROUPS = {"Small Posters": SMALL, "Medium Posters": MEDIUM, "Large Posters": LARGE}
MARKER = ".poster-atlas-output"
MARKER_CONTENT = "poster-atlas-generator-v1\n"


def discover(root: Path) -> dict[str, list[Path]]:
    groups = {}
    for name in GROUPS:
        folder = root / name
        if not folder.is_dir():
            raise ValueError(f"Missing input folder: {folder}")
        files = sorted((p for p in folder.rglob("*") if p.is_file()
                        and p.suffix.lower() in EXTENSIONS),
                       key=lambda p: p.relative_to(root).as_posix())
        for path in files:
            if path.is_symlink() or not path.resolve().is_relative_to(folder.resolve()):
                raise ValueError(f"Input must not link outside its folder: {path}")
            try:
                with warnings.catch_warnings():
                    warnings.simplefilter("error", Image.DecompressionBombWarning)
                    with Image.open(path) as image:
                        if getattr(image, "n_frames", 1) != 1:
                            raise ValueError("Animated/multi-page images are not supported")
                        image.verify()
            except Exception as exc:
                raise ValueError(f"Invalid image {path}: {exc}") from exc
        groups[name] = files
    return groups


def load_image(path: Path) -> Image.Image:
    with Image.open(path) as original:
        oriented = ImageOps.exif_transpose(original).convert("RGBA")
        background = Image.new("RGBA", oriented.size, "white")
        background.alpha_composite(oriented)
        return background.convert("RGB")


def paste_slot(atlas: Image.Image, path: Path | None,
               rect: tuple[int, int, int, int], padding: int) -> tuple[int, int, int, int]:
    x, bottom, width, height = rect
    top = SIZE - bottom - height
    slot = Image.new("RGB", (width, height), "white")
    content = (0, 0, 0, 0)
    if path is not None:
        with load_image(path) as image:
            fitted = ImageOps.contain(image, (width, height), Image.Resampling.LANCZOS)
            left = (width - fitted.width) // 2
            upper = (height - fitted.height) // 2
            slot.paste(fitted, (left, upper))
            content = (left, upper, fitted.width, fitted.height)
            fitted.close()
    atlas.paste(slot, (x, top))
    p = padding
    for crop, target, position in [
        ((0, 0, width, 1), (width, p), (x, top - p)),
        ((0, height - 1, width, height), (width, p), (x, top + height)),
        ((0, 0, 1, height), (p, height), (x - p, top)),
        ((width - 1, 0, width, height), (p, height), (x + width, top)),
        ((0, 0, 1, 1), (p, p), (x - p, top - p)),
        ((width - 1, 0, width, 1), (p, p), (x + width, top - p)),
        ((0, height - 1, 1, height), (p, p), (x - p, top + height)),
        ((width - 1, height - 1, width, height), (p, p), (x + width, top + height)),
    ]:
        with slot.crop(crop) as edge:
            with edge.resize(target, Image.Resampling.NEAREST) as expanded:
                atlas.paste(expanded, position)
    slot.close()
    return content


def render_page(root: Path, stage: Path, name: str, page: int,
                groups: dict[str, list[Path]], categories: list[str],
                hashes: dict[str, str]) -> dict:
    atlas = Image.new("RGB", (SIZE, SIZE), "white")
    slots = []
    for category in categories:
        rects = GROUPS[category]
        images = groups[category]
        for index, rect in enumerate(rects):
            ordinal = page * len(rects) + index
            path = images[ordinal % len(images)] if images else None
            source = path.relative_to(root).as_posix() if path else None
            content = paste_slot(atlas, path, rect, 4 if category == "Large Posters" else 2)
            x, y, width, height = rect
            slots.append({
                "category": category, "slot": index + 1, "source": source,
                "sha256": hashes.get(source), "repeated": bool(images and ordinal >= len(images)),
                "rect_bottom_left": {"x": x, "y": y, "width": width, "height": height},
                "rect_top_left": {"x": x, "y": SIZE - y - height, "width": width, "height": height},
                "uv_rect": [x / SIZE, y / SIZE, width / SIZE, height / SIZE],
                "content_rect_in_slot_top_left": list(content), "image_rotation_degrees": 0,
            })
    filename = f"{name}-{page + 1:03d}.png"
    atlas.save(stage / filename, optimize=True)
    atlas.close()
    return {"file": filename, "page": page + 1, "slots": slots}


def build(root: Path, output: Path) -> dict:
    root, output = root.resolve(), output.resolve()
    if output == root or root.is_relative_to(output):
        raise ValueError("Output must not contain the repository")
    protected = [root / name for name in GROUPS] + [root / "scripts", root / ".git", root / ".github"]
    if any(output == p or output.is_relative_to(p) or p.is_relative_to(output) for p in protected):
        raise ValueError("Output overlaps source files or repository infrastructure")
    if output.exists():
        marker = output / MARKER
        if not marker.is_file() or marker.read_text(encoding="utf-8") != MARKER_CONTENT:
            raise ValueError(f"Refusing to replace unowned output directory: {output}")
    groups = discover(root)
    hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for files in groups.values() for p in files}
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".atlas-stage-", dir=output.parent))
    backup = None
    try:
        small_count = max(math.ceil(len(groups["Small Posters"]) / 2),
                          math.ceil(len(groups["Medium Posters"]) / 4))
        large_count = math.ceil(len(groups["Large Posters"]) / 2)
        pages = [render_page(root, stage, "posters-small", i, groups,
                             ["Medium Posters", "Small Posters"], hashes)
                 for i in range(small_count)]
        pages += [render_page(root, stage, "posters-large", i, groups,
                              ["Large Posters"], hashes) for i in range(large_count)]
        included = {s["source"] for page in pages for s in page["slots"] if s["source"]}
        if included != set(hashes):
            raise RuntimeError("Coverage check failed: not every input was included")
        manifest = {"schema_version": 1, "atlas_size": SIZE, "fit": "contain",
                    "background": "white", "image_orientation": "upright (EXIF applied)",
                    "small_island_gap_pixels": 4, "small_edge_padding_pixels": 2,
                    "large_island_gap_pixels": 8, "large_edge_padding_pixels": 4,
                    "input_counts": {k: len(v) for k, v in groups.items()},
                    "unique_images_included": len(included), "pages": pages}
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (stage / MARKER).write_text(MARKER_CONTENT, encoding="utf-8")
        if output.exists():
            backup = Path(tempfile.mkdtemp(prefix=".atlas-backup-", dir=output.parent))
            backup.rmdir()
            output.rename(backup)
        try:
            stage.rename(output)
        except OSError:
            if backup is not None:
                backup.rename(output)
                backup = None
            raise
        if backup is not None:
            shutil.rmtree(backup)
        return manifest
    finally:
        if stage.exists():
            shutil.rmtree(stage)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--root", type=Path, default=Path(__file__).resolve().parents[1])
    parser.add_argument("--output", type=Path, help="Output directory (default: ROOT/generated)")
    args = parser.parse_args()
    try:
        manifest = build(args.root, args.output or args.root / "generated")
    except Exception as exc:
        print(f"Atlas build failed: {exc}", file=sys.stderr)
        return 1
    print(f"Built {len(manifest['pages'])} atlas page(s); included all "
          f"{manifest['unique_images_included']} source image(s).")
    for group, count in manifest["input_counts"].items():
        print(f"  {group}: {count}")
    if not manifest["pages"]:
        print("No images found; wrote an empty manifest, not placeholder atlas pages.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
