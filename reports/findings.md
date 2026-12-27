# manyartists findings

Generated from the checked-in matrix by `experiments/run_matrix.py`; every number below is
computed from real pinned-tool executions (no synthetic cells).

## Headline

- **40 writer/format combinations** over 5 containers, **942 cells** (314 fixture-reader reads).
- **353 agree / 589 lossy** (37.5% agreement) across 8 reader tools.
- Lossy cells touch formats: ape, flac, mp3, mp4, opus; readers: exiftool, ffprobe, kid3, mediainfo, mutagen, tageditor, taglib, tinytag.
- All 589 lossy cells were re-executed twice from fresh silent fixtures (2/2 reproduced: True).

## Agreement by format

- `ape`: 27/54 cells agree (50.0%); 27 lossy
- `flac`: 78/168 cells agree (46.4%); 90 lossy
- `mp3`: 104/360 cells agree (28.9%); 256 lossy
- `mp4`: 66/192 cells agree (34.4%); 126 lossy
- `opus`: 78/168 cells agree (46.4%); 90 lossy

## Agreement by reader

- `exiftool`: 42/120 cells agree (35.0%)
- `ffprobe`: 0/120 cells agree (0.0%)
- `kid3`: 48/120 cells agree (40.0%)
- `mediainfo`: 0/120 cells agree (0.0%)
- `mutagen`: 75/120 cells agree (62.5%)
- `tageditor`: 58/111 cells agree (52.3%)
- `taglib`: 72/120 cells agree (60.0%)
- `tinytag`: 58/111 cells agree (52.3%)

## Loss modes (all cells)

- `agree`: 353
- `empty`: 39
- `first_only`: 107
- `joined`: 193
- `last_only`: 245
- `partial`: 5

## Selected pipeline evidence

| writer profile / format -> reader | field | observed | expected | mode |
|---|---|---|---|---|
| `mutagen-mp3-v24` / mp3 -> mutagen | artist | `["Alpha Artist", "Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | agree (ID3v2.4 round-trip agrees) |
| `mutagen-mp3-v24` / mp3 -> ffprobe | artist | `["Alpha Artist"]` | `["Alpha Artist", "Beta Artist"]` | first_only (ffprobe exposes first value only) |
| `mutagen-mp3-v24` / mp3 -> exiftool | artist | `["Alpha Artist/Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | joined (ExifTool joins TPE1 values with /) |
| `mutagen-mp3-v23` / mp3 -> mutagen | artist | `["Alpha Artist/Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | joined (mutagen downgrade to v2.3 joins with /) |
| `taglib-mp3-v23` / mp3 -> tinytag | genre | `["Rock"]` | `["Rock", "Jazz"]` | first_only (TagLib v2.3 numeric TCON -> TinyTag first ID) |
| `mutagen-flac` / flac -> ffprobe | artist | `["Alpha Artist;Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | joined (FFmpeg joins repeated comments with ;) |
| `mutagen-flac` / flac -> mediainfo | artist | `["Alpha Artist / Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | joined (MediaInfo joins repeated comments with ' / ') |
| `mutagen-flac` / flac -> kid3 | artist | `["Alpha Artist"]` | `["Alpha Artist", "Beta Artist"]` | first_only (kid3 CLI loses repeated Vorbis comments) |
| `mutagen-mp4` / mp4 -> taglib | artist | `["Alpha Artist", "Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | agree (TagLib reads both data boxes in one atom) |
| `tageditor-mp4` / mp4 -> taglib | artist | `["Alpha Artist"]` | `["Alpha Artist", "Beta Artist"]` | first_only (TagLib ignores second repeated MP4 atom) |
| `tageditor-mp4` / mp4 -> ffprobe | artist | `["Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | last_only (FFmpeg/ffprobe exposes last repeated MP4 atom) |
| `kid3-flac` / flac -> taglib | artist | `["Alpha Artist|Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | joined (kid3 wrote one literal pipe comment) |
| `kid3-flac` / flac -> kid3 | artist | `["Alpha Artist", "Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | agree (kid3 re-splits its own pipe output) |
| `mutagen-mp3-apev2` / mp3 -> taglib | artist | `["Alpha Artist", "Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | agree (TagLib reads APEv2 NUL-separated values) |
| `mutagen-mp3-apev2` / mp3 -> ffprobe | artist | `[]` | `["Alpha Artist", "Beta Artist"]` | empty (FFmpeg ignores APEv2 tag on MP3) |
| `mutagen-mp3-apev2` / mp3 -> exiftool | artist | `["Alpha ArtistBeta Artist"]` | `["Alpha Artist", "Beta Artist"]` | joined (ExifTool concatenates APEv2 values) |
| `atomicparsley-mp4` / mp4 -> mutagen | artist | `["Beta Artist"]` | `["Alpha Artist", "Beta Artist"]` | last_only (AtomicParsley repeated flag keeps last) |

Each row is a real cell; `observed` is the ordered value list returned by the reader
adapter (raw tool output is in `reports/matrix.json` under `reads`). Run any lossy cell
from a clean checkout (after `bash scripts/setup-runtime.sh`) with:

```bash
uv run python experiments/repro.py --cell-id <cell_id>
```

## Prior art and what reproduced

- **Auxio #708 (MP4 atom layouts):** our pinned mutagen 1.48.1 writes one `©ART` atom
  containing two `data` boxes (same for TagLib/kid3); tageditor 3.9.12 writes two repeated
  `©ART` atoms. Readers disagree across those layouts (`tageditor-mp4 -> taglib` keeps only
  Alpha Artist; `tageditor-mp4 -> ffprobe` returns only Beta Artist; `mutagen-mp4 -> taglib`
  returns both). This reproduces the general multi-value MP4 layout incompatibility class,
  but the proposal's literal 'mutagen repeated atoms vs Mp3tag one atom' wording did not
  reproduce with these tools/versions (Mp3tag is not available on Linux). **Candidate; not
  maintainer-confirmed.**
- **Symfonium M4A thread:** TagLib 2.2.1 indeed returned only the first value when tageditor
  wrote repeated MP4 atoms, consistent with the thread. In our pinned FFmpeg 7.0.2,
  ffprobe returned only the *last* repeated atom rather than both, so the thread's FFmpeg
  half did not reproduce literally here. **Candidate; not maintainer-confirmed.**
- **TagLibSharp2 #345 (third-party readers collapse ID3v2 multi-values):** ffprobe and
  MediaInfo returned only the first value for multi-value ID3v2 TPE1/TPE2/TCON frames;
  ExifTool joined null-separated ID3v2 values with `/`. Our test uses standard frames, not a
  custom field, so this is the same failure class rather than a literal issue repro.
- **soul-audio-core PR #188:** prior internal corpus of 24 generated files with single-value
  expectations. This project extends that to 40 public writer/format combinations with
  multi-value fields across 5 containers and 942 writer/format/field/reader cells.
- **PICARD-376:** prior documentation of a tag incompatibility; here we systematically map
  the disagreements across tools rather than fixing one ticket.

## Limitations and caveats

- Values are deliberately boring ASCII (`Alpha Artist`/`Beta Artist`, etc.) so disagreements
  are about multi-value encoding, not Unicode or embedded separators. Real libraries contain
  Unicode, slashes, semicolons and commas that can make results worse.
- Fixtures are 0.2 s of generated digital silence; no copyrighted audio is used.
- Writer profiles invoke each tool's documented multi-value path. Some real CLIs (FFmpeg,
  eyeD3, id3v2, AtomicParsley, ExifTool `-sep`, mutagen ID3v2.3) collapse repeated values at
  write time; these are reported as lossy writer->reader cells rather than silently dropped.
- Reader adapters expose each tool's documented representation: ffprobe and MediaInfo only
  emit strings, so they can never return an exact two-element list; TinyTag exposes lists via
  `as_dict()` (its `.artist` attribute is first-only); ExifTool exposes ID3v2 TPE2 as `Band`;
  kid3 CLI uses `|` as its list separator. Adapter rules are documented in `readers.py` and
  `docs/methodology.md`.
- kid3's own FLAC/Opus writer stores a literal pipe-joined comment; kid3 can re-split its own
  output so `kid3 -> kid3` agrees while every other reader sees one pipe-joined value.
- Scope is one pinned CPU-only environment (versions in `reports/tool-versions.json`).
  Navidrome/Jellyfin read-only scans from the wider proposal MVP were **not** run; lofty and
  Mp3tag were not available/tested. FFmpeg has no APE muxer in this build, tinyTag/tageditor
  do not read APE, and tageditor does not write APE.
- Map: `reports/matrix.json`, `reports/matrix.csv`, `reports/lossy.json` (one repro command
  per lossy cell), `reports/repros.json` (2/2 verification), `reports/gate.json`.
