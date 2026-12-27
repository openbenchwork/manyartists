# AGENTS.md — manyartists

Project instructions for agents working in this repository. Read the workspace
charter (`~/workspaces/AGENTS.md`) and host rules first.

## Purpose

`manyartists` is a deterministic, CPU-only benchmark of how real music tagging
tools write and read **multi-value** `artist`, `album_artist` and `genre` tags
across MP3, MP4/M4A, FLAC, Opus and APE. It is a public, generic metadata study:
no trading, no paid APIs, no copyrighted audio (all fixtures are generated
digital silence).

## Pre-registered gate (do not weaken)

`GATE.md` holds the pre-registered criteria S1–S4 and kill criteria K1–K2.
`experiments/check_gate.py` computes `reports/gate.json` from checked-in
evidence. Never hand-edit report numbers or gate.json; regenerate with:

```bash
bash scripts/setup-runtime.sh          # fetch/build pinned tools into ignored .runtime/
uv run python experiments/run_matrix.py --workers 8
uv run python experiments/check_gate.py
uv run python experiments/check_gate.py --verify-fresh
```

If you change any reader/writer adapter or report format, rerun the full matrix
and gate, then `uv run pytest` and `uv run ruff check .`. `pytest -m "not live"`
runs offline; `pytest -m live` executes real pinned tools from `.runtime/`.

## Layout and gotchas

- `src/manyartists/fixtures.py`: 40 writer profiles (`PROFILES`) across 13 real
  tools; `write_fixture` rebuilds its silent base from generated WAV each time.
  Some profiles are intentionally lossy at write time (real CLI limitations);
  count them as measured, don't "fix" writer behaviour.
- `src/manyartists/readers.py`: 8 reader adapters. Capability exclusions live in
  `constants.READER_CAPABILITIES` (tinyTag/tageditor have no APE). Adapter rules
  (ExifTool `Band`→album_artist, kid3 `|` split + MP3 APEv2 fallback, TinyTag
  `as_dict()`, MediaInfo fields) are documented in `docs/methodology.md`.
  Changing an adapter changes the matrix: rerun everything.
- `src/manyartists/oggfix.py` / `mp4fix.py`: deterministic container
  normalizations (fixed Ogg serial + CRC; zeroed MP4 mvhd/tkhd/mdhd times).
  Needed for byte-identical fixture regeneration; they never touch tags/audio.
- `src/manyartists/data/pipeline_matrix.json` is **generated** from
  `reports/matrix.json` by `run_matrix.py` and packaged for the `check` CLI.
- `reports/` is generated evidence (no timestamps, deterministic JSON/Markdown).
  `.runtime/` is ignored and restart-safe; never commit binaries or `.runtime/`.
- `tools/taglib_cli.cpp` is built by `scripts/setup-runtime.sh` against pinned
  TagLib 2.2.1 source (static `libtag.a` + `-lz`).
- `scripts/setup-runtime.sh` works without sudo by extracting apt debs into
  `.runtime/root/`, and uses `sudo apt-get` on CI runners. Pins are checked via
  SHA-256 for downloaded archives.

## Safety / boundaries

- CPU-only; no GPUs, paid services, model weights, live services, timers,
  ports or secrets. No automatic upstream issue/PR filing.
- No copyrighted audio: fixtures must stay generated silence.
- Confirm before destructive git/filesystem/system operations. Do not touch
  workspace-level files or sibling projects from this project.
