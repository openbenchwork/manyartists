import importlib.util
import json
import shutil
from pathlib import Path

from manyartists.runtime import project_root


def _load_gate_module():
    path = project_root() / "experiments" / "check_gate.py"
    spec = importlib.util.spec_from_file_location("manyartists_check_gate", path)
    module = importlib.util.module_from_spec(spec)
    assert spec.loader is not None
    spec.loader.exec_module(module)
    return module


def _copy_reports(tmp_path: Path) -> Path:
    dst = tmp_path / "reports"
    shutil.copytree(project_root() / "reports", dst)
    return dst


def test_checked_in_gate_passes():
    mod = _load_gate_module()
    result = mod.evaluate(project_root() / "reports", project_root() / "tests")
    assert result["gate_passed"] is True
    assert result["all_success_passed"] is True
    assert result["kill_triggered"] is False
    ids = [c["id"] for c in result["criteria"]]
    assert ids == ["S1", "S2", "S3", "S4"]
    assert all(c["passed"] for c in result["criteria"])


def test_checked_in_gate_json_is_fresh_and_schema():
    mod = _load_gate_module()
    result = mod.evaluate(project_root() / "reports", project_root() / "tests")
    gate = json.loads((project_root() / "reports" / "gate.json").read_text())
    assert gate == result
    for key in ("criteria", "kill_criteria", "all_success_passed", "kill_triggered", "gate_passed"):
        assert key in gate
    for c in gate["criteria"]:
        for key in ("id", "description", "threshold", "observed", "passed"):
            assert key in c
    for k in gate["kill_criteria"]:
        for key in ("id", "description", "observed", "triggered"):
            assert key in k


def test_s1_observed_counts_match_fixtures():
    mod = _load_gate_module()
    result = mod.evaluate(project_root() / "reports", project_root() / "tests")
    s1 = result["criteria"][0]
    fixtures = json.loads((project_root() / "reports" / "fixtures.json").read_text())
    expected_combos = len({(f["profile"], f["format"]) for f in fixtures["fixtures"]})
    assert s1["details"]["writer_format_combinations"] == expected_combos
    assert s1["details"]["writer_format_combinations"] >= 40
    assert s1["details"]["deterministic_all"] is True
    assert set(s1["details"]["formats_present"]) == {"mp3", "mp4", "flac", "opus", "ape"}


def test_s2_observed_tool_counts():
    mod = _load_gate_module()
    result = mod.evaluate(project_root() / "reports", project_root() / "tests")
    s2 = result["criteria"][1]
    assert s2["details"]["reads"] > 0
    assert s2["details"]["coverage_complete"] is True
    assert len(s2["details"]["writer_tools"]) >= 3
    assert len(s2["details"]["reader_tools"]) >= 3
    assert s2["details"]["missing_versions"] == []


def test_s3_lossy_cells_and_repro_counts():
    mod = _load_gate_module()
    result = mod.evaluate(project_root() / "reports", project_root() / "tests")
    s3 = result["criteria"][2]
    matrix = json.loads((project_root() / "reports" / "matrix.json").read_text())
    lossy = [c for c in matrix["cells"] if not c["agree"]]
    assert s3["details"]["lossy_cells"] == len(lossy)
    assert s3["details"]["verified_2of2"] == len(lossy)
    assert s3["details"]["repro_complete"] is True
    assert s3["details"]["lossy_cells"] >= 8
    assert len(s3["details"]["lossy_formats"]) >= 2
    assert len(s3["details"]["lossy_readers"]) >= 2


def test_s4_cli_classifications():
    mod = _load_gate_module()
    result = mod.evaluate(project_root() / "reports", project_root() / "tests")
    s4 = result["criteria"][3]
    assert s4["details"]["lossy_classified"] != "none"
    assert s4["details"]["compatible_classified"] != "none"
    assert s4["details"]["test_functions"] >= 1
    assert s4["passed"] is True


def test_kill_k1_triggers_when_90_percent_agree(tmp_path: Path):
    mod = _load_gate_module()
    reports = _copy_reports(tmp_path)
    matrix_path = reports / "matrix.json"
    matrix = json.loads(matrix_path.read_text())
    for c in matrix["cells"]:
        c["agree"] = True
        c["observed"] = list(c["expected"])
        c["loss_mode"] = "agree"
    matrix_path.write_text(json.dumps(matrix))
    result = mod.evaluate(reports, project_root() / "tests")
    k1 = next(k for k in result["kill_criteria"] if k["id"] == "K1")
    assert k1["triggered"] is True
    assert result["kill_triggered"] is True
    assert result["gate_passed"] is False


def test_kill_k1_triggers_when_under_8_lossy(tmp_path: Path):
    mod = _load_gate_module()
    reports = _copy_reports(tmp_path)
    matrix_path = reports / "matrix.json"
    matrix = json.loads(matrix_path.read_text())
    lossy_seen = 0
    for c in matrix["cells"]:
        if not c["agree"]:
            lossy_seen += 1
            if lossy_seen > 5:
                c["agree"] = True
                c["observed"] = list(c["expected"])
                c["loss_mode"] = "agree"
    matrix_path.write_text(json.dumps(matrix))
    result = mod.evaluate(reports, project_root() / "tests")
    k1 = next(k for k in result["kill_criteria"] if k["id"] == "K1")
    assert k1["triggered"] is True
    assert result["gate_passed"] is False


def test_kill_k2_triggers_with_fewer_than_two_formats(tmp_path: Path):
    mod = _load_gate_module()
    reports = _copy_reports(tmp_path)
    matrix_path = reports / "matrix.json"
    matrix = json.loads(matrix_path.read_text())
    matrix["fixtures"] = [f for f in matrix["fixtures"] if f["format"] == "mp3"]
    matrix["reads"] = [r for r in matrix["reads"] if r["format"] == "mp3"]
    matrix_path.write_text(json.dumps(matrix))
    result = mod.evaluate(reports, project_root() / "tests")
    k2 = next(k for k in result["kill_criteria"] if k["id"] == "K2")
    assert k2["triggered"] is True
    assert result["gate_passed"] is False


def test_s3_fails_if_repro_missing(tmp_path: Path):
    mod = _load_gate_module()
    reports = _copy_reports(tmp_path)
    repros_path = reports / "repros.json"
    repros = json.loads(repros_path.read_text())
    first_key = next(iter(repros["cells"]))
    del repros["cells"][first_key]
    repros_path.write_text(json.dumps(repros))
    result = mod.evaluate(reports, project_root() / "tests")
    s3 = result["criteria"][2]
    assert s3["passed"] is False
    assert result["gate_passed"] is False
