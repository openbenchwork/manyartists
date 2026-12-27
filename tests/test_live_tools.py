import subprocess
import sys
from pathlib import Path

import pytest

from manyartists.constants import EXPECTED, TOOL_PINS
from manyartists.fixtures import build_fixture_from_silence
from manyartists.matrix import classify_loss_mode
from manyartists.readers import run_reader
from manyartists.runtime import collect_tool_versions, project_root, tool_env


def _build(profile: str, tmp_path: Path) -> Path:
    base = tmp_path / profile
    out, _info = build_fixture_from_silence(profile, base / "fixture", base / "build")
    return out


@pytest.mark.live
def test_live_tool_versions_pinned():
    tv = collect_tool_versions()
    tools = tv["tools"]
    required = [
        "mutagen",
        "tinytag",
        "eyeD3",
        "ffmpeg",
        "ffprobe",
        "exiftool",
        "monkeys-audio-mac",
        "taglib",
        "kid3-cli",
        "mediainfo",
        "flac",
        "metaflac",
        "opusenc",
        "opustags",
        "id3v2",
        "tageditor",
        "atomicparsley",
    ]
    for name in required:
        assert name in tools, f"missing tool probe: {name}"
        version = tools[name]["version"]
        assert version and version not in ("missing", "unknown", "unavailable"), (name, version)
    exact = {
        "mutagen": "1.48.1",
        "tinytag": "2.3.4",
        "eyeD3": "0.9.11",
        "exiftool": "13.71",
        "monkeys-audio-mac": "13.73",
        "taglib": "2.2.1",
        "tageditor": "3.9.12",
    }
    for name, ver in exact.items():
        assert tools[name]["version"] == ver
    assert tools["ffmpeg"]["version"].startswith("7.0.2")
    assert tools["ffprobe"]["version"].startswith("7.0.2")
    assert TOOL_PINS["mutagen"] == "1.48.1"


@pytest.mark.live
def test_live_mutagen_roundtrip_all_formats(tmp_path: Path):
    for profile in ("mutagen-mp3-v24", "mutagen-mp4", "mutagen-flac", "mutagen-opus", "mutagen-ape"):
        path = _build(profile, tmp_path)
        res = run_reader("mutagen", path, profile.split("-")[1])
        assert res["error"] is None
        assert res["values"] == EXPECTED, (profile, res["values"])


@pytest.mark.live
def test_live_mutagen_id3v23_downgrade_is_joined(tmp_path: Path):
    path = _build("mutagen-mp3-v23", tmp_path)
    res = run_reader("mutagen", path, "mp3")
    assert res["values"]["artist"] == ["Alpha Artist/Beta Artist"]
    assert classify_loss_mode(EXPECTED["artist"], res["values"]["artist"]) == "joined"


@pytest.mark.live
def test_live_ffprobe_loses_id3v24_second_artist(tmp_path: Path):
    path = _build("mutagen-mp3-v24", tmp_path)
    res = run_reader("ffprobe", path, "mp3")
    assert res["values"]["artist"] == ["Alpha Artist"]
    assert res["values"]["album_artist"] == ["Alpha Album"]
    assert res["values"]["genre"] == ["Rock"]
    assert classify_loss_mode(EXPECTED["artist"], res["values"]["artist"]) == "first_only"


@pytest.mark.live
def test_live_clean_checkout_repro_command_twice():
    root = project_root()
    cmd = [
        sys.executable,
        "experiments/repro.py",
        "--cell-id",
        "mutagen-mp3-v24--mp3--artist--ffprobe",
        "--quiet",
    ]
    for _ in range(2):
        proc = subprocess.run(cmd, cwd=root, env=tool_env(), capture_output=True, text=True, timeout=120)
        assert proc.returncode == 0, proc.stderr + proc.stdout
        assert "loss_reproduced=True" in proc.stdout
        assert "observed=['Alpha Artist']" in proc.stdout


@pytest.mark.live
def test_live_taglib_mp4_layout_difference(tmp_path: Path):
    mut = _build("mutagen-mp4", tmp_path)
    te = _build("tageditor-mp4", tmp_path)
    res_mut = run_reader("taglib", mut, "mp4")
    res_te = run_reader("taglib", te, "mp4")
    assert res_mut["values"]["artist"] == ["Alpha Artist", "Beta Artist"]
    assert res_te["values"]["artist"] == ["Alpha Artist"]
    assert classify_loss_mode(EXPECTED["artist"], res_te["values"]["artist"]) == "first_only"


@pytest.mark.live
def test_live_reader_adapters_on_mutagen_flac(tmp_path: Path):
    path = _build("mutagen-flac", tmp_path)
    expected = EXPECTED
    for reader in ("mutagen", "exiftool", "taglib", "tinytag", "tageditor"):
        res = run_reader(reader, path, "flac")
        assert res["error"] is None
        assert res["values"] == expected, (reader, res["values"])
    ff = run_reader("ffprobe", path, "flac")
    assert ff["values"]["artist"] == ["Alpha Artist;Beta Artist"]
    assert classify_loss_mode(expected["artist"], ff["values"]["artist"]) == "joined"
    mi = run_reader("mediainfo", path, "flac")
    assert mi["values"]["artist"] == ["Alpha Artist / Beta Artist"]
    kid = run_reader("kid3", path, "flac")
    assert kid["values"]["artist"] == ["Alpha Artist"]


@pytest.mark.live
def test_live_kid3_pipe_write_quirk(tmp_path: Path):
    path = _build("kid3-flac", tmp_path)
    taglib_res = run_reader("taglib", path, "flac")
    mut_res = run_reader("mutagen", path, "flac")
    kid_res = run_reader("kid3", path, "flac")
    assert taglib_res["values"]["artist"] == ["Alpha Artist|Beta Artist"]
    assert mut_res["values"]["artist"] == ["Alpha Artist|Beta Artist"]
    assert kid_res["values"]["artist"] == ["Alpha Artist", "Beta Artist"]


@pytest.mark.live
def test_live_apev2_mp3_reader_differences(tmp_path: Path):
    path = _build("mutagen-mp3-apev2", tmp_path)
    assert run_reader("mutagen", path, "mp3")["values"]["artist"] == EXPECTED["artist"]
    assert run_reader("taglib", path, "mp3")["values"]["artist"] == EXPECTED["artist"]
    assert run_reader("kid3", path, "mp3")["values"]["artist"] == EXPECTED["artist"]
    assert run_reader("ffprobe", path, "mp3")["values"]["artist"] == []
    assert run_reader("tageditor", path, "mp3")["values"]["artist"] == []
    assert run_reader("exiftool", path, "mp3")["values"]["artist"] == ["Alpha ArtistBeta Artist"]


@pytest.mark.live
def test_live_deterministic_fixture_hashes(tmp_path: Path):
    for profile in ("mutagen-opus", "tageditor-mp4", "atomicparsley-mp4"):
        hashes = []
        for idx in (1, 2):
            base = tmp_path / profile / str(idx)
            _out, info = build_fixture_from_silence(profile, base / "fixture", base / "build")
            hashes.append(info["sha256"])
        assert hashes[0] == hashes[1], profile
