"""Runtime tool discovery, subprocess helpers and live version probes."""

from __future__ import annotations

import hashlib
import importlib.metadata
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path
from typing import Any

from .constants import FORMATS, READER_TOOLS, TOOL_PINS


def project_root() -> Path:
    """Return the repository root (works from source checkout / editable install)."""
    env = os.environ.get("MANYARTISTS_ROOT")
    if env:
        return Path(env).resolve()
    return Path(__file__).resolve().parents[2]


def runtime_dir() -> Path:
    env = os.environ.get("MANYARTISTS_RUNTIME")
    if env:
        return Path(env).resolve()
    return project_root() / ".runtime"


def reports_dir() -> Path:
    env = os.environ.get("MANYARTISTS_REPORTS")
    if env:
        return Path(env).resolve()
    return project_root() / "reports"


def _bin_dirs() -> list[Path]:
    rt = runtime_dir()
    return [
        rt / "bin",
        rt / "ffmpeg",
        rt / "tageditor",
        rt / "root" / "usr" / "bin",
    ]


def _lib_dirs() -> list[Path]:
    rt = runtime_dir()
    return [
        rt / "root" / "usr" / "lib" / "kid3",
        rt / "root" / "usr" / "lib" / "x86_64-linux-gnu",
        rt / "root" / "usr" / "lib",
        rt / "taglib" / "lib",
        rt / "taglib" / "lib64",
    ]


def tool_env() -> dict[str, str]:
    """Environment with local runtime binaries and shared libraries on the path."""
    env = dict(os.environ)
    bins = [str(p) for p in _bin_dirs() if p.is_dir()]
    if env.get("PATH"):
        bins.append(env["PATH"])
    env["PATH"] = os.pathsep.join(bins)
    libs = [str(p) for p in _lib_dirs() if p.is_dir()]
    if env.get("LD_LIBRARY_PATH"):
        libs.append(env["LD_LIBRARY_PATH"])
    if libs:
        env["LD_LIBRARY_PATH"] = os.pathsep.join(libs)
    env.setdefault("LC_ALL", "C.UTF-8")
    env.setdefault("LANG", "C.UTF-8")
    return env


def find_bin(name: str) -> str | None:
    for d in _bin_dirs():
        p = d / name
        if p.is_file() and os.access(p, os.X_OK):
            return str(p)
    special = runtime_dir() / name
    if special.is_file() and os.access(special, os.X_OK):
        return str(special)
    return shutil.which(name, path=tool_env().get("PATH"))


def require_bin(name: str) -> str:
    path = find_bin(name)
    if not path:
        raise RuntimeError(f"required tool {name!r} not found; run scripts/setup-runtime.sh first")
    return path


def sha256_file(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 16), b""):
            h.update(chunk)
    return h.hexdigest()


def run(
    cmd: list[str],
    *,
    check: bool = True,
    timeout: int = 120,
    text: bool = True,
    env: dict[str, str] | None = None,
) -> subprocess.CompletedProcess:
    """Run a command capturing output; raise with stderr when check=True fails."""
    proc = subprocess.run(
        cmd,
        capture_output=True,
        timeout=timeout,
        text=text,
        env=env if env is not None else tool_env(),
    )
    if check and proc.returncode != 0:
        out = proc.stdout if isinstance(proc.stdout, str) else proc.stdout.decode("utf-8", "replace")
        err = proc.stderr if isinstance(proc.stderr, str) else proc.stderr.decode("utf-8", "replace")
        raise RuntimeError(f"command failed ({proc.returncode}): {' '.join(cmd)}\nstdout: {out}\nstderr: {err}")
    return proc


def exiftool_cmd() -> list[str]:
    script = runtime_dir() / "exiftool" / "exiftool"
    if script.is_file():
        return ["perl", str(script)]
    exe = find_bin("exiftool")
    if exe:
        return [exe]
    raise RuntimeError("exiftool not found; run scripts/setup-runtime.sh")


def eyed3_cmd() -> list[str]:
    script = Path(sys.executable).parent / "eyeD3"
    if script.is_file():
        return [str(script)]
    exe = find_bin("eyeD3")
    if exe:
        return [exe]
    raise RuntimeError("eyeD3 not found; install project dependencies")


def taglib_cmd() -> list[str]:
    return [require_bin("taglib_cli")]


def _first_line(text: str) -> str:
    for line in text.splitlines():
        if line.strip():
            return line.strip()
    return ""


def _match(pattern: str, text: str, default: str = "") -> str:
    m = re.search(pattern, text)
    return m.group(1) if m else default


def _probe_cmd(cmd: list[str], pattern: str, default: str = "") -> tuple[str, str]:
    try:
        proc = run(cmd, check=False, timeout=30)
        raw = (proc.stdout or "") + "\n" + (proc.stderr or "")
    except Exception as exc:  # pragma: no cover - diagnostic path
        return "unavailable", f"error: {exc}"
    return (_match(pattern, raw) or _first_line(raw) or default or "unknown"), raw.strip()


def collect_tool_versions() -> dict[str, Any]:
    """Probe every writer/reader tool version live (no hardcoded report values)."""
    tools: dict[str, dict[str, Any]] = {}

    def add(name: str, version: str, source: str, binary: str | None = None, raw: str = "") -> None:
        entry: dict[str, Any] = {
            "version": version.strip() or "unknown",
            "version_source": source,
            "pin": TOOL_PINS.get(name),
        }
        if binary:
            try:
                entry["sha256"] = sha256_file(Path(binary))
            except OSError:
                pass
            display = binary
            try:
                display = str(Path(binary).resolve().relative_to(project_root()))
            except ValueError:
                pass
            entry["binary"] = display
        if raw:
            entry["raw"] = raw.replace(str(project_root()), ".")[:500]
        tools[name] = entry

    # Python libraries
    for dist, probe in (("mutagen", "mutagen"), ("tinytag", "tinytag"), ("eyeD3", "eyeD3")):
        try:
            ver = importlib.metadata.version(dist)
        except importlib.metadata.PackageNotFoundError:
            ver = "missing"
        add(probe, ver, "importlib.metadata")
    try:
        import mutagen

        tools["mutagen"]["raw"] = f"mutagen.version_string={mutagen.version_string}"
    except Exception:
        pass

    # FFmpeg / ffprobe static binaries
    for name in ("ffmpeg", "ffprobe"):
        exe = find_bin(name)
        if not exe:
            add(name, "missing", "binary -version")
            continue
        ver, raw = _probe_cmd([exe, "-version"], r"version\s+(\S+)")
        add(name, ver, "binary -version", exe, raw.splitlines()[0] if raw else "")

    # ExifTool (Perl script)
    try:
        et = exiftool_cmd()
        ver, raw = _probe_cmd(et + ["-ver"], r"(\d+\.\d+)")
        script = runtime_dir() / "exiftool" / "exiftool"
        add("exiftool", ver, "perl exiftool -ver", str(script) if script.is_file() else None, raw)
    except Exception as exc:
        add("exiftool", "missing", f"error: {exc}")

    # Monkey's Audio mac (built from pinned SDK)
    mac = find_bin("mac")
    if mac:
        try:
            proc = run([mac], check=False, timeout=30)
            raw = (proc.stdout or "") + "\n" + (proc.stderr or "")
            ver = _match(r"\(v\s*([0-9.]+)\)", raw) or _match(r"v\s*([0-9.]+)", raw)
            add("monkeys-audio-mac", ver or "unknown", "binary banner", mac, raw.strip()[:300])
        except Exception as exc:
            add("monkeys-audio-mac", "missing", f"error: {exc}")
    else:
        add("monkeys-audio-mac", "missing", "binary banner")

    # TagLib CLI (reports compile-time TagLib version)
    tl = find_bin("taglib_cli")
    if tl:
        ver, raw = _probe_cmd([tl, "version"], r"(\d+\.\d+(?:\.\d+)?)")
        add("taglib", ver, "taglib_cli version (TagLib compile-time)", tl, raw)
    else:
        add("taglib", "missing", "taglib_cli version")

    # Apt-provided CLI tools
    cli_probes = {
        "kid3-cli": ([require_bin("kid3-cli"), "--help"], r"kid3-cli\s+(\S+)"),
        "mediainfo": ([require_bin("mediainfo"), "--Version"], r"v(\d+\.\d+)"),
        "flac": ([require_bin("flac"), "--version"], r"flac\s+(\S+)"),
        "metaflac": ([require_bin("metaflac"), "--version"], r"metaflac\s+(\S+)"),
        "opusenc": ([require_bin("opusenc"), "--version"], r"opus-tools\s+(\S+)"),
        "opustags": ([require_bin("opustags"), "--help"], r"version\s+(\S+)"),
        "id3v2": ([require_bin("id3v2"), "--version"], r"id3v2\s+(\S+)"),
    }
    for name, (cmd, pattern) in cli_probes.items():
        try:
            ver, raw = _probe_cmd(cmd, pattern)
            add(name, ver, " ".join(Path(c).name for c in cmd), cmd[0], raw.splitlines()[0] if raw else "")
        except Exception as exc:
            add(name, "missing", f"error: {exc}")

    # tageditor
    te = find_bin("tageditor")
    if te:
        ver, raw = _probe_cmd([te, "--help"], r"version\s+(\S+)")
        add("tageditor", ver, "tageditor --help", te, raw.splitlines()[0] if raw else "")
    else:
        add("tageditor", "missing", "tageditor --help")

    # AtomicParsley prints no version number; use the installed package pin or
    # sha256-addressed setup metadata.
    ap = find_bin("AtomicParsley")
    if ap:
        pins_file = runtime_dir() / "pins.json"
        ver = "unknown"
        source = "binary (no --version output)"
        if pins_file.is_file():
            try:
                pins = json.loads(pins_file.read_text())
                if pins.get("atomicparsley"):
                    ver = str(pins["atomicparsley"])
                    source = "setup pins.json (pinned Ubuntu package)"
            except Exception:
                pass
        if ver == "unknown" and TOOL_PINS.get("atomicparsley"):
            ver = str(TOOL_PINS["atomicparsley"])
            source = "pinned package metadata (binary prints no version)"
        add("atomicparsley", ver, source, ap)
    else:
        add("atomicparsley", "missing", "binary")

    return {
        "tools": tools,
        "formats": list(FORMATS),
        "reader_tools": READER_TOOLS,
        "note": "Versions probed live from installed binaries/libraries at report generation time.",
    }
