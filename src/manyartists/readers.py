"""Real reader/tagger adapters. Each returns normalized per-field lists + raw output."""

from __future__ import annotations

import json
import re
from pathlib import Path
from typing import Any

from mutagen.apev2 import APENoHeaderError, APEv2
from mutagen.flac import FLAC
from mutagen.id3 import ID3, ID3NoHeaderError
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus

from .constants import FIELDS, READER_CAPABILITIES
from .runtime import exiftool_cmd, require_bin, run, taglib_cmd

ANSI_RE = re.compile(r"\x1b\[[0-9;]*m")


def _norm_key(key: str) -> str:
    return re.sub(r"[\s\-]+", "_", key.strip()).upper()


def _ape_values(ape: APEv2) -> dict[str, list[str]]:
    out = {field: [] for field in FIELDS}
    for key, value in ape.items():
        norm = _norm_key(key).replace("_", "")
        if norm == "ARTIST":
            field = "artist"
        elif norm == "ALBUMARTIST":
            field = "album_artist"
        elif norm == "GENRE":
            field = "genre"
        else:
            continue
        try:
            items = [str(x) for x in list(value)]
        except Exception:
            items = [str(value)]
        out[field].extend(items)
    return out


def _read_mutagen(path: Path, fmt: str) -> tuple[dict[str, list[str]], dict[str, Any]]:
    values = {f: [] for f in FIELDS}
    raw: dict[str, Any] = {}
    if fmt == "mp3":
        id3_vals = {f: [] for f in FIELDS}
        try:
            tag = ID3(str(path))
            raw["id3"] = {k: v.text for k, v in tag.items() if hasattr(v, "text")}
            for frame_id, field in (("TPE1", "artist"), ("TPE2", "album_artist"), ("TCON", "genre")):
                for frame in tag.getall(frame_id):
                    id3_vals[field].extend(str(x) for x in frame.text)
        except (ID3NoHeaderError, Exception) as exc:  # pragma: no cover - diagnostic
            raw["id3_error"] = f"{type(exc).__name__}: {exc}"
        ape_vals = {f: [] for f in FIELDS}
        try:
            ape = APEv2(str(path))
            raw["apev2"] = {k: [str(x) for x in list(v)] for k, v in ape.items()}
            ape_vals = _ape_values(ape)
        except (APENoHeaderError, Exception) as exc:  # pragma: no cover - diagnostic
            raw["apev2_error"] = f"{type(exc).__name__}: {exc}"
        for field in FIELDS:
            values[field] = id3_vals[field] if id3_vals[field] else ape_vals[field]
    elif fmt == "mp4":
        tag = MP4(str(path))
        raw = {k: list(v) for k, v in (tag.tags or {}).items()}
        for key, field in (("\xa9ART", "artist"), ("aART", "album_artist"), ("\xa9gen", "genre")):
            vals = raw.get(key, [])
            values[field] = [str(x) for x in vals] if isinstance(vals, list) else [str(vals)]
    elif fmt in ("flac", "opus"):
        tag = FLAC(str(path)) if fmt == "flac" else OggOpus(str(path))
        raw = {k: list(v) for k, v in (tag.tags or {}).items()}
        for key, vals in raw.items():
            norm = _norm_key(key).replace("_", "")
            if norm == "ARTIST":
                values["artist"].extend(str(x) for x in vals)
            elif norm == "ALBUMARTIST":
                values["album_artist"].extend(str(x) for x in vals)
            elif norm == "GENRE":
                values["genre"].extend(str(x) for x in vals)
    elif fmt == "ape":
        ape = APEv2(str(path))
        raw = {k: [str(x) for x in list(v)] for k, v in ape.items()}
        values = _ape_values(ape)
    else:
        raise ValueError(f"unsupported format {fmt}")
    return values, raw


def read_mutagen(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    values, raw = _read_mutagen(path, fmt)
    return values, json.dumps(raw, ensure_ascii=False, sort_keys=True)


def read_ffprobe(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    ffprobe = require_bin("ffprobe")
    proc = run(
        [
            ffprobe,
            "-v",
            "error",
            "-print_format",
            "json",
            "-show_format",
            "-show_streams",
            str(path),
        ],
        check=False,
    )
    raw = proc.stdout or ""
    values = {f: [] for f in FIELDS}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return values, raw + "\n" + (proc.stderr or "")
    tag_sources = []
    if isinstance(data.get("format"), dict):
        tag_sources.append(data["format"].get("tags") or {})
    for stream in data.get("streams", []) or []:
        tag_sources.append(stream.get("tags") or {})
    for tags in tag_sources:
        for key, val in tags.items():
            norm = _norm_key(key)
            if norm == "ARTIST":
                field = "artist"
            elif norm in ("ALBUM_ARTIST", "ALBUMARTIST"):
                field = "album_artist"
            elif norm == "GENRE":
                field = "genre"
            else:
                continue
            if isinstance(val, list):
                values[field].extend(str(x) for x in val)
            else:
                values[field].append(str(val))
    return values, raw


EXIFTOOL_LINE_RE = re.compile(
    r"^\[[^\]]*\]\s+(Artist|AlbumArtist|Album\s+Artist|Band|Genre)\s*:\s?(.*)$",
    re.IGNORECASE,
)


def read_exiftool(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    proc = run(
        exiftool_cmd()
        + [
            "-G1",
            "-a",
            "-s",
            "-sep",
            "@@SEP@@",
            "-Artist",
            "-AlbumArtist",
            "-Band",
            "-Genre",
            str(path),
        ],
        check=False,
    )
    raw = (proc.stdout or "") + (("\nSTDERR:\n" + proc.stderr) if proc.stderr else "")
    values = {f: [] for f in FIELDS}
    for line in (proc.stdout or "").splitlines():
        m = EXIFTOOL_LINE_RE.match(line)
        if not m:
            continue
        label = re.sub(r"\s+", "", m.group(1).lower())
        # ExifTool exposes ID3v2 TPE2 (album artist in most players) as "Band".
        field = {
            "artist": "artist",
            "albumartist": "album_artist",
            "band": "album_artist",
            "genre": "genre",
        }.get(label)
        if not field:
            continue
        value = m.group(2)
        parts = value.split("@@SEP@@")
        for part in parts:
            if part != "" or len(parts) == 1:
                values[field].append(part)
    return values, raw


def read_taglib(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    proc = run(taglib_cmd() + ["read", str(path)], check=False)
    raw = proc.stdout or ""
    values = {f: [] for f in FIELDS}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return values, raw + "\n" + (proc.stderr or "")
    for field in FIELDS:
        vals = data.get(field, [])
        values[field] = [str(x) for x in vals] if isinstance(vals, list) else [str(vals)]
    return values, raw


KID3_COMMANDS = {
    "artist": "get artist",
    "album_artist": 'get "album artist"',
    "genre": "get genre",
}


def _kid3_get(kid3: str, path: Path, field: str, tag: str | None = None) -> str:
    cmd = [kid3]
    if tag is not None:
        cmd += ["-c", f"tag {tag}"]
    cmd += ["-c", KID3_COMMANDS[field], str(path)]
    proc = run(cmd, check=False)
    return (proc.stdout or "").rstrip("\r\n")


def read_kid3(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    kid3 = require_bin("kid3-cli")
    values = {f: [] for f in FIELDS}
    raw_parts: list[str] = []
    for field in FIELDS:
        out = _kid3_get(kid3, path, field)
        raw_parts.append(f"{field}: {out!r}")
        if out:
            values[field] = out.split("|")
    # On MP3, kid3's default tag selection is ID3v2; if that has no values,
    # fall back to the APEv2 tag (tag 3) that kid3 also reads/writes.
    if fmt == "mp3" and not any(values.values()):
        for field in FIELDS:
            out = _kid3_get(kid3, path, field, tag="3")
            raw_parts.append(f"apev2_{field}: {out!r}")
            if out:
                values[field] = out.split("|")
    return values, "\n".join(raw_parts)


def read_tinytag(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    from tinytag import TinyTag

    values = {f: [] for f in FIELDS}
    try:
        tag = TinyTag.get(str(path))
        data = tag.as_dict()
    except Exception as exc:
        return values, json.dumps({"error": f"{type(exc).__name__}: {exc}"})
    mapping = {"artist": "artist", "album_artist": "albumartist", "genre": "genre"}
    for field, key in mapping.items():
        val = data.get(key)
        if val is None:
            continue
        if isinstance(val, list):
            values[field] = [str(x) for x in val]
        else:
            values[field] = [str(val)]
    return values, json.dumps(data, ensure_ascii=False, sort_keys=True)


def read_mediainfo(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    mediainfo = require_bin("mediainfo")
    proc = run([mediainfo, "--Output=JSON", str(path)], check=False)
    raw = proc.stdout or ""
    values = {f: [] for f in FIELDS}
    try:
        data = json.loads(raw)
    except json.JSONDecodeError:
        return values, raw + "\n" + (proc.stderr or "")
    media = data.get("media", {}) if isinstance(data, dict) else {}
    tracks = media.get("track", []) if isinstance(media, dict) else []
    if isinstance(tracks, dict):
        tracks = [tracks]
    for track in tracks:
        if not isinstance(track, dict):
            continue
        for key, val in track.items():
            if key in ("Performer", "Artist"):
                field = "artist"
            elif key in ("Album_Performer", "Album/Performer", "AlbumPerformer"):
                field = "album_artist"
            elif key == "Genre":
                field = "genre"
            else:
                continue
            if isinstance(val, list):
                values[field].extend(str(x) for x in val)
            elif val is not None:
                values[field].append(str(val))
    return values, raw


TAGEDITOR_LINE_RE = re.compile(r"^\s+(Artist|Album artist|Genre)\s{2,}(.*)$")


def read_tageditor(path: Path, fmt: str) -> tuple[dict[str, list[str]], str]:
    tageditor = require_bin("tageditor")
    proc = run(
        [tageditor, "get", "-n", "artist", "albumartist", "genre", "-f", str(path)],
        check=False,
    )
    raw = ANSI_RE.sub("", proc.stdout or "")
    values = {f: [] for f in FIELDS}
    for line in raw.splitlines():
        m = TAGEDITOR_LINE_RE.match(line)
        if not m:
            continue
        label = m.group(1)
        val = m.group(2).strip()
        if not val or val == "none":
            continue
        field = {"Artist": "artist", "Album artist": "album_artist", "Genre": "genre"}[label]
        values[field].append(val)
    return values, raw


READER_FUNCS = {
    "mutagen": read_mutagen,
    "ffprobe": read_ffprobe,
    "exiftool": read_exiftool,
    "taglib": read_taglib,
    "kid3": read_kid3,
    "tinytag": read_tinytag,
    "mediainfo": read_mediainfo,
    "tageditor": read_tageditor,
}


def reader_supports(reader: str, fmt: str) -> bool:
    return fmt in READER_CAPABILITIES.get(reader, [])


def run_reader(reader: str, path: Path, fmt: str) -> dict[str, Any]:
    """Execute one reader and return values + raw tool output (never raises for tool errors)."""
    func = READER_FUNCS[reader]
    try:
        values, raw = func(path, fmt)
        error = None
    except Exception as exc:  # tool failure is recorded as a read error, not hidden
        values = {f: [] for f in FIELDS}
        raw = f"reader error: {type(exc).__name__}: {exc}"
        error = f"{type(exc).__name__}: {exc}"
    normalized = {f: [str(x) for x in values.get(f, [])] for f in FIELDS}
    return {"values": normalized, "raw": raw, "error": error}
