# Changelog

## v0.1.0 — 2026-12-27

Initial public release.

- Deterministic silent-audio fixture corpus across MP3, MP4/M4A, FLAC, Opus
  and APE: 40 writer/format combinations from 13 real writer tools (mutagen
  1.48.1, TagLib 2.2.1 via `tools/taglib_cli.cpp`, kid3-cli 3.9.7, FFmpeg 7.0.2,
  tageditor 3.9.12, eyeD3 0.9.11, id3v2 0.1.12, AtomicParsley 20240608,
  ExifTool 13.71, metaflac/flac 1.5.0, opusenc 0.2, opustags 1.10.1).
- Compatibility matrix from 8 real reader tools (mutagen, ffprobe, ExifTool,
  TagLib, kid3-cli, TinyTag, MediaInfo, tageditor): 314 fixture-reader reads,
  942 cells, 353 agree / 589 lossy (37.5% agreement) across all 5 containers.
- Clean-checkout repro command per lossy cell (`experiments/repro.py
  --cell-id ...`); all 589 lossy cells verified 2/2 from freshly rebuilt silent
  fixtures.
- `manyartists check` CLI classifying `(writer profile, format, reader)`
  pipelines as compatible (exit 0) or lossy (exit 2), backed by the checked-in
  matrix and packaged data.
- Deterministic fixture regeneration (two full runs byte-identical; Ogg serial
  and MP4 timestamp normalization).
- Pre-registered gate (`GATE.md`): S1–S4 passed, K1–K2 not triggered,
  `gate_passed: true` in `reports/gate.json`.
- Checked-in evidence in `reports/`: `fixtures.json`, `tool-versions.json`,
  `matrix.json`, `matrix.csv`, `lossy.json`, `repros.json`, `cli-checks.json`,
  `summary.md`, `findings.md`, `gate.json`.
- Tests: 39 tests (offline unit/logic/gate + live real-tool tests); CI has
  offline and live jobs with gate freshness verification.
- Prior art/limitations documented in `README.md`, `docs/methodology.md` and
  `reports/findings.md` (Auxio #708, Symfonium M4A thread, TagLibSharp2 #345,
  soul-audio-core PR #188, PICARD-376). Findings are labelled candidate/not
  maintainer-confirmed where not literally reproduced. Navidrome/Jellyfin scans
  and lofty/Mp3tag were not part of this bounded run.
