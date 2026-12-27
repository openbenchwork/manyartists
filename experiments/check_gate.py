#!/usr/bin/env python3
"""Evaluate pre-registered gate criteria from checked-in evidence.

Reads reports/*.json + tests/ and writes reports/gate.json. Never hardcodes
observed outcomes: every number is computed from the artifacts.
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from pathlib import Path
from typing import Any

from manyartists.constants import FORMATS, READER_CAPABILITIES
from manyartists.runtime import project_root, reports_dir


def _load(path: Path) -> Any:
    if not path.is_file():
        raise FileNotFoundError(f"required evidence file missing: {path}")
    return json.loads(path.read_text(encoding="utf-8"))


def _tool_version(tools: dict[str, Any], tool: str) -> str:
    for key in (tool, tool.lower()):
        if key in tools:
            return str(tools[key].get("version", ""))
    # Try case-insensitive match
    low = tool.lower()
    for key, val in tools.items():
        if key.lower() == low:
            return str(val.get("version", ""))
    return ""


def _count_tests(tests_dir: Path) -> int:
    count = 0
    if not tests_dir.is_dir():
        return 0
    for path in sorted(tests_dir.glob("test_*.py")):
        text = path.read_text(encoding="utf-8")
        count += len(re.findall(r"^\s*def\s+test_\w+\s*\(", text, flags=re.MULTILINE))
    return count


def evaluate(reports: Path, tests_dir: Path | None = None) -> dict[str, Any]:
    if tests_dir is None:
        tests_dir = project_root() / "tests"

    fixtures_doc = _load(reports / "fixtures.json")
    versions_doc = _load(reports / "tool-versions.json")
    matrix = _load(reports / "matrix.json")
    lossy_doc = _load(reports / "lossy.json")
    repros_doc = _load(reports / "repros.json")
    cli_doc = _load(reports / "cli-checks.json")

    fixtures = fixtures_doc.get("fixtures", [])
    tools = versions_doc.get("tools", {})
    reads = matrix.get("reads", [])
    cells = matrix.get("cells", [])

    # ---------------- S1 ----------------
    combos = sorted({(f["profile"], f["format"]) for f in fixtures})
    formats_present = sorted({f["format"] for f in fixtures})
    deterministic = (
        bool(fixtures)
        and bool(fixtures_doc.get("deterministic_all"))
        and all(bool(f.get("deterministic")) for f in fixtures)
    )
    silence = fixtures_doc.get("silence", {})
    silence_derived = bool(silence.get("wav_sha256")) and all(bool(f.get("silence_derived")) for f in fixtures)
    s1_passed = len(combos) >= 40 and set(formats_present) == set(FORMATS) and deterministic and silence_derived
    s1 = {
        "id": "S1",
        "description": (
            "Deterministic silent audio fixtures across MP3, MP4, FLAC, Opus, APE with "
            "multi-value artist/album-artist/genre tags across >=40 writer/format combinations"
        ),
        "threshold": (
            ">=40 writer/format combinations; all 5 containers; generated from silence; byte-identical regeneration"
        ),
        "observed": (
            f"{len(combos)} writer/format combinations; formats={','.join(formats_present)}; "
            f"deterministic={deterministic}; silence_derived={silence_derived}"
        ),
        "passed": bool(s1_passed),
        "details": {
            "writer_format_combinations": len(combos),
            "formats_present": formats_present,
            "deterministic_all": deterministic,
            "silence_derived_all": silence_derived,
            "silence_wav_sha256": silence.get("wav_sha256"),
        },
    }

    # ---------------- S2 ----------------
    writer_tools = sorted({f["writer_tool"] for f in fixtures})
    reader_tools = sorted({r["reader_tool"] for r in reads})
    missing_versions = sorted(
        t
        for t in set(writer_tools) | set(reader_tools)
        if not _tool_version(tools, t) or _tool_version(tools, t) in ("missing", "unknown", "unavailable")
    )
    expected_read_ids = set()
    for f in fixtures:
        fmt = f["format"]
        for reader, supported in READER_CAPABILITIES.items():
            if fmt in supported:
                expected_read_ids.add(f"{f['profile']}--{fmt}--{reader}")
    actual_read_ids = {r["read_id"] for r in reads}
    coverage_complete = expected_read_ids == actual_read_ids and bool(expected_read_ids)
    reads_by_id = {r["read_id"]: r for r in reads}
    cells_ok = True
    for r in reads:
        fields_seen = {c["field"] for c in cells if c.get("read_id") == r["read_id"]}
        if fields_seen != {"artist", "album_artist", "genre"}:
            cells_ok = False
        if not isinstance(r.get("values"), dict) or not isinstance(r.get("raw"), str):
            cells_ok = False
    for c in cells:
        if c.get("read_id") not in reads_by_id or not isinstance(c.get("observed"), list):
            cells_ok = False
    s2_passed = (
        len(writer_tools) >= 3
        and len(reader_tools) >= 3
        and not missing_versions
        and coverage_complete
        and cells_ok
        and bool(cells)
    )
    s2 = {
        "id": "S2",
        "description": (
            "Runs >=3 real writer/tagger tools and >=3 real reader tools pinned; records read-back values per cell"
        ),
        "threshold": (
            ">=3 real writer tools, >=3 real reader tools, versions recorded, every "
            "fixture x supported-reader read has 3 fields and raw output"
        ),
        "observed": (
            f"{len(writer_tools)} writer tools, {len(reader_tools)} reader tools; "
            f"versions_recorded={not missing_versions}; reads={len(reads)} "
            f"expected_reads={len(expected_read_ids)} coverage={coverage_complete}; cells={len(cells)}"
        ),
        "passed": bool(s2_passed),
        "details": {
            "writer_tools": writer_tools,
            "reader_tools": reader_tools,
            "missing_versions": missing_versions,
            "reads": len(reads),
            "expected_reads": len(expected_read_ids),
            "coverage_complete": coverage_complete,
            "cells": len(cells),
            "cells_ok": cells_ok,
        },
    }

    # ---------------- S3 ----------------
    lossy_cells = [c for c in cells if not c.get("agree")]
    lossy_ids = {c["cell_id"] for c in lossy_cells}
    lossy_formats = sorted({c["format"] for c in lossy_cells})
    lossy_readers = sorted({c["reader"] for c in lossy_cells})
    lossy_file_cells = lossy_doc.get("cells", [])
    lossy_file_by_id = {c["cell_id"]: c for c in lossy_file_cells}
    repro_cells = repros_doc.get("cells", {})
    verified_ids = set()
    for cid in lossy_ids:
        entry = repro_cells.get(cid)
        if not entry:
            continue
        runs = entry.get("runs", [])
        matrix_cell = next((c for c in lossy_cells if c["cell_id"] == cid), None)
        ok = (
            entry.get("reproduced_2of2") is True
            and len(runs) == 2
            and all(run.get("observed") == matrix_cell["observed"] and run.get("agrees") is False for run in runs)
            and bool(entry.get("repro_command"))
        )
        if ok:
            verified_ids.add(cid)
    repro_commands_ok = all(bool(lossy_file_by_id.get(cid, {}).get("repro_command")) for cid in lossy_ids)
    repro_complete = lossy_ids == verified_ids and lossy_ids == set(lossy_file_by_id) and repro_commands_ok
    s3_passed = len(lossy_cells) >= 8 and len(lossy_formats) >= 2 and len(lossy_readers) >= 2 and repro_complete
    s3 = {
        "id": "S3",
        "description": (
            "Finds >=8 lossy writer->reader cells spanning >=2 formats and >=2 reader tools; "
            "each disagreement has a clean-checkout repro command and repeats 2/2"
        ),
        "threshold": ">=8 lossy cells, >=2 formats, >=2 readers; every lossy cell has repro command verified 2/2",
        "observed": (
            f"{len(lossy_cells)} lossy cells across {len(lossy_formats)} formats "
            f"({','.join(lossy_formats)}) and {len(lossy_readers)} readers "
            f"({','.join(lossy_readers)}); verified_2of2={len(verified_ids)}/{len(lossy_cells)}; "
            f"repro_complete={repro_complete}"
        ),
        "passed": bool(s3_passed),
        "details": {
            "lossy_cells": len(lossy_cells),
            "lossy_formats": lossy_formats,
            "lossy_readers": lossy_readers,
            "verified_2of2": len(verified_ids),
            "lossy_file_matches_matrix": lossy_ids == set(lossy_file_by_id),
            "repro_commands_present": repro_commands_ok,
            "repro_complete": repro_complete,
        },
    }

    # ---------------- S4 ----------------
    checks = cli_doc.get("checks", [])
    lossy_cli = [
        c
        for c in checks
        if c.get("expected_verdict") == "lossy" and c.get("observed_verdict") == "lossy" and c.get("returncode") == 2
    ]
    compat_cli = [
        c
        for c in checks
        if c.get("expected_verdict") == "compatible"
        and c.get("observed_verdict") == "compatible"
        and c.get("returncode") == 0
    ]
    required_files = [
        "matrix.json",
        "matrix.csv",
        "findings.md",
        "summary.md",
        "fixtures.json",
        "lossy.json",
        "repros.json",
        "cli-checks.json",
        "tool-versions.json",
    ]
    present_files = [name for name in required_files if (reports / name).is_file()]
    test_count = _count_tests(tests_dir)
    s4_passed = bool(lossy_cli) and bool(compat_cli) and len(present_files) == len(required_files) and test_count >= 1
    lossy_desc = (
        ", ".join(f"{c['profile']}/{c['format']}->{c['reader']} rc={c['returncode']}" for c in lossy_cli) or "none"
    )
    compat_desc = (
        ", ".join(f"{c['profile']}/{c['format']}->{c['reader']} rc={c['returncode']}" for c in compat_cli) or "none"
    )
    s4 = {
        "id": "S4",
        "description": (
            "`manyartists check` CLI classifies >=1 known lossy pipeline and >=1 compatible "
            "pipeline; checked-in matrix/report + tests"
        ),
        "threshold": (
            ">=1 lossy pipeline classified (exit 2), >=1 compatible pipeline classified "
            "(exit 0), matrix/report files + tests present"
        ),
        "observed": (
            f"lossy=[{lossy_desc}]; compatible=[{compat_desc}]; "
            f"report_files={len(present_files)}/{len(required_files)}; tests={test_count}"
        ),
        "passed": bool(s4_passed),
        "details": {
            "lossy_classified": lossy_desc,
            "compatible_classified": compat_desc,
            "report_files_present": present_files,
            "test_functions": test_count,
        },
    }

    criteria = [s1, s2, s3, s4]

    # ---------------- Kill criteria ----------------
    total_cells = len(cells)
    agreed_cells = sum(1 for c in cells if c.get("agree"))
    agree_fraction = (agreed_cells / total_cells) if total_cells else 0.0
    lossy_count = total_cells - agreed_cells
    k1_triggered = (agree_fraction >= 0.90) or (lossy_count < 8)
    k1 = {
        "id": "K1",
        "description": ">=90% of cells agree and/or <8 lossy cells found",
        "observed": (f"agreement={agree_fraction:.4f} ({agreed_cells}/{total_cells}); lossy_cells={lossy_count}"),
        "triggered": bool(k1_triggered),
    }

    runnable_formats = []
    for fmt in FORMATS:
        writer_ok = any(f["format"] == fmt for f in fixtures) and any(
            _tool_version(tools, f["writer_tool"]) not in ("", "missing", "unknown", "unavailable")
            for f in fixtures
            if f["format"] == fmt
        )
        reader_ok = any(r["format"] == fmt and not r.get("error") for r in reads)
        if writer_ok and reader_ok:
            runnable_formats.append(fmt)
    k2_triggered = len(runnable_formats) < 2
    k2 = {
        "id": "K2",
        "description": "Fewer than 2 formats have runnable real readers/writers",
        "observed": f"{len(runnable_formats)}/5 formats runnable: {','.join(runnable_formats)}",
        "triggered": bool(k2_triggered),
    }
    kill_criteria = [k1, k2]

    all_success = all(c["passed"] for c in criteria)
    kill_triggered = any(k["triggered"] for k in kill_criteria)
    return {
        "project": "manyartists",
        "gate_version": "v0.1.0",
        "criteria": criteria,
        "kill_criteria": kill_criteria,
        "all_success_passed": bool(all_success),
        "kill_triggered": bool(kill_triggered),
        "gate_passed": bool(all_success and not kill_triggered),
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--verify-fresh",
        action="store_true",
        help="recompute and compare against checked-in reports/gate.json (no rewrite)",
    )
    parser.add_argument("--reports", default=None, help="reports directory (default: ./reports)")
    parser.add_argument("--tests", default=None, help="tests directory (default: ./tests)")
    args = parser.parse_args(argv)
    reports = Path(args.reports).resolve() if args.reports else reports_dir()
    tests = Path(args.tests).resolve() if args.tests else project_root() / "tests"
    result = evaluate(reports, tests)
    gate_path = reports / "gate.json"
    if args.verify_fresh:
        if not gate_path.is_file():
            print(f"gate.json missing: {gate_path}", file=sys.stderr)
            return 1
        existing = json.loads(gate_path.read_text(encoding="utf-8"))
        if existing != result:
            print("gate.json is stale: recomputed evaluation differs from checked-in file", file=sys.stderr)
            return 1
        if not result["gate_passed"]:
            print(
                "gate.json matches but gate_passed is false: "
                + "; ".join(f"{c['id']}={c['passed']}" for c in result["criteria"]),
                file=sys.stderr,
            )
            return 1
        print("gate.json fresh; gate_passed=true")
        return 0
    gate_path.write_text(json.dumps(result, indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    for c in result["criteria"]:
        print(f"{c['id']}: passed={c['passed']} observed={c['observed']}")
    for k in result["kill_criteria"]:
        print(f"{k['id']}: triggered={k['triggered']} observed={k['observed']}")
    print(f"gate_passed={result['gate_passed']} (wrote {gate_path})")
    return 0 if result["gate_passed"] else 2


if __name__ == "__main__":
    raise SystemExit(main())
