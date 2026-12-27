# Methodology

This document records how the `manyartists` corpus, matrix, repro checks and gate
were produced. The pre-registered criteria live in `GATE.md` and were written
before the experiment was run; nothing in the findings weakens them.

## What is being measured

Multi-value music metadata is stored differently per container:

- ID3v2.4 text frames use NUL-separated strings; ID3v2.3 has no standard
  multi-value representation (writers commonly join with `/`).
- MP4/iTunes atoms can hold several `data` boxes in one atom, or repeated atoms.
- FLAC and Opus use repeated Vorbis comment fields.
- APEv2 separates list items with NUL inside one item.
- ID3v2.3/genre and numeric conventions add extra per-tool quirks.

For every fixture we intend to store these three ordered two-value lists:

| field | intended values |
|---|---|
| `artist` | `["Alpha Artist", "Beta Artist"]` |
| `album_artist` | `["Alpha Album", "Beta Album"]` |
| `genre` | `["Rock", "Jazz"]` |

The values are deliberately plain ASCII with no punctuation so that any
mismatch is about multi-value representation rather than separators or Unicode.

### Definitions (fixed before the run)

- **Fixture**: one silent audio file in one container (MP3, MP4/M4A, FLAC, Opus,
  APE) written by one writer profile attempting the three multi-value fields.
- **Writer/format combination**: a distinct `(writer_profile, container)` pair
  that produced a fixture. We require `>= 40`; the corpus has exactly 40.
- **Read**: one reader tool run over one fixture. It returns normalized value
  lists for the three fields plus raw tool output.
- **Cell**: `(writer_profile, container, field, reader_tool)`. A cell agrees iff
  the reader's ordered list equals the intended list for that field. A cell is
  lossy otherwise.
- **Loss modes** (classified after read-back):
  - `agree` — exact ordered two-value list.
  - `empty` — no value returned.
  - `first_only` / `last_only` — only the first or last intended value.
  - `joined` — one string containing both values in order (any separator,
    including none).
  - `reordered` — both values in the wrong order, or extra/missing.
  - `partial` / `extra_values` / `other` — residual mismatch classes.
- **Kill K1**: agreement fraction over all cells `>= 0.90`, or fewer than 8
  lossy cells.
- **Kill K2**: fewer than 2 of the 5 containers have both a runnable real
  writer and a runnable real reader.

## Silent fixture generation

No external or copyrighted audio is used. Every fixture descends from a WAV
file written by Python's stdlib `wave` module: 0.2 s, 44.1 kHz, mono, 16-bit
PCM, all-zero samples (8820 frames, 17640 bytes). The WAV SHA-256 is recorded in
`reports/fixtures.json`.

Base containers are encoded once per fixture from that WAV:

- MP3: FFmpeg 7.0.2 (`libmp3lame`, 32 kbit/s), with `-id3v2_version 0
  -write_id3v1 0` so the base carries no tags.
- MP4/M4A: FFmpeg 7.0.2 (`aac`, 32 kbit/s).
- FLAC: FFmpeg 7.0.2 (`flac`).
- Opus: FFmpeg 7.0.2 (`libopus`, 16 kbit/s).
- APE: Monkey's Audio SDK 13.73 console `mac` compiled from pinned source
  (`-c2000` normal compression) — FFmpeg has no APE muxer.

FFmpeg runs use `-fflags +bitexact`. Two container normalizations make fixture
bytes reproducible across runs without touching tags or audio:

1. **Ogg serial normalization** (`src/manyartists/oggfix.py`): Ogg encoders pick
   a random logical-stream serial number. Every page's serial is set to `1` and
   its Ogg CRC recomputed. Page payloads (including OpusTags comments) are
   untouched.
2. **MP4 timestamp normalization** (`src/manyartists/mp4fix.py`):
   `mvhd`/`tkhd`/`mdhd` creation/modification times are zeroed. Some writers
   (notably AtomicParsley) stamp the current time; tags and audio are touched
   only at those timestamp fields.

`experiments/run_matrix.py` performs two independent full generations from
generated silence (`run1`, `run2`) and compares every fixture's SHA-256 and
size; `reports/fixtures.json` records both digests and `deterministic_all`.

## Writers (13 tools, 40 writer/format combinations, 5 containers)

Each profile invokes a real tool's multi-value interface. Some tools do not
actually preserve two values at write time; those are still real user pipelines
and are included (and reported as lossy), rather than silently dropped.

| tool (pinned) | profiles / containers | how multi-values are requested |
|---|---|---|
| mutagen 1.48.1 | 7: MP3 ID3v2.4, MP3 ID3v2.3, MP3 APEv2, MP4, FLAC, Opus, APE | native Python tags (`ID3`, `MP4`, `FLAC`, `OggOpus`, `APEv2`) |
| TagLib 2.2.1 | 6: MP3 ID3v2.4, MP3 ID3v2.3, MP4, FLAC, Opus, APE | `tools/taglib_cli.cpp` (multi-string ID3 frames, MP4 StringList, repeated Xiph fields, APE StringList) |
| kid3-cli 3.9.7 | 6: MP3 ID3v2.4, MP3 APEv2, MP4, FLAC, Opus, APE | `kid3-cli -c 'set ... "A|B"'` |
| FFmpeg 7.0.2 | 7: MP3 ID3v2.4, MP3 ID3v2.3, MP3 APEv2, MP4 iTunes, MP4 mdta, FLAC, Opus | repeated `-metadata key=value` (dictionary keeps last) |
| tageditor 3.9.12 | 5: MP3 ID3v2.4, MP3 ID3v2.3, MP4, FLAC, Opus | tageditor JS script API assigning arrays |
| eyeD3 0.9.11 | 2: MP3 ID3v2.4, MP3 ID3v2.3 | repeated `-a`/`-b`/`-G` flags (last wins) |
| id3v2 0.1.12 | 1: MP3 | repeated `-a`, `--TPE2`, `--TCON` flags (last wins) |
| AtomicParsley 20240608 | 1: MP4 | repeated `--artist`/`--albumArtist`/`--genre` flags (last wins) |
| ExifTool 13.71 | 1: MP4 | `-sep '; '` with joined values (single stored string) |
| metaflac 1.5.0 | 1: FLAC | repeated `--set-tag=ARTIST=...` |
| flac 1.5.0 | 1: FLAC | repeated `--tag=ARTIST=...` while encoding |
| opusenc 0.2 | 1: Opus | repeated `--comment ARTIST=...` with fixed `--serial 1` |
| opustags 1.10.1 | 1: Opus | repeated `-a ARTIST=...` |

Notes:

- ExifTool can read all five containers but in 13.71 refuses to write
  MP3/FLAC/Opus/APE ("Writing of ... files is not yet supported"), so its only
  writer profile is MP4.
- FFmpeg has no APE muxer in this build; tageditor does not support APE tags.
- Kid3's FLAC/Opus writer stores a literal pipe-joined single comment when given
  `"A|B"`; this is still a real writer pipeline and is measured.
- Mutagen ID3v2.3 saving joins values with `/` inside one frame; measured.

## Readers (8 tools)

| reader adapter | pinned tool | containers | normalization |
|---|---|---|---|
| `mutagen` | mutagen 1.48.1 | all 5 | per-format mutagen APIs; MP3 checks ID3v2 TPE1/TPE2/TCON then falls back to APEv2; APEv2 values split into list |
| `ffprobe` | ffprobe 7.0.2 | all 5 | `-show_format -show_streams` JSON; collects format and stream tags; each JSON tag is a string (it cannot expose a list) |
| `exiftool` | ExifTool 13.71 | all 5 | `-G1 -a -s -sep '@@SEP@@' -Artist -AlbumArtist -Band -Genre`; repeated output lines and separator splits accumulate into a list; `Band` is mapped to `album_artist` because ExifTool names ID3 TPE2 "Band" |
| `taglib` | TagLib 2.2.1 CLI | all 5 | `FileRef::properties()` property map (ARTIST/ALBUMARTIST/GENRE StringLists) |
| `kid3` | kid3-cli 3.9.7 | all 5 | three `get` calls; CLI multi-value separator `|` is split; for MP3 with no default-tag values, falls back to APEv2 tag 3 |
| `tinytag` | TinyTag 2.3.4 | MP3/MP4/FLAC/Opus | uses `as_dict()` lists (the `.artist` attribute exposes only first value) |
| `mediainfo` | MediaInfo 26.01 | all 5 | JSON `Performer`, `Album_Performer`, `Genre` strings |
| `tageditor` | tageditor 3.9.12 | MP3/MP4/FLAC/Opus | `get -n artist albumartist genre`, repeated field lines collected |

Container capability exclusions are fixed in `constants.READER_CAPABILITIES`:
TinyTag 2.3.4 has no Monkey's Audio reader, and tageditor does not read APE.
They are not counted as lossy on APE; a missing capability on a supported
container *is* recorded (for example, ffprobe ignores APEv2 tags on MP3).

Raw reader output is kept per read in `reports/matrix.json` under `reads`
(`raw` field), and normalized lists per field are in every cell.

## Matrix and repro verification

`experiments/run_matrix.py`:

1. Probes tool versions live into `reports/tool-versions.json`.
2. Generates all 40 fixtures twice from silence into `.runtime/work/run1` and
   `run2`; writes `reports/fixtures.json`.
3. Runs every supported reader over every fixture (314 reads -> 942 cells);
   writes `reports/matrix.json`, `reports/matrix.csv`, and the packaged
   `src/manyartists/data/pipeline_matrix.json` used by `manyartists check`.
4. Writes every lossy cell with a standalone repro command to
   `reports/lossy.json`.
5. Re-executes each distinct lossy pipeline twice from clean fixtures rebuilt
   from generated silence (fresh work directory per run) and checks that each
   lossy cell's field value matches the matrix observation and is not the
   expected list in both runs; writes `reports/repros.json`.
6. Runs the `manyartists check` CLI on known lossy and compatible pipelines,
   capturing exit codes and parsed verdicts into `reports/cli-checks.json`.
7. Writes `reports/summary.md` and `reports/findings.md` from the actual matrix.

A clean-checkout repro for any lossy cell is:

```bash
uv run python experiments/repro.py --cell-id <profile>--<format>--<field>--<reader>
```

It rebuilds the base and fixture from generated silence under `.runtime/`,
invokes the pinned writer and reader, and exits 0 iff the disagreement is
reproduced. Example:
`uv run python experiments/repro.py --cell-id mutagen-mp3-v24--mp3--artist--ffprobe`.

## Gate evaluation

`experiments/check_gate.py` computes every observed value from the checked-in
`reports/*.json` and the test count in `tests/`, then writes
`reports/gate.json`. It does not embed expected counts. `--verify-fresh`
recomputes the evaluation and compares it byte-for-byte (as parsed JSON) with
`reports/gate.json`; CI runs it.

- **S1** passes if fixtures have >=40 distinct `(profile, format)` pairs, all 5
  containers, all fixtures `silence_derived` and `deterministic` across the two
  generations.
- **S2** passes if >=3 distinct real writer tools and >=3 distinct real reader
  tools have non-missing versions, every fixture x supported-reader read exists
  and carries 3 fields and raw output.
- **S3** passes if >=8 lossy cells span >=2 formats and >=2 readers, every
  lossy cell is present in `lossy.json` with a repro command, and every lossy
  cell is verified 2/2 in `repros.json`.
- **S4** passes if `cli-checks.json` has a known lossy pipeline classified with
  exit 2 and a compatible pipeline with exit 0, the checked-in report files
  exist, and tests exist.
- **K1/K2** are computed from the same evidence; any triggered kill criterion
  makes `gate_passed` false.

## Bounded scope and non-goals

- **Not run:** Navidrome and Jellyfin read-only scans (mentioned in the wider
  proposal MVP), lofty, Mp3tag, GUI taggers, Windows/macOS environments.
- One environment (HP EliteDesk, Ubuntu 26.04, CPU-only). FFmpeg/ExifTool/mac/
  TagLib/tageditor/Python deps are fetched from pinned releases; Ubuntu CLI
  tools (`kid3-cli`, `flac`, `opus-tools`, `id3v2`, `AtomicParsley`, `opustags`,
  `mediainfo`) are pinned to the exact package versions recorded in
  `reports/tool-versions.json`. A different distro release may ship different
  versions for those CLI tools; regenerate reports there rather than mixing.
- No network access is needed at check time; `scripts/setup-runtime.sh` needs
  network once to fetch pinned artifacts (or apt packages).
- Fixtures are synthetic silence with plain ASCII values. Unicode, embedded
  separators, very large tags, malformed files and artwork handling are out of
  scope.

## Prior art

- Auxio issue #708 (MP4 repeated atoms vs single atom): same layout class; our
  pinned mutagen 1.48.1 writes one atom with two `data` boxes and tageditor
  3.9.12 writes repeated atoms. The literal mutagen-vs-Mp3tag claim was not
  replicated because Mp3tag was not available; candidate, not
  maintainer-confirmed.
- Symfonium "Multiple artist support for m4a" thread (TagLib ignores repeated
  atoms, FFmpeg reads them): TagLib 2.2.1 did ignore the second repeated atom
  written by tageditor; FFmpeg 7.0.2/ffprobe returned only the last repeated
  atom, not both. Partial class reproduction; candidate, not
  maintainer-confirmed.
- TagLibSharp2 issue #345 (ffprobe/exiftool/MediaInfo show only first value of
  multi-value ID3v2 custom field): our standard TPE1/TPE2/TCON frames show
  ffprobe/MediaInfo first-only and ExifTool slash-joined on ID3v2.4; same
  failure class, different field type and pinned versions; not a literal issue
  repro.
- soul-audio-core PR #188: prior 24-file generated internal corpus with
  single-value expectations; here 40 public writer/format combinations and 942
  cells with multi-value fields across 5 containers.
- PICARD-376: prior single-incompatibility documentation; here a matrix and
  reproducible classification of the disagreements rather than one ticket.
