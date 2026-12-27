#!/usr/bin/env python3
"""Clean-checkout repro for a single lossy writer->reader cell.

Rebuilds the fixture from generated digital silence under ignored .runtime/,
runs the pinned writer and reader, and reports the read-back values.

Exit codes: 0 = lossy disagreement reproduced; 1 = cell agreed (not reproduced);
2 = invalid cell / execution error.
"""

from __future__ import annotations

import argparse
import json
import shutil

from manyartists.constants import EXPECTED, FIELDS, FORMATS
from manyartists.fixtures import PROFILE_BY_ID, build_fixture_from_silence
from manyartists.matrix import classify_loss_mode
from manyartists.readers import reader_supports, run_reader
from manyartists.runtime import reports_dir, runtime_dir


def parse_cell_id(cell_id: str) -> tuple[str, str, str, str]:
    parts = cell_id.split("--")
    if len(parts) != 4:
        raise ValueError("cell id must have form <profile>--<format>--<field>--<reader>")
    profile, fmt, field, reader = parts
    if profile not in PROFILE_BY_ID:
        raise ValueError(f"unknown writer profile: {profile}")
    if fmt not in FORMATS or PROFILE_BY_ID[profile].format != fmt:
        raise ValueError(f"format {fmt!r} does not match profile {profile!r}")
    if field not in FIELDS:
        raise ValueError(f"unknown field: {field}")
    if not reader_supports(reader, fmt):
        raise ValueError(f"reader {reader!r} does not support format {fmt!r}")
    return profile, fmt, field, reader


def run_repro(cell_id: str) -> tuple[int, dict]:
    profile, fmt, field, reader = parse_cell_id(cell_id)
    work = runtime_dir() / "repro-cells" / cell_id
    if work.exists():
        shutil.rmtree(work)
    out, info = build_fixture_from_silence(profile, work / "fixture", work / "_build")
    res = run_reader(reader, out, fmt)
    observed = res["values"].get(field, [])
    expected = list(EXPECTED[field])
    agrees = observed == expected
    result = {
        "cell_id": cell_id,
        "profile": profile,
        "writer_tool": PROFILE_BY_ID[profile].tool,
        "format": fmt,
        "field": field,
        "reader": reader,
        "expected": expected,
        "observed": observed,
        "agrees": agrees,
        "loss_reproduced": not agrees,
        "loss_mode": classify_loss_mode(expected, observed),
        "reader_error": res["error"],
        "fixture_sha256": info["sha256"],
        "fixture_size": info["size"],
        "fixture_built_from": "generated digital silence (Python wave all-zero PCM)",
    }
    # Attach the checked-in matrix observation when available (for cross-check).
    lossy_file = reports_dir() / "lossy.json"
    if lossy_file.is_file():
        try:
            doc = json.loads(lossy_file.read_text(encoding="utf-8"))
            for cell in doc.get("cells", []):
                if cell.get("cell_id") == cell_id:
                    result["matrix_observed"] = cell.get("observed")
                    result["matches_matrix_observed"] = cell.get("observed") == observed
                    break
        except Exception:
            pass
    return (0 if not agrees else 1), result


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--cell-id", required=True, help="cell id: profile--format--field--reader")
    parser.add_argument("--quiet", action="store_true", help="print only verdict line")
    args = parser.parse_args(argv)
    try:
        code, result = run_repro(args.cell_id)
    except Exception as exc:
        print(json.dumps({"cell_id": args.cell_id, "error": f"{type(exc).__name__}: {exc}"}))
        return 2
    if args.quiet:
        print(
            f"{result['cell_id']}: observed={result['observed']!r} "
            f"expected={result['expected']!r} loss_reproduced={result['loss_reproduced']}"
        )
    else:
        print(json.dumps(result, ensure_ascii=False, indent=2, sort_keys=True))
    return code


if __name__ == "__main__":
    raise SystemExit(main())
