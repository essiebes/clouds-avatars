# Hosted assets

Push to `main` to build and deploy poster atlases and `avatars.csv` to GitHub Pages.
Enable **Settings → Pages → Source: GitHub Actions** first.

| Folder | Slots per atlas | Region |
| --- | --- | --- |
| Small Posters | 2 squares | 1212 × 1212 |
| Medium Posters | 4 portraits, sharing the small atlas | 1430 × 2040 |
| Large Posters | 2 landscapes, separate atlas | 4088 × 2040 |

Atlases render directly at 2K and 4K. `output_sizes: [2048, 4096]` selects the
resolutions; use `[2048]` for 2K only. Both preserve the same normalized UVs.
Small/medium gaps are 2px at 2K and 4px at 4K; large gaps are 4px/8px. Edges are
padded at each resolution. VRChat's downloader requires the 2K URLs.

`atlas-layout.json` defines reference size, padding and islands as `[x, y, width,
height]` in bottom-left pixels. These scale to each output size. Each group sets `fit`:

- `cover`: fill the island with an aspect-preserving crop (default).
- `fit`: show the whole image with background padding.

`centering: [0.5, 0.5]` centers the crop/padding; `[0, 0]` aligns top-left and
`[1, 1]` bottom-right. Neither mode stretches or tiles images. Layout changes
must match the Unity UVs; changing fitting alone needs no mesh update.
Invalid layouts, overlapping islands and insufficient gaps fail the build.

PNG, JPEG, WebP, BMP and single-frame TIFF are supported, including subfolders.
Files are sorted by path. Images stay upright. Supply sRGB artwork.

Overflow creates more pages so every image appears at least once. Shorter
categories repeat to fill slots; empty categories use the configured background.
The `background` setting is `#262626` (dark grey) and also fills unused atlas space,
letterboxing, and transparent image backgrounds. Edge padding copies poster edge
pixels to prevent seams.

## Avatar pedestals

Edit the root `avatars.csv` to change the displayed avatars. Each row is
`name,avtr_UUID`, using a real VRChat avatar ID. The name is just a readable label;
rows fill the Unity Inspector pedestal list in order, left to right and then
top to bottom. Names do not need to match GameObjects and may repeat.

- Save as UTF-8 with a comma delimiter. The optional `name,id` header comes
  first. Header and `#` comments do not consume pedestal slots.
- Blank rows, `,` rows, empty IDs and malformed rows occupy their position and
  use the shared **Fallback Avatar ID** with selection disabled. They do not
  shift later rows. Missing rows also use the fallback; extra rows are ignored.
- Valid IDs enable selection. An empty/header-only CSV puts all pedestals into
  fallback mode. Download failure leaves scene IDs/settings untouched; after a
  previous successful load, failure retains that last state.
- Use `avtr_` plus a UUID in `8-4-4-4-12` hex format. Avoid multiline cells or
  embedded commas.
- Keep the CSV within 65,536 UTF-16 characters and 512 lines, including comments,
  blank lines and a trailing newline. LF, CRLF and CR endings are accepted.

Pages preparation checks only UTF-8 encoding and whole-document size/line limits,
then copies the original CSV bytes unchanged to the site root next to the atlases.
Bad or duplicate rows do not block deployment; the Unity loader handles them per
pedestal. A missing CSV, invalid UTF-8, or exceeded document limit fails preparation
without replacing the previous local Pages output. The same `main` push workflow
hosts CSV edits; no separate deployment step is needed. The Unity loader is
separate from this repository.

## Local use

Python 3.11+:

```bash
python3 -m venv .venv
source .venv/bin/activate
python -m pip install -r requirements.txt
bash build-atlases.sh
python -I scripts/test_build_atlases.py
python -I scripts/test_prepare_pages.py
```

On Windows, create the environment with `py -3.11 -m venv .venv` and run
`.venv/Scripts/python.exe -I scripts/build_atlases.py` directly.
To prepare the local site after building, run
`python -I scripts/prepare_pages.py --revision <full-lowercase-commit-SHA>`.
It reads the root `avatars.csv` by default; `--avatars <path>` selects another CSV.

`generated/` and `pages-site/` are ignored. Builds replace their previous output;
do not store other files there. `--output` selects an alternate output directory.

## Hosting

Atlas and avatar CSV URLs stay fixed across deployments:

```text
https://<owner>.github.io/<repository>/posters-small-2k-001.png
https://<owner>.github.io/<repository>/posters-small-4k-001.png
https://<owner>.github.io/<repository>/posters-large-2k-001.png
https://<owner>.github.io/<repository>/posters-large-4k-001.png
https://<owner>.github.io/<repository>/avatars.csv
```

UdonSharp can use preconfigured URLs without reading a manifest. Page numbering
starts at 001; extra pages depend on input counts. Pages no longer needed are
removed on deployment. Keep enough input images for the URLs configured in Unity.
Updates replace images at the same URLs; caches may delay new artwork appearing.

`manifest.json` is optional metadata with source hashes and pixel/UV rectangles.

The landing page uses `noindex`; `robots.txt` requests no crawling. For project
sites, robots rules must also be set at the domain root to take effect. This
is not access control, and indexing of public PNG/JSON/CSV files cannot be guaranteed.

Pexels demo photos and license: [credits](DEMO-CREDITS.md).
