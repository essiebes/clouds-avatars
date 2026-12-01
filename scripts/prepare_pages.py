#!/usr/bin/env python3
"""Prepare a Pages site with stable atlas URLs."""
import argparse
import json
from pathlib import Path
import re
import shutil
import sys
import tempfile

from PIL import Image

MARKER = ".poster-pages-output"
MARKER_CONTENT = "poster-pages-generator-v1\n"


def prepare(generated: Path, output: Path, revision: str) -> dict:
    if not re.fullmatch(r"[0-9a-f]{40}", revision):
        raise ValueError("Revision must be a full, lowercase 40-character Git commit SHA")
    generated, output = generated.resolve(), output.resolve()
    if generated == output or generated.is_relative_to(output) or output.is_relative_to(generated):
        raise ValueError("Pages output and generated inputs must not overlap")
    if output.exists():
        marker = output / MARKER
        if not marker.is_file() or marker.read_text(encoding="utf-8") != MARKER_CONTENT:
            raise ValueError(f"Refusing to replace unowned Pages output: {output}")
    manifest = json.loads((generated / "manifest.json").read_text(encoding="utf-8"))
    files = []
    for page in manifest["pages"]:
        name = page["file"]
        match = re.fullmatch(r"posters-(small|large)-(2k|4k)-[0-9]{3,}\.png", name)
        if not match:
            raise ValueError(f"Unexpected atlas filename: {name!r}")
        path = generated / name
        if not path.is_file() or path.is_symlink():
            raise ValueError(f"Missing or linked atlas: {path}")
        expected = 2048 if match[2] == "2k" else 4096
        with Image.open(path) as image:
            if image.size != (expected, expected) or page["atlas_size"] != expected:
                raise ValueError(f"Atlas dimensions do not match filename/manifest: {name}")
            image.verify()
        files.append(path)
    manifest["build_revision"] = revision
    manifest["image_path_base"] = "relative to manifest.json URL"
    output.parent.mkdir(parents=True, exist_ok=True)
    stage = Path(tempfile.mkdtemp(prefix=".pages-stage-", dir=output.parent))
    backup = None
    try:
        for path in files:
            shutil.copyfile(path, stage / path.name)
        (stage / "manifest.json").write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
        (stage / ".nojekyll").touch()
        (stage / MARKER).write_text(MARKER_CONTENT, encoding="utf-8")
        (stage / "robots.txt").write_text("User-agent: *\nDisallow: /\n", encoding="utf-8")
        (stage / "index.html").write_text(
            '<!doctype html>\n<html lang="en"><head><meta charset="utf-8">'
            '<meta name="viewport" content="width=device-width, initial-scale=1">'
            '<meta name="robots" content="noindex, nofollow, noarchive, noimageindex">'
            '<title>Poster Asset Hosting</title></head>'
            '<body><p>This site serves application assets. There is no public gallery.</p>'
            '</body></html>\n', encoding="utf-8")
        if output.exists():
            backup = Path(tempfile.mkdtemp(prefix=".pages-backup-", dir=output.parent))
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
    root = Path(__file__).resolve().parents[1]
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--generated", type=Path, default=root / "generated")
    parser.add_argument("--output", type=Path, default=root / "pages-site")
    parser.add_argument("--revision", required=True)
    args = parser.parse_args()
    try:
        manifest = prepare(args.generated, args.output, args.revision)
    except Exception as exc:
        print(f"Pages preparation failed: {exc}", file=sys.stderr)
        return 1
    print(f"Prepared Pages site with {len(manifest['pages'])} atlas page(s) at stable paths.")
    return 0


if __name__ == "__main__":
    sys.exit(main())
