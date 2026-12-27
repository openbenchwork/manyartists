"""Command line interface for manyartists."""

from __future__ import annotations

import argparse
import json
import sys

from . import __version__
from .check import classify_pipeline, format_pipeline_result, load_pipeline_matrix
from .constants import FORMATS, READER_CAPABILITIES


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(
        prog="manyartists",
        description="Classify music tag pipelines using the recorded multi-value compatibility matrix.",
    )
    parser.add_argument("--version", action="version", version=f"manyartists {__version__}")
    sub = parser.add_subparsers(dest="command", required=True)
    check = sub.add_parser(
        "check",
        help="classify a writer-profile -> reader pipeline as compatible or lossy",
        description=(
            "Look up a (writer profile, format, reader) pipeline in the checked-in "
            "matrix. Exit 0 = compatible, exit 2 = lossy, exit 1 = unknown/error."
        ),
    )
    check.add_argument("--profile", required=True, help="writer profile id, e.g. mutagen-mp3-v24")
    check.add_argument("--format", required=True, choices=FORMATS, dest="format")
    check.add_argument(
        "--reader",
        required=True,
        choices=sorted(READER_CAPABILITIES),
        help="reader adapter id, e.g. ffprobe",
    )
    check.add_argument("--matrix", default=None, help="optional reports/matrix.json or packed pipeline matrix")
    check.add_argument("--json", action="store_true", help="emit machine-readable JSON")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if args.command == "check":
        try:
            matrix = load_pipeline_matrix(args.matrix)
            result = classify_pipeline(matrix, args.profile, args.format, args.reader)
        except (KeyError, FileNotFoundError, ValueError, json.JSONDecodeError) as exc:
            msg = str(exc).strip("'\"")
            if args.json:
                print(json.dumps({"error": msg}, ensure_ascii=False))
            else:
                print(f"error: {msg}", file=sys.stderr)
            return 1
        if args.json:
            print(json.dumps(result, ensure_ascii=False, sort_keys=True))
        else:
            print(format_pipeline_result(result))
        return int(result["exit_code"])
    parser.error("unknown command")
    return 1


if __name__ == "__main__":
    raise SystemExit(main())
