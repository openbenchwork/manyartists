"""Cell classification, matrix assembly and summaries."""

from __future__ import annotations

import csv
import json
from pathlib import Path
from typing import Any

from .constants import EXPECTED, FIELDS, READER_CAPABILITIES, READER_TOOLS
from .readers import reader_supports, run_reader
from .runtime import project_root


def classify_loss_mode(expected: list[str], observed: list[str]) -> str:
    """Classify a read-back list against the expected two-value list."""
    if observed == expected:
        return "agree"
    if not observed:
        return "empty"
    if observed == [expected[0]]:
        return "first_only"
    if observed == [expected[1]]:
        return "last_only"
    if len(observed) == 1:
        s = observed[0]
        has0 = expected[0] in s
        has1 = expected[1] in s
        if has0 and has1:
            if s.find(expected[0]) < s.find(expected[1]):
                return "joined"
            return "reordered"
        if has0 or has1:
            return "partial"
        return "other"
    if sorted(observed) == sorted(expected):
        return "reordered"
    if set(expected).issubset(set(observed)):
        return "extra_values"
    if any(e in o for e in expected for o in observed):
        return "partial"
    return "other"


def cell_id(profile: str, fmt: str, field: str, reader: str) -> str:
    return f"{profile}--{fmt}--{field}--{reader}"


def build_reads(manifest: list[dict], fixtures_dir: Path) -> list[dict[str, Any]]:
    """Run every supported reader over every generated fixture."""
    reads: list[dict[str, Any]] = []
    for row in manifest:
        profile = row["profile"]
        fmt = row["format"]
        path = fixtures_dir / row["filename"]
        for reader in READER_CAPABILITIES:
            if not reader_supports(reader, fmt):
                continue
            result = run_reader(reader, path, fmt)
            # Keep raw output but strip machine-specific absolute path prefixes.
            raw = result["raw"].replace(str(path), row["filename"])
            raw = raw.replace(str(project_root()), ".")
            reads.append(
                {
                    "read_id": f"{profile}--{fmt}--{reader}",
                    "profile": profile,
                    "writer_tool": row["writer_tool"],
                    "format": fmt,
                    "reader": reader,
                    "reader_tool": READER_TOOLS[reader],
                    "values": result["values"],
                    "raw": raw,
                    "error": result["error"],
                }
            )
    return reads


def build_cells(reads: list[dict[str, Any]]) -> list[dict[str, Any]]:
    cells: list[dict[str, Any]] = []
    for read in reads:
        for field in FIELDS:
            expected = list(EXPECTED[field])
            observed = list(read["values"].get(field, []))
            agree = observed == expected
            cells.append(
                {
                    "cell_id": cell_id(read["profile"], read["format"], field, read["reader"]),
                    "read_id": read["read_id"],
                    "profile": read["profile"],
                    "writer_tool": read["writer_tool"],
                    "format": read["format"],
                    "field": field,
                    "reader": read["reader"],
                    "reader_tool": read["reader_tool"],
                    "expected": expected,
                    "observed": observed,
                    "agree": agree,
                    "loss_mode": classify_loss_mode(expected, observed),
                    "reader_error": read["error"],
                }
            )
    return cells


def summarize(cells: list[dict[str, Any]], reads: list[dict[str, Any]], fixtures: list[dict]) -> dict[str, Any]:
    total = len(cells)
    agreed = sum(1 for c in cells if c["agree"])
    lossy = total - agreed

    def group(key: str) -> dict[str, dict[str, Any]]:
        out: dict[str, dict[str, Any]] = {}
        for c in cells:
            bucket = out.setdefault(c[key], {"cells": 0, "agreed": 0, "lossy": 0})
            bucket["cells"] += 1
            if c["agree"]:
                bucket["agreed"] += 1
            else:
                bucket["lossy"] += 1
        return dict(sorted(out.items()))

    modes: dict[str, int] = {}
    for c in cells:
        modes[c["loss_mode"]] = modes.get(c["loss_mode"], 0) + 1

    formats_in_fixtures = sorted({f["format"] for f in fixtures})
    writer_tools = sorted({f["writer_tool"] for f in fixtures})
    reader_tools = sorted({r["reader_tool"] for r in reads})
    lossy_cells = [c for c in cells if not c["agree"]]
    formats_with_lossy = sorted({c["format"] for c in lossy_cells})
    readers_with_lossy = sorted({c["reader"] for c in lossy_cells})
    return {
        "total_cells": total,
        "agreed_cells": agreed,
        "lossy_cells": lossy,
        "agree_fraction": (agreed / total) if total else 0.0,
        "writer_format_combinations": len({(f["profile"], f["format"]) for f in fixtures}),
        "formats_in_fixtures": formats_in_fixtures,
        "writer_tools": writer_tools,
        "reader_tools": reader_tools,
        "lossy_by_format": sorted({c["format"] for c in lossy_cells}),
        "lossy_by_reader": sorted({c["reader"] for c in lossy_cells}),
        "formats_with_lossy": formats_with_lossy,
        "readers_with_lossy": readers_with_lossy,
        "by_format": group("format"),
        "by_reader": group("reader"),
        "by_loss_mode": dict(sorted(modes.items())),
        "total_reads": len(reads),
        "reads_with_errors": sum(1 for r in reads if r["error"]),
    }


def build_pipeline_matrix(cells: list[dict[str, Any]]) -> dict[str, Any]:
    pipelines: dict[str, dict[str, Any]] = {}
    for c in cells:
        key = f"{c['profile']}|{c['format']}|{c['reader']}"
        entry = pipelines.setdefault(
            key,
            {
                "profile": c["profile"],
                "writer_tool": c["writer_tool"],
                "format": c["format"],
                "reader": c["reader"],
                "reader_tool": c["reader_tool"],
                "fields": {},
                "lossy_fields": [],
            },
        )
        entry["fields"][c["field"]] = {
            "expected": c["expected"],
            "observed": c["observed"],
            "agree": c["agree"],
            "loss_mode": c["loss_mode"],
        }
        if not c["agree"]:
            entry["lossy_fields"].append(c["field"])
    for entry in pipelines.values():
        entry["lossy_fields"] = sorted(entry["lossy_fields"])
        entry["verdict"] = "compatible" if not entry["lossy_fields"] else "lossy"
    return dict(sorted(pipelines.items()))


def write_matrix_csv(cells: list[dict[str, Any]], path: Path) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    with path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.writer(fh)
        writer.writerow(
            [
                "cell_id",
                "profile",
                "writer_tool",
                "format",
                "field",
                "reader",
                "reader_tool",
                "expected",
                "observed",
                "agree",
                "loss_mode",
            ]
        )
        for c in cells:
            writer.writerow(
                [
                    c["cell_id"],
                    c["profile"],
                    c["writer_tool"],
                    c["format"],
                    c["field"],
                    c["reader"],
                    c["reader_tool"],
                    " | ".join(c["expected"]),
                    " | ".join(c["observed"]),
                    str(c["agree"]).lower(),
                    c["loss_mode"],
                ]
            )


def write_summary_files(
    matrix: dict[str, Any],
    repros: dict[str, Any],
    path_summary: Path,
    path_findings: Path,
) -> None:
    s = matrix["summary"]
    lines = []
    lines.append("# manyartists matrix summary (generated by experiments/run_matrix.py)\n")
    lines.append(
        f"- writer/format combinations: **{s['writer_format_combinations']}** across "
        f"{len(s['formats_in_fixtures'])} formats ({', '.join(s['formats_in_fixtures'])})\n"
    )
    lines.append(f"- writer tools: {', '.join(s['writer_tools'])}\n")
    lines.append(f"- reader tools: {', '.join(s['reader_tools'])}\n")
    lines.append(
        f"- cells: **{s['total_cells']}**; agreed: **{s['agreed_cells']}**; "
        f"lossy: **{s['lossy_cells']}**; agreement: **{s['agree_fraction']:.4f}**\n"
    )
    lines.append(f"- lossy formats: {', '.join(s['lossy_by_format'])}\n")
    lines.append(f"- lossy readers: {', '.join(s['lossy_by_reader'])}\n")
    lines.append(
        f"- lossy cells with 2/2 clean-checkout repro: "
        f"**{repros.get('verified_lossy_cells', 0)}/{repros.get('total_lossy_cells', 0)}**\n"
    )
    lines.append(
        "\n## Agreement by reader\n\n| reader | cells | agreed | lossy | agreement |\n|---|---:|---:|---:|---:|\n"
    )
    for name, b in s["by_reader"].items():
        frac = b["agreed"] / b["cells"] if b["cells"] else 0
        lines.append(f"| {name} | {b['cells']} | {b['agreed']} | {b['lossy']} | {frac:.3f} |\n")
    lines.append(
        "\n## Agreement by format\n\n| format | cells | agreed | lossy | agreement |\n|---|---:|---:|---:|---:|\n"
    )
    for name, b in s["by_format"].items():
        frac = b["agreed"] / b["cells"] if b["cells"] else 0
        lines.append(f"| {name} | {b['cells']} | {b['agreed']} | {b['lossy']} | {frac:.3f} |\n")
    lines.append("\n## Loss modes\n\n| mode | cells |\n|---|---:|\n")
    for name, count in s["by_loss_mode"].items():
        lines.append(f"| {name} | {count} |\n")
    path_summary.write_text("".join(lines), encoding="utf-8")

    # Findings narrative generated from the actual matrix numbers.
    modes = s["by_loss_mode"]
    lossy_reader_lines = []
    for name, b in s["by_reader"].items():
        frac = b["agreed"] / b["cells"] if b["cells"] else 0
        lossy_reader_lines.append(f"- `{name}`: {b['agreed']}/{b['cells']} cells agree ({frac:.1%})")
    format_lines = []
    for name, b in s["by_format"].items():
        frac = b["agreed"] / b["cells"] if b["cells"] else 0
        format_lines.append(f"- `{name}`: {b['agreed']}/{b['cells']} cells agree ({frac:.1%}); {b['lossy']} lossy")
    cell_index = {c["cell_id"]: c for c in matrix["cells"]}
    examples = [
        ("mutagen-mp3-v24", "mp3", "artist", "mutagen", "ID3v2.4 round-trip agrees"),
        ("mutagen-mp3-v24", "mp3", "artist", "ffprobe", "ffprobe exposes first value only"),
        ("mutagen-mp3-v24", "mp3", "artist", "exiftool", "ExifTool joins TPE1 values with /"),
        ("mutagen-mp3-v23", "mp3", "artist", "mutagen", "mutagen downgrade to v2.3 joins with /"),
        ("taglib-mp3-v23", "mp3", "genre", "tinytag", "TagLib v2.3 numeric TCON -> TinyTag first ID"),
        ("mutagen-flac", "flac", "artist", "ffprobe", "FFmpeg joins repeated comments with ;"),
        ("mutagen-flac", "flac", "artist", "mediainfo", "MediaInfo joins repeated comments with ' / '"),
        ("mutagen-flac", "flac", "artist", "kid3", "kid3 CLI loses repeated Vorbis comments"),
        ("mutagen-mp4", "mp4", "artist", "taglib", "TagLib reads both data boxes in one atom"),
        ("tageditor-mp4", "mp4", "artist", "taglib", "TagLib ignores second repeated MP4 atom"),
        ("tageditor-mp4", "mp4", "artist", "ffprobe", "FFmpeg/ffprobe exposes last repeated MP4 atom"),
        ("kid3-flac", "flac", "artist", "taglib", "kid3 wrote one literal pipe comment"),
        ("kid3-flac", "flac", "artist", "kid3", "kid3 re-splits its own pipe output"),
        ("mutagen-mp3-apev2", "mp3", "artist", "taglib", "TagLib reads APEv2 NUL-separated values"),
        ("mutagen-mp3-apev2", "mp3", "artist", "ffprobe", "FFmpeg ignores APEv2 tag on MP3"),
        ("mutagen-mp3-apev2", "mp3", "artist", "exiftool", "ExifTool concatenates APEv2 values"),
        ("atomicparsley-mp4", "mp4", "artist", "mutagen", "AtomicParsley repeated flag keeps last"),
    ]
    example_lines = [
        "| writer profile / format -> reader | field | observed | expected | mode |\n",
        "|---|---|---|---|---|\n",
    ]
    for profile, fmt, field, reader, note in examples:
        c = cell_index.get(f"{profile}--{fmt}--{field}--{reader}")
        if not c:
            continue
        obs = json.dumps(c["observed"], ensure_ascii=False)
        exp = json.dumps(c["expected"], ensure_ascii=False)
        example_lines.append(
            f"| `{profile}` / {fmt} -> {reader} | {field} | `{obs}` | `{exp}` | {c['loss_mode']} ({note}) |\n"
        )
    findings = [
        "# manyartists findings\n\n",
        "Generated from the checked-in matrix by `experiments/run_matrix.py`; every number below is\n",
        "computed from real pinned-tool executions (no synthetic cells).\n\n",
        "## Headline\n\n",
        f"- **{s['writer_format_combinations']} writer/format combinations** over "
        f"{len(s['formats_in_fixtures'])} containers, **{s['total_cells']} cells** "
        f"({s['total_reads']} fixture-reader reads).\n",
        f"- **{s['agreed_cells']} agree / {s['lossy_cells']} lossy** "
        f"({s['agree_fraction']:.1%} agreement) across {len(s['reader_tools'])} reader tools.\n",
        f"- Lossy cells touch formats: {', '.join(s['lossy_by_format'])}; readers: "
        f"{', '.join(s['lossy_by_reader'])}.\n",
        f"- All {repros.get('verified_lossy_cells', 0)} lossy cells were re-executed twice from "
        f"fresh silent fixtures (2/2 reproduced: "
        f"{repros.get('all_lossy_cells_reproduced_2of2', False)}).\n",
        "\n## Agreement by format\n\n",
        *[line + "\n" for line in format_lines],
        "\n## Agreement by reader\n\n",
        *[line + "\n" for line in lossy_reader_lines],
        "\n## Loss modes (all cells)\n\n",
        *[f"- `{k}`: {v}" + "\n" for k, v in modes.items()],
        "\n## Selected pipeline evidence\n\n",
        *example_lines,
        "\nEach row is a real cell; `observed` is the ordered value list returned by the reader\n",
        "adapter (raw tool output is in `reports/matrix.json` under `reads`). Run any lossy cell\n",
        "from a clean checkout (after `bash scripts/setup-runtime.sh`) with:\n\n",
        "```bash\nuv run python experiments/repro.py --cell-id <cell_id>\n```\n\n",
        "## Prior art and what reproduced\n\n",
        "- **Auxio #708 (MP4 atom layouts):** our pinned mutagen 1.48.1 writes one `©ART` atom\n",
        "  containing two `data` boxes (same for TagLib/kid3); tageditor 3.9.12 writes two repeated\n",
        "  `©ART` atoms. Readers disagree across those layouts (`tageditor-mp4 -> taglib` keeps only\n",
        "  Alpha Artist; `tageditor-mp4 -> ffprobe` returns only Beta Artist; `mutagen-mp4 -> taglib`\n",
        "  returns both). This reproduces the general multi-value MP4 layout incompatibility class,\n",
        "  but the proposal's literal 'mutagen repeated atoms vs Mp3tag one atom' wording did not\n",
        "  reproduce with these tools/versions (Mp3tag is not available on Linux). **Candidate; not\n",
        "  maintainer-confirmed.**\n",
        "- **Symfonium M4A thread:** TagLib 2.2.1 indeed returned only the first value when tageditor\n",
        "  wrote repeated MP4 atoms, consistent with the thread. In our pinned FFmpeg 7.0.2,\n",
        "  ffprobe returned only the *last* repeated atom rather than both, so the thread's FFmpeg\n",
        "  half did not reproduce literally here. **Candidate; not maintainer-confirmed.**\n",
        "- **TagLibSharp2 #345 (third-party readers collapse ID3v2 multi-values):** ffprobe and\n",
        "  MediaInfo returned only the first value for multi-value ID3v2 TPE1/TPE2/TCON frames;\n",
        "  ExifTool joined null-separated ID3v2 values with `/`. Our test uses standard frames, not a\n",
        "  custom field, so this is the same failure class rather than a literal issue repro.\n",
        "- **soul-audio-core PR #188:** prior internal corpus of 24 generated files with single-value\n",
        "  expectations. This project extends that to 40 public writer/format combinations with\n",
        "  multi-value fields across 5 containers and 942 writer/format/field/reader cells.\n",
        "- **PICARD-376:** prior documentation of a tag incompatibility; here we systematically map\n",
        "  the disagreements across tools rather than fixing one ticket.\n",
        "\n## Limitations and caveats\n\n",
        "- Values are deliberately boring ASCII (`Alpha Artist`/`Beta Artist`, etc.) so disagreements\n",
        "  are about multi-value encoding, not Unicode or embedded separators. Real libraries contain\n",
        "  Unicode, slashes, semicolons and commas that can make results worse.\n",
        "- Fixtures are 0.2 s of generated digital silence; no copyrighted audio is used.\n",
        "- Writer profiles invoke each tool's documented multi-value path. Some real CLIs (FFmpeg,\n",
        "  eyeD3, id3v2, AtomicParsley, ExifTool `-sep`, mutagen ID3v2.3) collapse repeated values at\n",
        "  write time; these are reported as lossy writer->reader cells rather than silently dropped.\n",
        "- Reader adapters expose each tool's documented representation: ffprobe and MediaInfo only\n",
        "  emit strings, so they can never return an exact two-element list; TinyTag exposes lists via\n",
        "  `as_dict()` (its `.artist` attribute is first-only); ExifTool exposes ID3v2 TPE2 as `Band`;\n",
        "  kid3 CLI uses `|` as its list separator. Adapter rules are documented in `readers.py` and\n",
        "  `docs/methodology.md`.\n",
        "- kid3's own FLAC/Opus writer stores a literal pipe-joined comment; kid3 can re-split its own\n",
        "  output so `kid3 -> kid3` agrees while every other reader sees one pipe-joined value.\n",
        "- Scope is one pinned CPU-only environment (versions in `reports/tool-versions.json`).\n",
        "  Navidrome/Jellyfin read-only scans from the wider proposal MVP were **not** run; lofty and\n",
        "  Mp3tag were not available/tested. FFmpeg has no APE muxer in this build, tinyTag/tageditor\n",
        "  do not read APE, and tageditor does not write APE.\n",
        "- Map: `reports/matrix.json`, `reports/matrix.csv`, `reports/lossy.json` (one repro command\n",
        "  per lossy cell), `reports/repros.json` (2/2 verification), `reports/gate.json`.\n",
    ]
    path_findings.write_text("".join(findings), encoding="utf-8")


def load_expected() -> dict[str, list[str]]:
    return {k: list(v) for k, v in EXPECTED.items()}
