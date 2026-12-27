#!/usr/bin/env python3
"""Generate fixtures from silence, run the real-tool matrix, verify repros, emit reports."""

from __future__ import annotations

import argparse
import concurrent.futures
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path
from typing import Any

from manyartists.constants import (
    READER_CAPABILITIES,
    READER_TOOLS,
    SILENCE_SPEC,
)
from manyartists.fixtures import (
    build_fixture_from_silence,
    generate_all,
)
from manyartists.matrix import (
    build_cells,
    build_pipeline_matrix,
    build_reads,
    summarize,
    write_matrix_csv,
    write_summary_files,
)
from manyartists.readers import run_reader
from manyartists.runtime import (
    collect_tool_versions,
    project_root,
    reports_dir,
    runtime_dir,
    sha256_file,
    tool_env,
)


def _dump_json(path: Path, obj: Any) -> None:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(obj, indent=2, ensure_ascii=False, sort_keys=False) + "\n", encoding="utf-8")


def _safe_name(key: str) -> str:
    return key.replace("|", "__").replace("/", "_")


def _verify_pipeline(key: tuple[str, str, str]) -> tuple[tuple[str, str, str], list[dict[str, Any]]]:
    profile, fmt, reader = key
    rt = runtime_dir()
    slug = _safe_name("|".join(key))
    runs: list[dict[str, Any]] = []
    for idx in (1, 2):
        work = rt / "repro-runs" / slug / f"run{idx}"
        if work.exists():
            shutil.rmtree(work)
        out, info = build_fixture_from_silence(profile, work / "fixture", work / "_build")
        res = run_reader(reader, out, fmt)
        runs.append(
            {
                "values": res["values"],
                "error": res["error"],
                "fixture_sha256": info["sha256"],
                "fixture_size": info["size"],
            }
        )
    return key, runs


def run_repros(lossy_cells: list[dict[str, Any]], workers: int) -> dict[str, Any]:
    groups: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    for cell in lossy_cells:
        key = (cell["profile"], cell["format"], cell["reader"])
        groups.setdefault(key, []).append(cell)
    results: dict[tuple[str, str, str], list[dict[str, Any]]] = {}
    done = 0
    with concurrent.futures.ThreadPoolExecutor(max_workers=workers) as pool:
        futures = [pool.submit(_verify_pipeline, key) for key in sorted(groups)]
        for fut in concurrent.futures.as_completed(futures):
            key, runs = fut.result()
            results[key] = runs
            done += 1
            if done % 25 == 0 or done == len(futures):
                print(f"  repro pipelines {done}/{len(futures)}", flush=True)

    repro_cells: dict[str, Any] = {}
    verified = 0
    fixtures_identical = 0
    for cell in lossy_cells:
        key = (cell["profile"], cell["format"], cell["reader"])
        runs = results[key]
        field = cell["field"]
        run_records = []
        reproduced_runs = 0
        for run in runs:
            observed = run["values"].get(field, [])
            agrees = observed == cell["expected"]
            reproduced = (observed == cell["observed"]) and not agrees
            if reproduced:
                reproduced_runs += 1
            run_records.append(
                {
                    "observed": observed,
                    "agrees": agrees,
                    "matches_matrix": observed == cell["observed"],
                    "reader_error": run["error"],
                    "fixture_sha256": run["fixture_sha256"],
                }
            )
        reproduced_2of2 = reproduced_runs == 2
        if reproduced_2of2:
            verified += 1
        if runs[0]["fixture_sha256"] == runs[1]["fixture_sha256"]:
            fixtures_identical += 1
        repro_cells[cell["cell_id"]] = {
            "cell_id": cell["cell_id"],
            "profile": cell["profile"],
            "format": cell["format"],
            "field": field,
            "reader": cell["reader"],
            "expected": cell["expected"],
            "matrix_observed": cell["observed"],
            "loss_mode": cell["loss_mode"],
            "runs": run_records,
            "reproduced_2of2": reproduced_2of2,
            "repro_command": f"uv run python experiments/repro.py --cell-id {cell['cell_id']}",
        }
    return {
        "total_lossy_cells": len(lossy_cells),
        "verified_lossy_cells": verified,
        "all_lossy_cells_reproduced_2of2": verified == len(lossy_cells) and bool(lossy_cells),
        "distinct_lossy_pipelines": len(groups),
        "clean_fixture_runs_per_cell": 2,
        "fixture_hashes_identical_across_2_runs": fixtures_identical,
        "repro_binary_fixture_outputs": "temp fixtures under ignored .runtime/repro-runs/",
        "cells": repro_cells,
    }


def _run_cli_check(profile: str, fmt: str, reader: str) -> dict[str, Any]:
    cmd = [
        sys.executable,
        "-m",
        "manyartists.cli",
        "check",
        "--profile",
        profile,
        "--format",
        fmt,
        "--reader",
        reader,
        "--json",
    ]
    proc = subprocess.run(cmd, cwd=project_root(), env=tool_env(), capture_output=True, text=True, timeout=60)
    try:
        payload = json.loads(proc.stdout)
    except json.JSONDecodeError:
        payload = {"error": proc.stdout + proc.stderr}
    display_cmd = " ".join(["python" if i == 0 else part for i, part in enumerate(cmd)])
    return {
        "profile": profile,
        "format": fmt,
        "reader": reader,
        "command": display_cmd,
        "returncode": proc.returncode,
        "observed_verdict": payload.get("verdict"),
        "result": payload,
    }


def run_cli_checks(pipelines: dict[str, Any]) -> dict[str, Any]:
    lossy_candidates = [
        ("mutagen-mp3-v24", "mp3", "ffprobe"),
        ("mutagen-mp4", "mp4", "ffprobe"),
        ("taglib-mp3-v23", "mp3", "exiftool"),
        ("kid3-flac", "flac", "mutagen"),
        ("ffmpeg-mp3-id3v24", "mp3", "mutagen"),
    ]
    compat_candidates = [
        ("mutagen-flac", "flac", "mutagen"),
        ("mutagen-mp4", "mp4", "taglib"),
        ("taglib-flac", "flac", "taglib"),
        ("tageditor-flac", "flac", "taglib"),
        ("mutagen-opus", "opus", "mutagen"),
        ("taglib-mp4", "mp4", "mutagen"),
    ]
    chosen: list[tuple[str, str, str, str]] = []
    for expected, candidates in (("lossy", lossy_candidates), ("compatible", compat_candidates)):
        for profile, fmt, reader in candidates:
            key = f"{profile}|{fmt}|{reader}"
            if key in pipelines and pipelines[key]["verdict"] == expected:
                chosen.append((expected, profile, fmt, reader))
                break
    checks = []
    for expected, profile, fmt, reader in chosen:
        rec = _run_cli_check(profile, fmt, reader)
        rec["expected_verdict"] = expected
        rec["classified_correctly"] = rec["observed_verdict"] == expected and rec["returncode"] == (
            2 if expected == "lossy" else 0
        )
        checks.append(rec)
    lossy_ok = any(c["expected_verdict"] == "lossy" and c["classified_correctly"] for c in checks)
    compat_ok = any(c["expected_verdict"] == "compatible" and c["classified_correctly"] for c in checks)
    return {
        "known_lossy_classified": lossy_ok,
        "known_compatible_classified": compat_ok,
        "checks": checks,
    }


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--workers",
        type=int,
        default=min(8, os.cpu_count() or 4),
        help="parallel workers for 2/2 repro verification",
    )
    parser.add_argument(
        "--skip-repros",
        action="store_true",
        help="skip 2/2 repro verification (debug only; gate will fail freshness/completeness)",
    )
    args = parser.parse_args(argv)
    t0 = time.time()
    root = project_root()
    rt = runtime_dir()
    reports = reports_dir()
    reports.mkdir(parents=True, exist_ok=True)
    (rt / "work").mkdir(parents=True, exist_ok=True)

    print("1/7 probing real tool versions", flush=True)
    tool_versions = collect_tool_versions()
    _dump_json(reports / "tool-versions.json", tool_versions)

    print("2/7 generating deterministic silent fixtures twice", flush=True)
    run1 = rt / "work" / "run1"
    run2 = rt / "work" / "run2"
    for d in (run1, run2):
        if d.exists():
            shutil.rmtree(d)
    manifest1 = generate_all(run1)
    manifest2 = generate_all(run2)
    second = {(r["profile"], r["format"]): r for r in manifest2}
    fixtures: list[dict[str, Any]] = []
    for row in manifest1:
        other = second[(row["profile"], row["format"])]
        item = dict(row)
        item["sha256_run1"] = row["sha256"]
        item["sha256_run2"] = other["sha256"]
        item["size_run1"] = row["size"]
        item["size_run2"] = other["size"]
        item["deterministic"] = row["sha256"] == other["sha256"] and row["size"] == other["size"]
        item["path"] = f".runtime/work/run1/{row['filename']}"
        fixtures.append(item)
    silence_wav = run1 / "_bases" / "silence_mp3.wav"
    fixtures_doc = {
        "silence": {
            **SILENCE_SPEC,
            "generated_from": "Python stdlib wave module writing all-zero PCM frames",
            "wav_sha256": sha256_file(silence_wav),
            "wav_bytes": silence_wav.stat().st_size,
        },
        "writer_format_combinations": len({(f["profile"], f["format"]) for f in fixtures}),
        "formats_present": sorted({f["format"] for f in fixtures}),
        "deterministic_all": all(f["deterministic"] for f in fixtures),
        "determinism_note": (
            "Two independent full generations from generated silence; digests compared. "
            "Container normalizations: Ogg serial fixed to 1 with CRC re-computation; "
            "MP4 mvhd/tkhd/mdhd timestamps zeroed. Tag payloads/audio are untouched."
        ),
        "fixtures": fixtures,
    }
    _dump_json(reports / "fixtures.json", fixtures_doc)
    print(
        f"  generated {len(fixtures)} fixtures, deterministic={fixtures_doc['deterministic_all']}",
        flush=True,
    )

    print("3/7 running real readers over all fixtures", flush=True)
    reads = build_reads(fixtures, run1)
    cells = build_cells(reads)
    summary = summarize(cells, reads, fixtures)
    matrix = {
        "summary": summary,
        "reader_capabilities": READER_CAPABILITIES,
        "reader_tools": READER_TOOLS,
        "fixtures": fixtures,
        "reads": reads,
        "cells": cells,
    }
    _dump_json(reports / "matrix.json", matrix)
    write_matrix_csv(cells, reports / "matrix.csv")
    print(
        f"  {summary['total_cells']} cells: {summary['agreed_cells']} agree, "
        f"{summary['lossy_cells']} lossy ({summary['agree_fraction']:.3f} agreement)",
        flush=True,
    )

    print("4/7 writing packaged pipeline matrix", flush=True)
    pipelines = build_pipeline_matrix(cells)
    packaged = {
        "version": "0.1.0",
        "source": "reports/matrix.json",
        "summary": summary,
        "pipelines": pipelines,
    }
    _dump_json(root / "src" / "manyartists" / "data" / "pipeline_matrix.json", packaged)

    print("5/7 listing lossy cells with clean-checkout repro commands", flush=True)
    lossy_cells = [c for c in cells if not c["agree"]]
    lossy_cells.sort(key=lambda c: c["cell_id"])
    lossy_doc = {
        "total_lossy_cells": len(lossy_cells),
        "formats": sorted({c["format"] for c in lossy_cells}),
        "readers": sorted({c["reader"] for c in lossy_cells}),
        "cells": [
            {
                "cell_id": c["cell_id"],
                "profile": c["profile"],
                "writer_tool": c["writer_tool"],
                "format": c["format"],
                "field": c["field"],
                "reader": c["reader"],
                "reader_tool": c["reader_tool"],
                "expected": c["expected"],
                "observed": c["observed"],
                "loss_mode": c["loss_mode"],
                "repro_command": f"uv run python experiments/repro.py --cell-id {c['cell_id']}",
            }
            for c in lossy_cells
        ],
    }
    _dump_json(reports / "lossy.json", lossy_doc)

    print("6/7 executing 2/2 clean-fixture repros for every lossy cell", flush=True)
    if args.skip_repros:
        repros_doc = {
            "total_lossy_cells": len(lossy_cells),
            "verified_lossy_cells": 0,
            "all_lossy_cells_reproduced_2of2": False,
            "skipped": True,
            "cells": {},
        }
    else:
        t_repro = time.time()
        repros_doc = run_repros(lossy_cells, max(1, args.workers))
        print(
            f"  verified {repros_doc['verified_lossy_cells']}/{repros_doc['total_lossy_cells']} "
            f"lossy cells 2/2 in {time.time() - t_repro:.1f}s",
            flush=True,
        )
    _dump_json(reports / "repros.json", repros_doc)

    print("7/7 running check CLI on known lossy and compatible pipelines", flush=True)
    cli_checks = run_cli_checks(pipelines)
    _dump_json(reports / "cli-checks.json", cli_checks)

    write_summary_files(matrix, repros_doc, reports / "summary.md", reports / "findings.md")
    print(
        f"done in {time.time() - t0:.1f}s; reports written to {reports}",
        flush=True,
    )
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
