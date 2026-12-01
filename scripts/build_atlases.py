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

from PIL import Image, ImageColor, ImageOps

EXTENSIONS = {".png", ".jpg", ".jpeg", ".webp", ".bmp", ".tif", ".tiff"}
MARKER = ".poster-atlas-output"
MARKER_CONTENT = "poster-atlas-generator-v1\n"


def load_layout(path: Path) -> dict:
    layout = json.loads(path.read_text(encoding="utf-8"))
    size = layout["size"]
    if type(size) is not int or not 1 <= size <= 8192:
        raise ValueError("Atlas size must be an integer between 1 and 8192")
    outputs = layout["output_sizes"]
    if not outputs or any(type(v) is not int or not 1 <= v <= 8192 for v in outputs):
        raise ValueError("Output sizes must be integers between 1 and 8192")
    if len(set(outputs)) != len(outputs):
        raise ValueError("Output sizes must be unique")
    if layout["pixel_origin"] != "bottom-left":
        raise ValueError("Island coordinates must use bottom-left pixel origin")
    ImageColor.getrgb(layout["background"])
    names, folders = set(), set()
    if not layout["atlases"]:
        raise ValueError("Layout must include at least one atlas")
    for atlas in layout["atlases"]:
        name = atlas["name"]
        if name not in {"posters-small", "posters-large"} or name in names:
            raise ValueError("Atlas names must be unique: posters-small or posters-large")
        names.add(name)
        gap, padding = atlas["gap"], atlas["padding"]
        if any(type(v) is not int or v < 0 for v in (gap, padding)) or padding * 2 > gap:
            raise ValueError(f"Invalid gap/padding in {name}")
        bounds = []
        if not atlas["groups"]:
            raise ValueError(f"No image groups in {name}")
        for group in atlas["groups"]:
            folder = group["folder"]
            if folder not in {"Small Posters", "Medium Posters", "Large Posters"} or folder in folders:
                raise ValueError("Each poster folder must occur exactly once")
            folders.add(folder)
            if group["fit"] not in {"cover", "fit"}:
                raise ValueError(f"Fitting mode must be cover or fit: {folder}")
            center = group["centering"]
            if len(center) != 2 or any(type(v) not in (int, float) or not 0 <= v <= 1 for v in center):
                raise ValueError(f"Centering must be two numbers in [0, 1]: {folder}")
            if not group["islands"]:
                raise ValueError(f"No islands for {folder}")
            for rect in group["islands"]:
                if len(rect) != 4 or any(type(v) is not int for v in rect):
                    raise ValueError("Islands must be integer [x, y, width, height] arrays")
                for output in outputs:
                    if any(v * output % size != 0 for v in rect + [gap, padding]):
                        raise ValueError(f"Island, gap and padding must scale to whole pixels at {output}px")
                x, y, w, h = rect
                if w <= 0 or h <= 0 or min(x, y) < padding or max(x + w, y + h) > size - padding:
                    raise ValueError(f"Island or edge padding outside atlas: {rect}")
                for bx, by, bw, bh in bounds:
                    if not (x >= bx + bw + gap or bx >= x + w + gap
                            or y >= by + bh + gap or by >= y + h + gap):
                        raise ValueError(f"Islands overlap or violate {gap}px gap: {rect}")
                bounds.append(rect)
    if folders != {"Small Posters", "Medium Posters", "Large Posters"}:
        raise ValueError("Layout must include all three poster folders")
    return layout


def discover(root: Path, folders: list[str]) -> dict[str, list[Path]]:
    groups = {}
    for name in folders:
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


def load_image(path: Path, background: str = "white") -> Image.Image:
    with Image.open(path) as original:
        with ImageOps.exif_transpose(original).convert("RGBA") as oriented:
            with Image.new("RGBA", oriented.size, background) as composite:
                composite.alpha_composite(oriented)
                return composite.convert("RGB")


def paste_slot(atlas: Image.Image, path: Path | None,
               rect: tuple[int, int, int, int], padding: int, fit: str = "fit",
               centering: tuple[float, float] = (0.5, 0.5),
               background: str = "white") -> tuple[int, int, int, int]:
    x, bottom, width, height = rect
    top = atlas.height - bottom - height
    slot = Image.new("RGB", (width, height), background)
    content = (0, 0, 0, 0)
    if path is not None:
        with load_image(path, background) as image:
            if fit == "cover":
                fitted = ImageOps.fit(image, (width, height), Image.Resampling.LANCZOS,
                                      centering=centering)
            elif fit == "fit":
                fitted = ImageOps.contain(image, (width, height), Image.Resampling.LANCZOS)
            else:
                raise ValueError(f"Unknown fitting mode: {fit}")
            left = int((width - fitted.width) * centering[0])
            upper = int((height - fitted.height) * centering[1])
            slot.paste(fitted, (left, upper))
            content = (left, upper, fitted.width, fitted.height)
            fitted.close()
    atlas.paste(slot, (x, top))
    if padding == 0:
        slot.close()
        return content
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


def render_page(root: Path, stage: Path, definition: dict, page: int, size: int,
                groups: dict[str, list[Path]], layout: dict, hashes: dict[str, str]) -> dict:
    reference_size = layout["size"]
    padding = definition["padding"] * size // reference_size
    atlas = Image.new("RGB", (size, size), layout["background"])
    slots = []
    for group in definition["groups"]:
        category = group["folder"]
        rects = group["islands"]
        images = groups[category]
        for index, reference_rect in enumerate(rects):
            rect = tuple(v * size // reference_size for v in reference_rect)
            ordinal = page * len(rects) + index
            path = images[ordinal % len(images)] if images else None
            source = path.relative_to(root).as_posix() if path else None
            content = paste_slot(atlas, path, rect, padding,
                                 group["fit"], tuple(group["centering"]), layout["background"])
            x, y, width, height = rect
            slots.append({
                "category": category, "slot": index + 1, "source": source,
                "sha256": hashes.get(source), "repeated": bool(images and ordinal >= len(images)),
                "rect_bottom_left": {"x": x, "y": y, "width": width, "height": height},
                "rect_top_left": {"x": x, "y": size - y - height, "width": width, "height": height},
                "uv_rect": [x / size, y / size, width / size, height / size],
                "content_rect_in_slot_top_left": list(content), "image_rotation_degrees": 0,
                "fit": group["fit"], "centering": group["centering"],
            })
    resolution = f"{size // 1024}k" if size % 1024 == 0 else f"{size}px"
    filename = f"{definition['name']}-{resolution}-{page + 1:03d}.png"
    atlas.save(stage / filename, optimize=True)
    atlas.close()
    return {"file": filename, "page": page + 1, "atlas_size": size,
            "gap_pixels": definition["gap"] * size // reference_size,
            "padding_pixels": padding, "slots": slots}


def build(root: Path, output: Path, config: Path | None = None) -> dict:
    root, output = root.resolve(), output.resolve()
    layout = load_layout(config or root / "atlas-layout.json")
    folders = [g["folder"] for a in layout["atlases"] for g in a["groups"]]
    if output == root or root.is_relative_to(output):
        raise ValueError("Output must not contain the repository")
    protected = [root / name for name in folders] + [root / "scripts", root / ".git", root / ".github"]
    if any(output == p or output.is_relative_to(p) or p.is_relative_to(output) for p in protected):
        raise ValueError("Output overlaps source files or repository infrastructure")
    if output.exists():
        marker = output / MARKER
        if not marker.is_file() or marker.read_text(encoding="utf-8") != MARKER_CONTENT:
            raise ValueError(f"Refusing to replace unowned output directory: {output}")
    groups = discover(root, folders)
    hashes = {p.relative_to(root).as_posix(): hashlib.sha256(p.read_bytes()).hexdigest()
              for files in groups.values() for p in files}
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".atlas-stage-", dir=output.parent))
    backup = None
    try:
        pages = []
        for atlas in layout["atlases"]:
            count = max(math.ceil(len(groups[g["folder"]]) / len(g["islands"]))
                        for g in atlas["groups"])
            for size in layout["output_sizes"]:
                pages.extend(render_page(root, stage, atlas, i, size, groups, layout, hashes)
                             for i in range(count))
        included = {s["source"] for page in pages for s in page["slots"] if s["source"]}
        if included != set(hashes):
            raise RuntimeError("Coverage check failed: not every input was included")
        manifest = {"schema_version": 3, "layout_reference_size": layout["size"],
                    "output_sizes": layout["output_sizes"],
                    "background": layout["background"], "image_orientation": "upright (EXIF applied)",
                    "layout": layout, "input_counts": {k: len(v) for k, v in groups.items()},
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
    parser.add_argument("--config", type=Path, help="Layout JSON (default: ROOT/atlas-layout.json)")
    args = parser.parse_args()
    try:
        manifest = build(args.root, args.output or args.root / "generated", args.config)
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
