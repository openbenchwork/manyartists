import json
from pathlib import Path

from manyartists import cli
from manyartists.check import classify_pipeline, format_pipeline_result, load_pipeline_matrix
from manyartists.constants import EXPECTED
from manyartists.matrix import build_pipeline_matrix, summarize, write_matrix_csv
from manyartists.runtime import project_root


def _cell(profile, fmt, field, reader, observed, agree=None):
    expected = list(EXPECTED[field])
    if agree is None:
        agree = observed == expected
    return {
        "cell_id": f"{profile}--{fmt}--{field}--{reader}",
        "read_id": f"{profile}--{fmt}--{reader}",
        "profile": profile,
        "writer_tool": "mutagen",
        "format": fmt,
        "field": field,
        "reader": reader,
        "reader_tool": "ffprobe" if reader == "ffprobe" else "mutagen",
        "expected": expected,
        "observed": observed,
        "agree": agree,
        "loss_mode": "agree" if agree else "first_only",
        "reader_error": None,
    }


def _synthetic_cells():
    return [
        _cell("p1", "mp3", "artist", "mutagen", list(EXPECTED["artist"])),
        _cell("p1", "mp3", "album_artist", "mutagen", list(EXPECTED["album_artist"])),
        _cell("p1", "mp3", "genre", "mutagen", list(EXPECTED["genre"])),
        _cell("p1", "mp3", "artist", "ffprobe", [EXPECTED["artist"][0]]),
        _cell("p1", "mp3", "album_artist", "ffprobe", [EXPECTED["album_artist"][0]]),
        _cell("p1", "mp3", "genre", "ffprobe", [EXPECTED["genre"][0]]),
    ]


def test_build_pipeline_matrix_verdicts():
    cells = _synthetic_cells()
    pm = build_pipeline_matrix(cells)
    assert pm["p1|mp3|mutagen"]["verdict"] == "compatible"
    assert pm["p1|mp3|mutagen"]["lossy_fields"] == []
    assert pm["p1|mp3|ffprobe"]["verdict"] == "lossy"
    assert pm["p1|mp3|ffprobe"]["lossy_fields"] == ["album_artist", "artist", "genre"]


def test_summarize_counts():
    cells = _synthetic_cells()
    fixtures = [
        {"profile": "p1", "writer_tool": "mutagen", "format": "mp3"},
        {"profile": "p1", "writer_tool": "mutagen", "format": "flac"},
    ]
    reads = [
        {"read_id": "p1--mp3--mutagen", "reader_tool": "mutagen", "reader": "mutagen", "format": "mp3", "error": None},
        {"read_id": "p1--mp3--ffprobe", "reader_tool": "ffprobe", "reader": "ffprobe", "format": "mp3", "error": None},
    ]
    s = summarize(cells, reads, fixtures)
    assert s["total_cells"] == 6
    assert s["agreed_cells"] == 3
    assert s["lossy_cells"] == 3
    assert s["agree_fraction"] == 0.5
    assert s["writer_format_combinations"] == 2
    assert s["formats_with_lossy"] == ["mp3"]
    assert s["readers_with_lossy"] == ["ffprobe"]


def test_write_matrix_csv(tmp_path: Path):
    path = tmp_path / "matrix.csv"
    write_matrix_csv(_synthetic_cells(), path)
    text = path.read_text()
    assert text.splitlines()[0].startswith("cell_id,profile,writer_tool,format,field,reader")
    assert len(text.splitlines()) == 7
    assert "first_only" in text


def test_check_cli_compatible(tmp_path: Path, capsys):
    matrix = {"pipelines": build_pipeline_matrix(_synthetic_cells())}
    mpath = tmp_path / "m.json"
    mpath.write_text(json.dumps(matrix))
    rc = cli.main(
        ["check", "--profile", "p1", "--format", "mp3", "--reader", "mutagen", "--matrix", str(mpath), "--json"]
    )
    out = json.loads(capsys.readouterr().out)
    assert rc == 0
    assert out["verdict"] == "compatible"
    assert out["exit_code"] == 0


def test_check_cli_lossy(tmp_path: Path, capsys):
    matrix = {"pipelines": build_pipeline_matrix(_synthetic_cells())}
    mpath = tmp_path / "m.json"
    mpath.write_text(json.dumps(matrix))
    rc = cli.main(
        ["check", "--profile", "p1", "--format", "mp3", "--reader", "ffprobe", "--matrix", str(mpath), "--json"]
    )
    out = json.loads(capsys.readouterr().out)
    assert rc == 2
    assert out["verdict"] == "lossy"
    assert out["lossy_fields"] == ["album_artist", "artist", "genre"]
    assert out["exit_code"] == 2


def test_check_cli_human_output(tmp_path: Path, capsys):
    matrix = {"pipelines": build_pipeline_matrix(_synthetic_cells())}
    mpath = tmp_path / "m.json"
    mpath.write_text(json.dumps(matrix))
    rc = cli.main(["check", "--profile", "p1", "--format", "mp3", "--reader", "ffprobe", "--matrix", str(mpath)])
    out = capsys.readouterr().out
    assert rc == 2
    assert "verdict: lossy" in out
    assert "LOSSY" in out


def test_check_cli_unknown_pipeline(tmp_path: Path, capsys):
    matrix = {"pipelines": build_pipeline_matrix(_synthetic_cells())}
    mpath = tmp_path / "m.json"
    mpath.write_text(json.dumps(matrix))
    rc = cli.main(
        ["check", "--profile", "nope", "--format", "mp3", "--reader", "mutagen", "--matrix", str(mpath), "--json"]
    )
    out = json.loads(capsys.readouterr().out)
    assert rc == 1
    assert "not found" in out["error"]


def test_packaged_matrix_loads_and_has_both_verdicts():
    matrix = load_pipeline_matrix()
    verdicts = {p["verdict"] for p in matrix["pipelines"].values()}
    assert verdicts == {"compatible", "lossy"}
    assert "mutagen-mp3-v24|mp3|ffprobe" in matrix["pipelines"]


def test_report_matrix_can_be_loaded_for_cli():
    path = project_root() / "reports" / "matrix.json"
    matrix = load_pipeline_matrix(path)
    res = classify_pipeline(matrix, "mutagen-mp3-v24", "mp3", "ffprobe")
    assert res["verdict"] == "lossy"
    assert res["exit_code"] == 2
    assert "verdict: lossy" in format_pipeline_result(res)


def test_version_flag(capsys):
    try:
        cli.main(["--version"])
    except SystemExit as exc:
        assert exc.code == 0
    out = capsys.readouterr().out
    assert "manyartists" in out
