# manyartists

**Which music tools lose the second artist?** `manyartists` generates
deterministic silent audio fixtures with multi-value `artist`, `album_artist`
and `genre` tags across **MP3, MP4/M4A, FLAC, Opus and APE**, writes them with
real tag tools, reads them with real readers, and publishes a cell-by-cell
compatibility matrix plus a `check` CLI.

- License: Apache-2.0 (code), fixtures are generated silence (no copyrighted audio).
- Version: `v0.1.0`
- Corpus and matrix snapshot: **40 writer/format combinations**, **13 real
  writer tools**, **8 real reader tools**, **314 reads**, **942 cells**:
  **353 agree / 589 lossy (37.5% agreement)** across all 5 containers.
- Every one of the **589 lossy cells** was rebuilt from generated silence with
  its writer and re-read twice: **589/589 reproduced 2/2**.
- Pre-registered gate: **PASSED** (`reports/gate.json`):
  S1–S4 all `passed: true`; kill criteria K1 (>=90% agreement / <8 lossy) and
  K2 (<2 runnable formats) both `triggered: false`.

## What the snapshot says

| reader | cells | agree | lossy | agreement |
|---|---:|---:|---:|---:|
| mutagen 1.48.1 | 120 | 75 | 45 | 62.5% |
| taglib 2.2.1 | 120 | 72 | 48 | 60.0% |
| tageditor 3.9.12 | 111 | 58 | 53 | 52.3% |
| tinytag 2.3.4 | 111 | 58 | 53 | 52.3% |
| kid3-cli 3.9.7 | 120 | 48 | 72 | 40.0% |
| exiftool 13.71 | 120 | 42 | 78 | 35.0% |
| ffprobe 7.0.2 | 120 | 0 | 120 | 0.0% |
| mediainfo 26.01 | 120 | 0 | 120 | 0.0% |

| format | cells | agree | lossy | agreement |
|---|---:|---:|---:|---:|
| mp3 | 360 | 104 | 256 | 28.9% |
| mp4 | 192 | 66 | 126 | 34.4% |
| flac | 168 | 78 | 90 | 46.4% |
| opus | 168 | 78 | 90 | 46.4% |
| ape | 54 | 27 | 27 | 50.0% |

Selected concrete disagreements (full evidence in `reports/findings.md` and
`reports/matrix.csv`):

- `mutagen-mp3-v24` (ID3v2.4) → `ffprobe`: only first value (`Alpha Artist`);
  `mediainfo` also first-only; `exiftool` joins with `/`; `mutagen`, `taglib`,
  `kid3`, `tinytag`, `tageditor` read both.
- `mutagen-flac` (repeated Vorbis comments) → `ffprobe` joins with `;`;
  `mediainfo` joins with ` / `; `kid3` returns only the first value; `mutagen`,
  `taglib`, `exiftool`, `tinytag`, `tageditor` read both.
- MP4 layout matters: `mutagen`/`taglib`/`kid3` write one `©ART` atom with two
  `data` boxes (TagLib reads both); `tageditor` writes two repeated `©ART`
  atoms — TagLib/kid3 read only the first, ffprobe reads only the last
  (`Beta Artist`), while mutagen/exiftool/tinytag/tageditor read both.
- `kid3-flac`/`kid3-opus`: kid3's `"A|B"` write stores one literal pipe-joined
  Vorbis comment. Only kid3 re-splits its own output; every other reader sees
  one value.
- APEv2 on `.ape`/MP3: `taglib` reads NUL-separated items; `ffprobe` ignores
  APEv2 on MP3 and returns first-only on `.ape`; `exiftool` concatenates items
  without a separator; `tageditor`/`tinytag` do not read APE at all.
- Some tools already lose the second value when writing: FFmpeg repeated
  `-metadata` keeps the last value (7 profiles), as do eyeD3 (2), id3v2,
  AtomicParsley, and ExifTool `-sep` (joined string); mutagen saving ID3v2.3
  joins with `/`; TagLib ID3v2.3 writes NUL-separated values in a v2.3 frame.

## Prior art and honesty

Closest prior art from the proposal (all worked examples, no upstream issue/PR
was filed by this project):

- **Auxio #708** — MP4 multi-value atom layout disagreement. Our pinned tools
  show the same *class* of layout incompatibility, but mutagen 1.48.1 wrote one
  atom with two `data` boxes (not repeated atoms), and Mp3tag is not available
  on Linux. Same class, not a literal reproduction; **candidate, not
  maintainer-confirmed**.
- **Symfonium M4A thread** — TagLib ignoring repeated atoms vs FFmpeg reading
  them. TagLib 2.2.1 did keep only the first repeated atom written by tageditor;
  FFmpeg 7.0.2/ffprobe kept only the last atom rather than both. Partial
  reproduction; **candidate, not maintainer-confirmed**.
- **TagLibSharp2 #345** — ffprobe/ExifTool/MediaInfo collapsing ID3v2
  multi-values. With our standard TPE1/TPE2/TCON fields, ffprobe and MediaInfo
  return only the first value and ExifTool joins null-separated values with
  `/`. Same failure class on different frames/versions.
- **soul-audio-core PR #188** — prior internal 24-file generated corpus with
  single-value expectations; here 40 public writer/format combinations with
  multi-value fields, 5 containers, 942 cells.
- **PICARD-376** — prior single-incompatibility documentation; here a
  reproducible matrix and classification CLI.

Limitations (full list in `reports/findings.md` and `docs/methodology.md`):

- Synthetic 0.2 s digital silence with plain ASCII values; no Unicode or
  embedded separators, so real libraries can be worse.
- One pinned CPU-only environment. Ubuntu 26.04 apt tools (`kid3-cli 3.9.7`,
  `flac 1.5.0`, `opus-tools 0.2`, `id3v2 0.1.12`, `AtomicParsley 20240608`,
  `opustags 1.10.1`, `mediainfo 26.01`) plus pinned source/release tools
  (`mutagen 1.48.1`, `tinytag 2.3.4`, `eyeD3 0.9.11`, FFmpeg 7.0.2 static,
  ExifTool 13.71, Monkey's Audio 13.73, TagLib 2.2.1, tageditor 3.9.12).
- Reader adapters matter and are documented: ffprobe/MediaInfo only emit
  strings; TinyTag exposes lists through `as_dict()` (`.artist` is first-only);
  ExifTool exposes ID3 TPE2 as `Band`; kid3 CLI displays multi-values with `|`.
- **Not run in this bounded run:** Navidrome/Jellyfin read-only scans from the
  wider proposal MVP; lofty, Mp3tag, GUI taggers; Windows/macOS. FFmpeg has no
  APE muxer here; tinyTag/tageditor do not read APE; tageditor does not write
  APE.

## Pre-registered gate

Criteria were fixed in [`GATE.md`](GATE.md) before running the experiment;
`experiments/check_gate.py` computes them from checked-in evidence
(`reports/gate.json`):

| ID | Criterion | Observed | Result |
|---|---|---|---|
| S1 | Deterministic silent fixtures across MP3/MP4/FLAC/Opus/APE, >=40 writer/format combinations | 40 combos, 5/5 formats, both generation runs byte-identical, generated from silence | pass |
| S2 | >=3 real writer tools + >=3 real reader tools pinned; read-back per cell | 13 writer tools, 8 reader tools, all versions recorded, 314/314 expected reads, 942 cells | pass |
| S3 | >=8 lossy cells over >=2 formats/>=2 readers, each repro 2/2 | 589 lossy cells over 5 formats/8 readers; 589/589 repro 2/2 | pass |
| S4 | `manyartists check` classifies >=1 lossy and >=1 compatible pipeline; reports + tests | lossy `mutagen-mp3-v24/mp3 -> ffprobe` exit 2; compatible `mutagen-flac/flac -> mutagen` exit 0; 9/9 report files, 39 tests | pass |
| K1 | >=90% cells agree and/or <8 lossy cells | agreement 0.3747 (353/942); 589 lossy | not triggered |
| K2 | <2 formats with runnable real readers/writers | 5/5 formats runnable | not triggered |

Gate verdict: **`gate_passed: true`**.

## Quick start

Requirements: Python 3.11+ and [`uv`](https://docs.astral.sh/uv/); network once
for `setup-runtime.sh` (Linux x86-64; CPU-only). No sudo is required (non-root
setup extracts pinned debs under `.runtime/`).

```bash
bash scripts/setup-runtime.sh        # fetch/build pinned tools into ignored .runtime/
uv run pytest                        # 39 tests (offline unit + live real-tool tests)
uv run ruff check .                  # lint
uv run python experiments/check_gate.py --verify-fresh
```

Regenerate all checked-in evidence from scratch (~40 s, deterministic):

```bash
uv run python experiments/run_matrix.py --workers 8
uv run python experiments/check_gate.py
```

Reproduce any single lossy cell from a clean checkout (rebuilds silence ->
writer -> reader under `.runtime/`):

```bash
uv run python experiments/repro.py --cell-id mutagen-mp3-v24--mp3--artist--ffprobe
# exit 0 = disagreement reproduced (observed ['Alpha Artist'] vs expected two values)
```

Build/package:

```bash
uv build                             # sdist + wheel in dist/
```

## CLI

`manyartists check` looks up a recorded `(writer profile, container, reader)`
pipeline in the compatibility matrix and exits with:

- `0` — compatible (all three fields read back exactly)
- `2` — lossy (one or more fields differ; prints per-field observed/expected/mode)
- `1` — unknown pipeline / usage error

```bash
# known lossy: mutagen writes ID3v2.4 multi-values, ffprobe only returns first
uv run manyartists check --profile mutagen-mp3-v24 --format mp3 --reader ffprobe
# exit 2, verdict: lossy, lossy_fields: album_artist, artist, genre

# compatible: mutagen FLAC round-trip
uv run manyartists check --profile mutagen-flac --format flac --reader mutagen
# exit 0, verdict: compatible, lossy_fields: none

# machine-readable
uv run manyartists check --profile mutagen-mp3-v24 --format mp3 --reader ffprobe --json

# use a freshly generated report matrix instead of packaged data
uv run manyartists check --matrix reports/matrix.json --profile mutagen-mp4 --format mp4 --reader taglib
```

Writer profiles are listed in `src/manyartists/fixtures.py` (`PROFILES`), reader
ids are `mutagen`, `ffprobe`, `exiftool`, `taglib`, `kid3`, `tinytag`,
`mediainfo`, `tageditor`. The packaged matrix is generated from
`reports/matrix.json` into `src/manyartists/data/pipeline_matrix.json` by
`experiments/run_matrix.py`.

## Python API

```python
from manyartists.constants import EXPECTED
from manyartists.fixtures import build_fixture_from_silence
from manyartists.readers import run_reader
from manyartists.matrix import classify_loss_mode
from manyartists.check import load_pipeline_matrix, classify_pipeline

matrix = load_pipeline_matrix()  # packaged evidence
print(classify_pipeline(matrix, "mutagen-mp3-v24", "mp3", "ffprobe")["verdict"])  # lossy

out, info = build_fixture_from_silence("mutagen-mp3-v24", "work/fixture", "work/build")
res = run_reader("mutagen", out, "mp3")
assert res["values"] == EXPECTED
```

## Repository map

| Path | Role |
|---|---|
| `GATE.md` | pre-registered S1–S4 and K1–K2 criteria and measurement definitions |
| `src/manyartists/` | fixture writers, reader adapters, matrix, `check` CLI, Ogg/MP4 deterministic normalizers |
| `tools/taglib_cli.cpp` | small real TagLib 2.x writer/reader CLI compiled by setup |
| `experiments/run_matrix.py` | regenerate fixtures, matrix, repros, CLI checks and reports |
| `experiments/repro.py` | clean-checkout single-cell repro command |
| `experiments/check_gate.py` | automated gate evaluation and freshness check |
| `reports/` | checked-in evidence: `matrix.json`, `matrix.csv`, `lossy.json`, `repros.json`, `fixtures.json`, `tool-versions.json`, `cli-checks.json`, `summary.md`, `findings.md`, `gate.json` |
| `docs/methodology.md` | full method, adapter rules, prior art, limitations |
| `tests/` | offline unit/logic/gate tests + `@pytest.mark.live` real-tool tests |
| `scripts/setup-runtime.sh` | fetch pinned tools into ignored `.runtime/` |

## License

Apache-2.0. See [`LICENSE`](LICENSE). All audio fixtures are generated digital
silence written by code in this repository; no copyrighted audio is included or
downloaded.
