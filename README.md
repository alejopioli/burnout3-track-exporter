# Burnout 3 (PS2) track geometry extractor

Standalone Python tools that parse a ripped Burnout 3 track folder
(`STATIC.DAT` + `STREAMED.DAT`) and export the environment as textured
**OBJ + MTL + PNG** and/or a single **GLB**.

Ripped tracks are expected under `TRACKS/<REGION>/<TRACK>/`, where the region
is `US`, `EU` or `AS` (for example `TRACKS/US/M1_V2/`). You always name the
track you want on the command line, either as `REGION/TRACK` or as a bare
track name when only one region has it. The same track name exists in several
regions, so `REGION/TRACK` is the unambiguous form. No Noesis plugin, emulator
or game executable is used at runtime — the parsers below are a standalone
Python reimplementation of the documented PS2 layout.

> Use this only with game data you legally own. Do not redistribute the
> extracted assets.

## Requirements

- Python 3.9+
- `Pillow` (PNG writing)
- `numpy` (GLB building, preview renderer)

```powershell
python -m pip install -r requirements.txt
```

## Preparing the track data

This project does not extract disc images itself. Extract the contents of your
own legally owned *Burnout 3: Takedown* ISO with the ISO/archive tool you
normally use, then copy the track folders from the disc into
`TRACKS/<REGION>/<TRACK>/`. The region folders are `US`, `EU` and `AS`, and
each track folder should contain the disc's track files, for example:

```text
TRACKS/
  US/
    M1_V2/
      STATIC.DAT
      STREAMED.DAT
      ENVIRO.DAT      (optional, only probe3.py reads it)
      ...
  EU/
    C1_V1/
      STATIC.DAT
      STREAMED.DAT
      ...
  AS/
    ...
```

The exporter only needs `STATIC.DAT` (textures, materials, static groups,
unit table, prop/instance definitions) and `STREAMED.DAT` (streamed units and
instance placements). The other files next to them (`ENVIRO.DAT`,
`GAMEDATA.BGD`, `MUSIC.RWS`, `CRASH*.RWS`, `SOUND.AWD`) are not used by the
exporter and can be left out.

## Usage

```powershell
# Everything: OBJ + MTL + PNGs + GLB (default output: out/US_M1_V2)
python tools/export_track.py US/M1_V2

# OBJ/MTL only, skip backdrop/chevron/water static groups
python tools/export_track.py US/M1_V2 --no-static

# GLB only, with baked PS2 vertex colours
python tools/export_track.py US/M1_V2 --glb --obj-only --vcol

# Single-file viewer you can double-click
python tools/export_track.py US/M1_V2 --glb --obj-only --standalone

# Just a slice of the track
python tools/export_track.py US/M1_V2 --units 0-19

# Road/terrain only, without trees, lamps and parked cars
python tools/export_track.py US/M1_V2 --no-instances

# Another region, custom output folder
python tools/export_track.py EU/C1_V1 --out out/chicago

# Add the distant backdrop scenery (mountains, skyline, far bridges).
# Disclaimer: backdrop mode is coarse and may include geometry that clips
# through the track — not recommended if you just want to see the track.
python tools/export_track.py US/M1_V2 --glb --backdrop
```

`REGION/TRACK` is matched case-insensitively. A bare `M1_V2` is accepted only
when exactly one region contains it; otherwise the error lists every match.
You can also pass the folder itself (`TRACKS\US\M1_V2`). `--help` prints all
tracks found under `TRACKS/`.

## Viewing the result

**Don't open `out/preview_*.html` by double-clicking it.** A page opened as
`file://` is not allowed to read the `.obj` / `.mtl` / `.glb` next to it, so
the browser reports:

```
MTL ERROR TypeError: NetworkError when attempting to fetch resource.
```

Two ways around that:

1. **Serve the folder over HTTP** (recommended; keeps the small loader pages):
   ```powershell
   python tools/serve_preview.py
   ```
   It prints `http://127.0.0.1:8137/out/preview_glb.html` and opens it. Use
   `--page out/preview_obj.html` for the OBJ version, `--port N` to change the
   port, `--no-browser` to only print the URL.
   With no `?track=` the page asks the server which folders in `out/` contain
   an export and shows a picker grouped by region (`US`, `EU`, `AS`), listing
   only tracks that have the matching format on disk. Pick one directly with
   `?track=REGION/TRACK`, e.g.
   `http://127.0.0.1:8137/out/preview_glb.html?track=EU/C1_V1`
   (or `?glb=` with an explicit path relative to `out/`). The **Tracks** link
   in the top-left corner of a loaded track returns to the picker.

2. **Export a self-contained viewer** and double-click that instead:
   ```powershell
   python tools/export_track.py US/M1_V2 --glb --obj-only --standalone
   ```
   This writes `out/US_M1_V2/US_M1_V2_preview.html` (~67 MB) with the GLB
   embedded as base64, so it needs no server. It still pulls `three.js` from
   unpkg, so the first open needs internet.

Both preview pages are first-person: **click** the canvas to capture the
mouse, then look around by moving it (the camera turns in place instead of
orbiting a pivot). **Esc** releases the pointer; if pointer lock is blocked,
hold the left mouse button and drag instead. **WASD** moves, **Space/C**
(or Q/E) raises and lowers, **Shift** sprints. The **Speed** slider at the
bottom left sets the base fly speed from 25 to 500 units/s (Shift still
multiplies it by 3.6); it starts at 100. The pages render with a logarithmic
depth buffer and 16× anisotropic filtering, so overlapping road layers do not
z-fight at distance and lane markings stay sharp at grazing angles.

Output for `US/M1_V2`:

```
out/US_M1_V2/
  US_M1_V2.obj           89.6 MB, 1,164,570 verts / 740,301 triangles
  US_M1_V2.mtl           52 KB, 320 materials
  US_M1_V2.glb           50 MB, 320 primitives, 288 embedded textures
  US_M1_V2_preview.html  67 MB, same model embedded for double-click viewing
  textures/              334 colour PNGs + 106 cut-out/blend alpha maps
```

The output folder and file names are region-qualified (`US_M1_V2`, `EU_C1_V1`,
…) so exports of same-named tracks from different regions never collide. Pass
`--out DIR` to override the folder.

`out/preview_glb.html` and `out/preview_obj.html` load the result in the
in-app browser (three.js). See [Viewing the result](#viewing-the-result) —
they must be served over HTTP, not opened from the filesystem.

### Flags

| Flag | Meaning |
| --- | --- |
| `track` (positional) | `REGION/TRACK` (e.g. `US/M1_V2`), a unique bare name, or a track folder |
| `--out DIR` | output directory (default: `out/<REGION>_<TRACK>`) |
| `--units all\|0-19\|3,7,9` | restrict streamed units |
| `--no-static` | skip backdrop/chevron/water static groups |
| `--no-instances` | skip prop/instance models (trees, palms, lamps, cars, benches, roadworks) |
| `--backdrop` | include the near backdrop chunks (distant city blocks, far river bank, background bridges); off by default. **May include geometry that clips through the track — not recommended if you just want to see the track** |
| `--all-backdrop` | include **every** backdrop chunk, even the far horizon panorama shells (hollow rings 17–23 km across that cut through nearby terrain); implies `--backdrop`. **Same clipping disclaimer as `--backdrop`** |
| `--reflection` | include the water-reflection static group (low-detail duplicates of the backdrop/buildings, only meant to be seen mirrored in water) |
| `--no-alpha` | force every material opaque (disables cut-outs and shadows) |
| `--no-textures` | skip PNG export (materials still reference them) |
| `--glb` | also write a `.glb` |
| `--obj-only` | write only the GLB |
| `--standalone` | write `<track>_preview.html` with the GLB embedded (implies `--glb`) |
| `--vcol` | write PS2 vertex colours (`v x y z r g b` / `COLOR_0`; doubled from the PS2 half-range and converted sRGB→linear) |
| `--min-triangles N` | drop mesh blocks below N triangles |

## What gets exported

- **Streamed units** (124 for US/M1_V2): the track surface, barriers, buildings,
  scenery and terrain surrounding the road. Every unit's model contains
  submeshes with VIF packets for positions, UVs, vertex colours and strip
  indices.
- **Static groups**: `backdrop` (distant scenery: city blocks, the far river
  bank, background bridges, mountains), `chevron` (arrow boards), `water`
  (water patches). These live in `STATIC.DAT`. `chevron` and `water` are always
  included. Backdrop chunks are **opt-in** (`--backdrop`) because the coarse
  low-detail scenery duplicates and covers the real track when you fly around
  in a plain glTF viewer. When enabled, two kinds of interfering geometry are
  removed first:

  - the far horizon **panorama shells** (`GL_BD9_panb` and friends), hollow
    rings 17–23 km across that slice through nearby terrain when flown through;
  - backdrop faces that **duplicate the playable ground** — coarse ground
    planes that the game hides behind the real road, but which otherwise show
    as stretched grey/brown sheets lying on top of the HQ road textures. Two
    cases are dropped: any face that is horizontal and sits within a few units
    of a real horizontal track surface at the same spot, and any wide flat
    face (over ~500 units²) whose centre lies over the playable footprint
    (some city terrain plates hover 10–20 units above the real ground). Narrow
    structures such as the AS skytrain deck are kept. Distant scenery never
    overlaps the track footprint, so mountains, the river bank, the city
    skyline and background bridges are kept.

  Backdrop geometry is exported single-sided (the game only ever sees it from
  the road); world geometry stays two-sided. `--all-backdrop` keeps the
  panorama shells too (not recommended). The `reflection` group is low-detail
  duplicates of the backdrop/buildings that the game only draws mirrored in
  water, so it is skipped by default (`--reflection` to include it, which
  overlays duplicate geometry on the world).

  > **Backdrop disclaimer:** backdrop mode (`--backdrop` / `--all-backdrop`)
  > may still include geometry that clips through or overlaps the track. The
  > chunks are coarse, low-detail scenery that the game only shows at a
  > distance, so the cleanup above cannot catch every intersection. It is not
  > recommended if you just want a clean view of the track — leave it off
  > (the default) for that.
- **Line geometry**: some tracks model bridge suspension cables, towers and
  railings as PS2 line primitives rather than triangles. These are exported as
  GLB `LINES` and OBJ `l` segments instead of being dropped. In the GLB, line
  primitives always carry their vertex colours (independent of `--vcol`), so
  cables render in their original dark steel colour instead of white.
- **Props/instances**: palm trees, conifers, bushes, street lamps, traffic
  lights, parked cars, trams, boats, benches, bins, signs and roadworks. Their
  models live in `STATIC.DAT` and each unit places them with a 4×4 world
  matrix; both tables are parsed so the scene is populated. 2,900 instance
  placements plus 418 prop placements for US/M1_V2. A handful of tracks carry
  stray placements far outside the modelled world (two cardboxes about 700
  units above AS/C1_V1's skyline); placements more than 50 units above or below
  the parsed world's vertical extent are dropped and the count is printed.
- **Materials**: `STATIC.DAT` material array; each material's texture pointer
  is resolved to a decoded PS2 texture. Alpha flags are preserved where the
  target format supports them. World geometry is exported **two-sided** (and
  the OBJ viewer forces two-sided): the game culls by back-face winding, and
  the tunnel linings, cliffs and hillsides are open single-sided shells, so a
  strict front-face renderer lets you see straight through tunnel walls from
  inside. Backdrop materials stay single-sided so their back faces do not
  appear as giant silhouettes cutting across the sky.

## Format notes

### PS2 VIF

VIF code words are `u16 imm, u8 num, u8 cmd`:

| Code | Meaning |
| --- | --- |
| `0x6C` | UNPACK V4-32 — positions (`x, y, z, w`) |
| `0x65` | UNPACK V2-16 — track UVs, signed 12-bit fixed point (`/4096`) |
| `0x64` | UNPACK V2-32 — prop/instance UVs, full floats |
| `0x6E` / `0x6A` | UNPACK V4-8 / V3-8 — vertex colours |

`w` is `0x00000000` for normal vertices and `0x00008000` on restart vertices.
A triangle is emitted for vertex *i* when the third vertex's `w` is zero,
alternating winding with `i & 1`. Both `vifStart` and `vifFull` packets of a
submesh are real geometry (different chunks), so both are read.

### Props and instances

A prop/instance model block is `0x50` bytes:

| Offset | Meaning |
| --- | --- |
| `+0x00` / `+0x10` | bounding-box max / min |
| `+0x20` / `+0x24` | VIF start / full pointers (LOD 0), followed by two more LOD pairs |
| `+0x38` | three `u16` material indices, one per LOD |

Pointers are relative to the slot's own address. Each placed copy stores a
row-major 4×4 matrix in `STREAMED.DAT` (`lodOffset + 0x98`, one run of
`0x40`-byte matrices per model index); vertices are transformed with
`p' = p · R + T` where `R` is the top-left 3×3 and `T` the first three values
of the last row. Old-style props (`--version < 0x30`) are read from the
per-unit count tables at `STATIC.DAT +0x4C`.

### Textures

PS2 paletted textures (almost all 4 bpp, some 8 bpp) are de-swizzled with the
GS block/column layout, palettes are read as RGBA with the PS2 alpha rule
(`a * 2`, saturating at 255), 8 bpp uses the CSM1 CLUT order. Width/height are
padded to GS block sizes before decoding and cropped afterwards. This yields
the textures seen in-game (road markings, shop fronts, signs, foliage).

### Geometry orientation

Positions are already world space, Y up, and roughly in metres. OBJ UVs are
written as `v -> 1 - v` (OBJ uses a bottom-left UV origin); glTF UVs are
written unchanged.

## Tool layout

| File | Purpose |
| --- | --- |
| `tools/b3util.py` | binary read helpers |
| `tools/b3vif.py` | VIF packet parser / unpack decoders |
| `tools/b3tex.py` | PS2 GS texture + palette decoder |
| `tools/b3track.py` | track model: textures, materials, units, static groups |
| `tools/b3glb.py` | minimal GLB writer (no external glTF library) |
| `tools/export_track.py` | CLI exporter |
| `tools/serve_preview.py` | local HTTP server for the preview pages |
| `tools/preview_template.html` | standalone viewer template (GLB embedded) |
| `tools/render_preview.py` | software rasterizer used to validate output |
| `tools/check_glb.py` | structural GLB validator |
| `tools/probe*.py` | exploratory probes kept for reference (`probe_vif`, `probe_inst`, `probe_props`, …) |
| `tools/reference/README.md` | link and credit for EdnessP's Noesis plugin (upstream reference, not redistributed here) |

## Known limitations

- **LOD levels** beyond the first are not emitted: each prop/instance model
  contributes its first LOD pair, and each unit contributes its first streamed
  model.
- **Animations** are static: scrolling water/UV animations, material texture
  cycling, swaying trees and dynamic reflections are not reproduced.
- **Shadows** are flat alpha-masked planes. Their stored RGB is sometimes
  white (`WF_Palm_shadow`) rather than black; shadow materials are forced to a
  black base colour so they darken the ground instead of painting bright
  silhouettes.
- **OBJ alpha** is approximated with separate grayscale `map_d` files, written
  only for materials that really are cut-outs (foliage, fences) or soft
  shadows. Many importers render `map_d` as blended, so those surfaces can
  show sorting artefacts; the GLB uses `MASK` (cut-out) or `BLEND` per
  material and is the better format for transparency.
- **Alpha is driven by material flags, not texture statistics.** Each PS2
  material carries an alpha flag; only materials whose flag is `0x0D` honour a
  texture's alpha channel at all. Every other material is exported opaque even
  if its texture is full of transparent pixels — treating "not 255" as
  transparency is what makes EU building walls, roads and pavements dissolve
  and lets the sky show through (buildings with `alpha_flag 0x03` were the
  worst offenders). Among the materials that *do* use alpha, a texture that is
  mostly binary (fences, foliage, signs, decals) becomes a hard `MASK` cut-out,
  while one with a large share (≥10%) of mid-range alpha (glass, soft shadows,
  light glows) is `BLEND`'d. Water and line geometry are always opaque.
- **Two-sided surfaces.** The source meshes have inconsistent triangle winding
  (tunnel walls and terrain skirts often face away from the road), which the
  game hides with back-face culling. Because the geometry is modelled as open
  shells rather than closed volumes, world materials are rendered two-sided in
  the GLB and OBJ previews; otherwise cliffs and roadside cut-outs show the
  sky through their walls. Backdrop materials deliberately stay single-sided
  (the game only views them from the road, and their back faces would
  otherwise appear as huge sheets across the sky). Middleware that supports the
  glTF `doubleSided` flag will match this automatically.
- **Vertex colours** are per-vertex PS2 lighting. They are optional (`--vcol`)
  for world geometry and always written for line primitives and untextured
  materials. PS2 colours are stored half-range, so they are doubled and then
  converted from sRGB to linear before being written as glTF `COLOR_0`; skip
  that step and cables/plates come out washed-out near white.
- Textures are exactly as stored (no mipmaps, no mip-level filtering). Some
  material effects (specular maps, env maps, reflections) are not applied.

## Credits

- **EdnessP** — author of the
  [`fmt_Burnout3LRD.py`](https://github.com/EdnessP/scripts/blob/main/burnout/fmt_Burnout3LRD.py)
  Noesis plugin, used as the reference for the PS2 container, material and
  static-group layout.
- Burnout 3 and its assets are © Criterion Games / Electronic Arts. This
  project ships no game data.
