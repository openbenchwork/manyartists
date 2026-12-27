# manyartists — pre-registered gate criteria (v0.1.0)

Derived from the `manyartists` proposal in
`proposals/batch-05-claude.md` §4 ("Success" and "Kill"), with all external
adoption/user/maintainer clauses removed for the gate. Criteria are locally
decidable from checked-in artifacts and real tool execution. Nothing here
depends on maintainers, upstream PRs, stars, downloads, or third-party
adoption. Distribution and upstream contributions are **post-release**
activities only and are not part of the gate.

Gate check command (after the experiment has produced `reports/`):

```bash
python3 experiments/check_gate.py                  # rewrites reports/gate.json
python3 experiments/check_gate.py --verify-fresh   # offline freshness check (used in CI)
```

Full reproduction (needs Python 3.12+, uv; `scripts/setup-runtime.sh` fetches
pinned static/apt-extracted tools into ignored `.runtime/`):

```bash
bash scripts/setup-runtime.sh
uv sync
uv run python experiments/run_matrix.py
uv run python experiments/check_gate.py
```

## Success criteria

| ID | Criterion (pre-registered) | Threshold (measured from evidence) | Evidence |
|---|---|---|---|
| S1 | Generates deterministic silent audio fixtures across MP3, MP4, FLAC, Opus, APE with multi-value artist/album-artist/genre tags | >= 40 writer/format combinations (distinct writer-profile × container pairs); all 5 containers present; every fixture generated from generated silence (no external/copyrighted audio); regenerating fixtures byte-identical | `reports/fixtures.json`, `reports/matrix.json`, `fixtures/` digests |
| S2 | Runs >= 3 real writer/tagger tools and >= 3 real reader tools (e.g., mutagen, TagLib, FFmpeg, exiftool, lofty) pinned; records read-back values per cell | >= 3 distinct real writer/tagger tools and >= 3 distinct real reader tools, each with pinned version recorded; every (writer-profile × format) fixture read by every reader for artist, album-artist and genre; raw read-back values recorded per cell | `reports/tool-versions.json`, `reports/matrix.json` |
| S3 | Finds >= 8 lossy writer→reader cells spanning >= 2 formats and >= 2 reader tools; each disagreement has a clean-checkout repro command and repeats 2/2 | >= 8 distinct lossy cells `(writer-profile, format, field, reader)`; >= 2 formats; >= 2 distinct reader tools; every lossy cell listed with a standalone repro command that was executed twice from clean fixture bytes and reproduced the disagreement 2/2 | `reports/matrix.json`, `reports/lossy.json`, `reports/repros.json`, `experiments/repro.py` |
| S4 | `manyartists check` CLI classifies >= 1 known lossy pipeline and >= 1 compatible pipeline; checked-in matrix/report + tests | CLI classifies at least one pipeline as lossy (e.g. mutagen-written multi-value MP3 read by a tool that keeps only the first/joined value) and at least one pipeline as compatible, with exit codes and tested against recorded matrix evidence; matrix/report checked in; test suite covers CLI, matrix logic, and live tool reads | `reports/cli-checks.json`, `reports/matrix.csv`, `reports/findings.md`, `tests/` |

## Kill criteria

| ID | Kill condition (pre-registered) | Locally detected trigger | Evidence |
|---|---|---|---|
| K1 | >= 90% of cells agree and/or < 8 lossy cells found | `agree_fraction >= 0.90` over all recorded cells, OR total lossy cells < 8 | `reports/matrix.json` |
| K2 | Fewer than 2 formats have runnable real readers/writers | fewer than 2 of the 5 containers (MP3, MP4, FLAC, Opus, APE) have both a real writer and a real reader that executed successfully | `reports/tool-versions.json`, `reports/matrix.json` |

## Fixed measurement definitions (before the run)

A **fixture** is a silent audio file in one container (`.mp3`, `.m4a`, `.flac`,
`.opus`, `.ape`) written by one writer profile with three multi-value fields:

- `artist` = `["Alpha Artist", "Beta Artist"]`
- `album_artist` = `["Alpha Album", "Beta Album"]`
- `genre` = `["Rock", "Jazz"]`

These purely synthetic ASCII values are chosen so that any disagreement is
unambiguously about multi-value encoding, not Unicode or separator characters.

**Writer/format combination**: a distinct `(writer_profile, container)` pair
that produced a fixture and whose three fields were verified to have been
written by that real tool. Profiles are distinct tool configurations (e.g.
mutagen with ID3v2.4 vs ID3v2.3, exiftool default vs `-sep`, etc.).

**Cell**: one `(writer_profile, container, field, reader_tool)` observation.
The reader result is normalized to an ordered list of strings by the reader
adapter (raw tool output is also stored). A cell **agrees** iff the read-back
list is exactly equal to the expected two-value list for that field. A cell is
**lossy** otherwise (modes recorded: first-only, joined, split-into-more,
empty, other). Agreement fraction for K1 is `agreed_cells / total_cells` over
all cells in the checked-in matrix; no cells may be dropped after seeing
results.

**Reproducibility**: a clean-checkout repro command is a single self-contained
command documented per lossy cell (`experiments/repro.py ...`) that rebuilds
the fixture from generated silence in `.runtime/`, writes tags with the pinned
tool, and reads back with the named reader; it must show the same disagreement
on two fresh executions (2/2), which the runtime records in
`reports/repros.json`.

**Pinned tools**: versions of every writer and reader are recorded in
`reports/tool-versions.json`. Tools are installed into ignored `.runtime/`
from pinned releases/apt versions by `scripts/setup-runtime.sh`; no paid or
networked service is used at check time.
