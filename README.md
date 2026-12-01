# Poster assets

Push to `main` to build and deploy atlases to GitHub Pages.
Enable **Settings → Pages → Source: GitHub Actions** first.

| Folder | Slots per atlas | Region |
| --- | --- | --- |
| Small Posters | 2 squares | 1212 × 1212 |
| Medium Posters | 4 portraits, sharing the small atlas | 1430 × 2040 |
| Large Posters | 2 landscapes, separate atlas | 4088 × 2040 |

Atlases are 4096 × 4096 with fixed UV regions. Small/medium islands have 4px
between them; large islands retain their existing 8px gap. Edges are padded.

`atlas-layout.json` defines atlas size, padding and islands as `[x, y, width,
height]` in bottom-left pixels. Each group sets `fit`:

- `cover`: fill the island with an aspect-preserving crop (default).
- `fit`: show the whole image with background padding.

`centering: [0.5, 0.5]` centers the crop/padding; `[0, 0]` aligns top-left and
`[1, 1]` bottom-right. Neither mode stretches or tiles images. Layout changes
must match the Unity UVs; changing fitting alone needs no mesh update.
Invalid layouts, overlapping islands and insufficient gaps fail the build.

PNG, JPEG, WebP, BMP and single-frame TIFF are supported, including subfolders.
Files are sorted by path. Images stay upright. Supply sRGB artwork.

Overflow creates more pages so every image appears at least once. Shorter
categories repeat to fill slots; empty categories remain white.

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

`generated/` and `pages-site/` are ignored. Builds replace their previous output;
do not store other files there. `--output` selects an alternate output directory.

## Hosting

Atlas URLs stay fixed across deployments:

```text
https://<owner>.github.io/<repository>/posters-small-001.png
https://<owner>.github.io/<repository>/posters-small-002.png
https://<owner>.github.io/<repository>/posters-large-001.png
https://<owner>.github.io/<repository>/posters-large-002.png
```

UdonSharp can use preconfigured URLs without reading a manifest. Page numbering
starts at 001; extra pages depend on input counts. Pages no longer needed are
removed on deployment. Keep enough input images for the URLs configured in Unity.
Updates replace images at the same URLs; caches may delay new artwork appearing.

`manifest.json` is optional metadata with source hashes and pixel/UV rectangles.

The landing page uses `noindex`; `robots.txt` requests no crawling. For project
sites, robots rules must also be set at the domain root to take effect. This
is not access control, and indexing of public PNG/JSON files cannot be guaranteed.

Pexels demo photos and license: [credits](DEMO-CREDITS.md).
