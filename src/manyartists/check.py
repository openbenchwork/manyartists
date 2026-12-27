"""Pipeline classification backed by the checked-in compatibility matrix."""

from __future__ import annotations

import json
from importlib import resources
from pathlib import Path
from typing import Any

from .constants import FORMATS


def default_matrix_path() -> Path | None:
    """Locate the packaged pipeline matrix (generated from reports/matrix.json)."""
    try:
        ref = resources.files("manyartists.data").joinpath("pipeline_matrix.json")
        if ref.is_file():
            with resources.as_file(ref) as p:
                # Copy path is valid only inside context; read immediately instead.
                return Path(str(p)) if Path(str(p)).is_file() else None
    except Exception:
        return None
    return None


def load_pipeline_matrix(matrix_path: Path | str | None = None) -> dict[str, Any]:
    """Load pipeline map from a packaged/report matrix file or explicit path."""
    if matrix_path is not None:
        p = Path(matrix_path)
        data = json.loads(p.read_text(encoding="utf-8"))
        if "pipelines" in data:
            return data
        # Allow passing reports/matrix.json directly.
        if "cells" in data:
            from .matrix import build_pipeline_matrix

            return {
                "pipelines": build_pipeline_matrix(data["cells"]),
                "source": str(p),
            }
        raise ValueError(f"unrecognized matrix file: {p}")
    ref = resources.files("manyartists.data").joinpath("pipeline_matrix.json")
    if not ref.is_file():
        raise FileNotFoundError("packaged pipeline_matrix.json missing; run experiments/run_matrix.py")
    data = json.loads(ref.read_text(encoding="utf-8"))
    if "pipelines" not in data:
        raise ValueError("packaged pipeline_matrix.json has no 'pipelines' key")
    return data


def classify_pipeline(matrix: dict[str, Any], profile: str, fmt: str, reader: str) -> dict[str, Any]:
    if fmt not in FORMATS:
        raise KeyError(f"unknown format {fmt!r}; expected one of {', '.join(FORMATS)}")
    pipelines = matrix["pipelines"]
    key = f"{profile}|{fmt}|{reader}"
    if key not in pipelines:
        raise KeyError(f"pipeline not found in matrix: {key}")
    entry = dict(pipelines[key])
    entry["pipeline"] = key
    entry["matrix_source"] = matrix.get("source", "packaged")
    entry["exit_code"] = 0 if entry["verdict"] == "compatible" else 2
    return entry


def format_pipeline_result(result: dict[str, Any]) -> str:
    lines = [
        f"pipeline: {result['pipeline']}",
        f"verdict: {result['verdict']} (exit {result['exit_code']})",
        f"writer_tool: {result['writer_tool']}  reader_tool: {result['reader_tool']}",
    ]
    for field in ("artist", "album_artist", "genre"):
        info = result["fields"].get(field)
        if not info:
            continue
        lines.append(
            f"  {field}: {'agree' if info['agree'] else 'LOSSY'} "
            f"observed={info['observed']!r} expected={info['expected']!r} "
            f"mode={info['loss_mode']}"
        )
    if result["lossy_fields"]:
        lines.append("lossy_fields: " + ", ".join(result["lossy_fields"]))
    else:
        lines.append("lossy_fields: none")
    return "\n".join(lines)
