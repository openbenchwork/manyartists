"""Deterministic silent audio fixtures and pinned real-writer profiles."""

from __future__ import annotations

import shutil
import wave
from dataclasses import dataclass
from pathlib import Path

from mutagen.apev2 import APENoHeaderError, APEv2
from mutagen.flac import FLAC
from mutagen.id3 import ID3, TCON, TPE1, TPE2, ID3NoHeaderError
from mutagen.mp4 import MP4
from mutagen.oggopus import OggOpus

from .constants import EXPECTED, EXTENSIONS, FORMATS, SILENCE_SPEC
from .mp4fix import normalize_mp4_timestamps
from .oggfix import normalize_ogg_serial
from .runtime import (
    exiftool_cmd,
    eyed3_cmd,
    require_bin,
    run,
    sha256_file,
    taglib_cmd,
)

TAGLIB_MODE = {"v24": "v4", "v23": "v3"}


@dataclass(frozen=True)
class WriterProfile:
    id: str
    tool: str
    format: str
    description: str


def _p(pid: str, tool: str, fmt: str, desc: str) -> WriterProfile:
    return WriterProfile(pid, tool, fmt, desc)


PROFILES: list[WriterProfile] = [
    # mutagen 1.48.1
    _p("mutagen-mp3-v24", "mutagen", "mp3", "mutagen ID3v2.4 frames with two text values"),
    _p("mutagen-mp3-v23", "mutagen", "mp3", "mutagen saved as ID3v2.3 (tool downgrades to slash-joined text)"),
    _p("mutagen-mp3-apev2", "mutagen", "mp3", "mutagen APEv2 tag on MP3 (NUL-separated item values)"),
    _p("mutagen-mp4", "mutagen", "mp4", "mutagen MP4 iTunes atoms with two data values"),
    _p("mutagen-flac", "mutagen", "flac", "mutagen repeated Vorbis comments"),
    _p("mutagen-opus", "mutagen", "opus", "mutagen repeated Opus Vorbis comments"),
    _p("mutagen-ape", "mutagen", "ape", "mutagen APEv2 NUL-separated item values"),
    # TagLib 2.2.1
    _p("taglib-mp3-v24", "taglib", "mp3", "TagLib 2.2.1 ID3v2.4 multi-string TPE1/TPE2/TCON"),
    _p("taglib-mp3-v23", "taglib", "mp3", "TagLib 2.2.1 ID3v2.3 multi-string (NUL-separated in v2.3 frame)"),
    _p("taglib-mp4", "taglib", "mp4", "TagLib 2.2.1 MP4 multi-value items"),
    _p("taglib-flac", "taglib", "flac", "TagLib 2.2.1 XiphComment repeated fields"),
    _p("taglib-opus", "taglib", "opus", "TagLib 2.2.1 Opus XiphComment repeated fields"),
    _p("taglib-ape", "taglib", "ape", "TagLib 2.2.1 APE::Tag multi-value items"),
    # kid3-cli 3.9.7
    _p("kid3-mp3", "kid3-cli", "mp3", "kid3-cli '|' multi-value set on MP3 (ID3v2.4)"),
    _p("kid3-mp3-apev2", "kid3-cli", "mp3", "kid3-cli '|' multi-value set on MP3 APEv2 tag (tag 3)"),
    _p("kid3-mp4", "kid3-cli", "mp4", "kid3-cli '|' multi-value set on MP4"),
    _p("kid3-flac", "kid3-cli", "flac", "kid3-cli '|' multi-value set on FLAC (stored as literal pipe comment)"),
    _p("kid3-opus", "kid3-cli", "opus", "kid3-cli '|' multi-value set on Opus (stored as literal pipe comment)"),
    _p("kid3-ape", "kid3-cli", "ape", "kid3-cli '|' multi-value set on APE (NUL-separated)"),
    # FFmpeg 7.0.2
    _p("ffmpeg-mp3-id3v24", "ffmpeg", "mp3", "FFmpeg encode to MP3 ID3v2.4 with repeated -metadata artist=..."),
    _p("ffmpeg-mp3-id3v23", "ffmpeg", "mp3", "FFmpeg encode to MP3 ID3v2.3 with repeated -metadata artist=..."),
    _p("ffmpeg-mp3-apev2", "ffmpeg", "mp3", "FFmpeg remux base MP3 with -write_apetag 1 and repeated metadata"),
    _p("ffmpeg-mp4-itunes", "ffmpeg", "mp4", "FFmpeg encode to MP4 iTunes atoms with repeated metadata"),
    _p("ffmpeg-mp4-mdta", "ffmpeg", "mp4", "FFmpeg remux base M4A with -movflags use_metadata_tags"),
    _p("ffmpeg-flac", "ffmpeg", "flac", "FFmpeg encode to FLAC with repeated metadata"),
    _p("ffmpeg-opus", "ffmpeg", "opus", "FFmpeg encode to Opus with repeated metadata"),
    # tageditor 3.9.12
    _p("tageditor-mp3-v24", "tageditor", "mp3", "tageditor JS-API multi-value set on MP3 ID3v2.4"),
    _p("tageditor-mp3-v23", "tageditor", "mp3", "tageditor JS-API multi-value set on MP3 ID3v2.3"),
    _p("tageditor-mp4", "tageditor", "mp4", "tageditor JS-API multi-value set on MP4"),
    _p("tageditor-flac", "tageditor", "flac", "tageditor JS-API multi-value set on FLAC"),
    _p("tageditor-opus", "tageditor", "opus", "tageditor JS-API multi-value set on Opus"),
    # Other real writers
    _p("eyed3-mp3-v24", "eyeD3", "mp3", "eyeD3 ID3v2.4 with repeated -a/-b/-G flags (last wins)"),
    _p("eyed3-mp3-v23", "eyeD3", "mp3", "eyeD3 ID3v2.3 with repeated -a/-b/-G flags (last wins)"),
    _p("id3v2-mp3", "id3v2", "mp3", "id3v2 CLI with repeated -a / --TPE2 / --TCON flags (last wins)"),
    _p(
        "atomicparsley-mp4",
        "AtomicParsley",
        "mp4",
        "AtomicParsley with repeated --artist/--albumArtist/--genre (last wins)",
    ),
    _p("exiftool-mp4", "exiftool", "mp4", "ExifTool -sep '; ' joined Artist/AlbumArtist/Genre on MP4"),
    _p("metaflac-flac", "metaflac", "flac", "metaflac repeated --set-tag=ARTIST=... on FLAC"),
    _p("flac-flac", "flac", "flac", "flac encoder repeated --tag=ARTIST=... on FLAC"),
    _p("opusenc-opus", "opusenc", "opus", "opusenc repeated --comment ARTIST=... on Opus"),
    _p("opustags-opus", "opustags", "opus", "opustags repeated -a ARTIST=... on Opus"),
]

PROFILE_BY_ID = {p.id: p for p in PROFILES}


def write_silent_wav(path: Path) -> None:
    """Write deterministic 16-bit mono PCM silence using only the stdlib."""
    path.parent.mkdir(parents=True, exist_ok=True)
    sr = int(SILENCE_SPEC["sample_rate"])
    channels = int(SILENCE_SPEC["channels"])
    width = int(SILENCE_SPEC["sample_width_bytes"])
    frames = int(round(float(SILENCE_SPEC["seconds"]) * sr))
    with wave.open(str(path), "wb") as wav:
        wav.setnchannels(channels)
        wav.setsampwidth(width)
        wav.setframerate(sr)
        wav.writeframes(b"\x00" * (frames * channels * width))


def build_base_for_format(fmt: str, base_dir: Path) -> Path:
    """Build one silent base container from generated silence."""
    if fmt not in FORMATS:
        raise ValueError(f"unknown format {fmt}")
    base_dir.mkdir(parents=True, exist_ok=True)
    wav = base_dir / f"silence_{fmt}.wav"
    write_silent_wav(wav)
    out = base_dir / f"base{EXTENSIONS[fmt]}"
    if out.exists():
        out.unlink()
    if fmt == "mp3":
        ffmpeg = require_bin("ffmpeg")
        run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-fflags",
                "+bitexact",
                "-i",
                str(wav),
                "-c:a",
                "libmp3lame",
                "-b:a",
                "32k",
                "-map_metadata",
                "-1",
                "-id3v2_version",
                "0",
                "-write_id3v1",
                "0",
                str(out),
            ]
        )
    elif fmt == "mp4":
        ffmpeg = require_bin("ffmpeg")
        run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-fflags",
                "+bitexact",
                "-i",
                str(wav),
                "-c:a",
                "aac",
                "-b:a",
                "32k",
                "-map_metadata",
                "-1",
                str(out),
            ]
        )
    elif fmt == "flac":
        ffmpeg = require_bin("ffmpeg")
        run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-fflags",
                "+bitexact",
                "-i",
                str(wav),
                "-c:a",
                "flac",
                "-map_metadata",
                "-1",
                str(out),
            ]
        )
    elif fmt == "opus":
        ffmpeg = require_bin("ffmpeg")
        run(
            [
                ffmpeg,
                "-hide_banner",
                "-loglevel",
                "error",
                "-y",
                "-fflags",
                "+bitexact",
                "-i",
                str(wav),
                "-c:a",
                "libopus",
                "-b:a",
                "16k",
                "-map_metadata",
                "-1",
                str(out),
            ]
        )
        normalize_ogg_serial(out, 1)
    elif fmt == "ape":
        mac = require_bin("mac")
        run([mac, str(wav), str(out), "-c2000"], timeout=60)
    if not out.is_file() or out.stat().st_size == 0:
        raise RuntimeError(f"base generation failed for {fmt}: {out}")
    return out


def build_bases(base_dir: Path) -> dict[str, Path]:
    return {fmt: build_base_for_format(fmt, base_dir) for fmt in FORMATS}


def _copy_base(base_dir: Path, fmt: str, out_path: Path) -> Path:
    src = base_dir / f"base{EXTENSIONS[fmt]}"
    if not src.is_file():
        build_base_for_format(fmt, base_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    shutil.copyfile(src, out_path)
    return out_path


def _write_mutagen(profile: WriterProfile, out: Path, base_dir: Path, work_dir: Path) -> None:
    fmt = profile.format
    pid = profile.id
    _copy_base(base_dir, fmt, out)
    if pid in ("mutagen-mp3-v24", "mutagen-mp3-v23"):
        try:
            tag = ID3(out)
        except ID3NoHeaderError:
            tag = ID3()
        tag.add(TPE1(encoding=3, text=EXPECTED["artist"]))
        tag.add(TPE2(encoding=3, text=EXPECTED["album_artist"]))
        tag.add(TCON(encoding=3, text=EXPECTED["genre"]))
        tag.save(out, v2_version=4 if pid.endswith("v24") else 3)
    elif pid == "mutagen-mp3-apev2":
        try:
            tag = APEv2(out)
        except APENoHeaderError:
            tag = APEv2()
        tag["Artist"] = EXPECTED["artist"]
        tag["Album Artist"] = EXPECTED["album_artist"]
        tag["Genre"] = EXPECTED["genre"]
        tag.save(out)
    elif pid == "mutagen-mp4":
        tags = MP4(out)
        tags["\xa9ART"] = EXPECTED["artist"]
        tags["aART"] = EXPECTED["album_artist"]
        tags["\xa9gen"] = EXPECTED["genre"]
        tags.save()
    elif pid == "mutagen-flac":
        tags = FLAC(out)
        tags["artist"] = EXPECTED["artist"]
        tags["albumartist"] = EXPECTED["album_artist"]
        tags["genre"] = EXPECTED["genre"]
        tags.save()
    elif pid == "mutagen-opus":
        tags = OggOpus(out)
        tags["artist"] = EXPECTED["artist"]
        tags["albumartist"] = EXPECTED["album_artist"]
        tags["genre"] = EXPECTED["genre"]
        tags.save()
        normalize_ogg_serial(out, 1)
    elif pid == "mutagen-ape":
        try:
            tag = APEv2(out)
        except APENoHeaderError:
            tag = APEv2()
        tag["Artist"] = EXPECTED["artist"]
        tag["Album Artist"] = EXPECTED["album_artist"]
        tag["Genre"] = EXPECTED["genre"]
        tag.save(out)
    else:
        raise ValueError(f"unhandled mutagen profile {pid}")


def _write_taglib(profile: WriterProfile, out: Path, base_dir: Path, work_dir: Path) -> None:
    _copy_base(base_dir, profile.format, out)
    mode = "v3" if profile.id.endswith("-v23") else "v4"
    run(
        taglib_cmd()
        + [
            "write",
            mode,
            str(out),
            EXPECTED["artist"][0],
            EXPECTED["artist"][1],
            EXPECTED["album_artist"][0],
            EXPECTED["album_artist"][1],
            EXPECTED["genre"][0],
            EXPECTED["genre"][1],
        ]
    )
    if profile.format == "opus":
        normalize_ogg_serial(out, 1)


def _write_kid3(profile: WriterProfile, out: Path, base_dir: Path, work_dir: Path) -> None:
    _copy_base(base_dir, profile.format, out)
    kid3 = require_bin("kid3-cli")
    cmd = [kid3]
    if profile.id == "kid3-mp3-apev2":
        cmd += ["-c", "tag 3"]
    cmd += [
        "-c",
        'set artist "Alpha Artist|Beta Artist"',
        "-c",
        'set "album artist" "Alpha Album|Beta Album"',
        "-c",
        'set genre "Rock|Jazz"',
        "-c",
        "save",
        str(out),
    ]
    run(cmd)
    if profile.format == "opus":
        normalize_ogg_serial(out, 1)


def _ffmpeg_metadata_args() -> list[str]:
    args: list[str] = []
    for field, key in (("artist", "artist"), ("album_artist", "album_artist"), ("genre", "genre")):
        for val in EXPECTED[field]:
            args += ["-metadata", f"{key}={val}"]
    return args


def _write_ffmpeg(profile: WriterProfile, out: Path, base_dir: Path, work_dir: Path) -> None:
    ffmpeg = require_bin("ffmpeg")
    base = [ffmpeg, "-hide_banner", "-loglevel", "error", "-y", "-fflags", "+bitexact"]
    meta = _ffmpeg_metadata_args()
    pid = profile.id
    if pid == "ffmpeg-mp3-id3v24":
        run(
            base
            + [
                "-i",
                str(base_dir / "silence_mp3.wav"),
                "-c:a",
                "libmp3lame",
                "-b:a",
                "32k",
                "-id3v2_version",
                "4",
                *meta,
                str(out),
            ]
        )
    elif pid == "ffmpeg-mp3-id3v23":
        run(
            base
            + [
                "-i",
                str(base_dir / "silence_mp3.wav"),
                "-c:a",
                "libmp3lame",
                "-b:a",
                "32k",
                "-id3v2_version",
                "3",
                *meta,
                str(out),
            ]
        )
    elif pid == "ffmpeg-mp3-apev2":
        run(
            base
            + [
                "-i",
                str(base_dir / "base.mp3"),
                "-c",
                "copy",
                "-write_id3v2",
                "0",
                "-write_id3v1",
                "0",
                "-write_apetag",
                "1",
                *meta,
                str(out),
            ]
        )
    elif pid == "ffmpeg-mp4-itunes":
        run(base + ["-i", str(base_dir / "silence_mp4.wav"), "-c:a", "aac", "-b:a", "32k", *meta, str(out)])
    elif pid == "ffmpeg-mp4-mdta":
        run(base + ["-i", str(base_dir / "base.m4a"), "-c", "copy", "-movflags", "use_metadata_tags", *meta, str(out)])
    elif pid == "ffmpeg-flac":
        run(base + ["-i", str(base_dir / "silence_flac.wav"), "-c:a", "flac", *meta, str(out)])
    elif pid == "ffmpeg-opus":
        run(base + ["-i", str(base_dir / "silence_opus.wav"), "-c:a", "libopus", "-b:a", "16k", *meta, str(out)])
        normalize_ogg_serial(out, 1)
    else:
        raise ValueError(f"unhandled ffmpeg profile {pid}")


def _tageditor_script(work_dir: Path, pid: str) -> Path:
    script = work_dir / f"tageditor_{pid}.js"
    script.write_text(
        "export function main(file) {\n"
        "  for (const tag of file.tags) {\n"
        '    tag.fields.artist = ["Alpha Artist", "Beta Artist"];\n'
        '    tag.fields.albumArtist = ["Alpha Album", "Beta Album"];\n'
        '    tag.fields.genre = ["Rock", "Jazz"];\n'
        "  }\n"
        "  file.applyChanges();\n"
        "  return true;\n"
        "}\n",
        encoding="utf-8",
    )
    return script


def _write_tageditor(profile: WriterProfile, out: Path, base_dir: Path, work_dir: Path) -> None:
    _copy_base(base_dir, profile.format, out)
    tageditor = require_bin("tageditor")
    script = _tageditor_script(work_dir, profile.id)
    cmd = [tageditor, "set"]
    if profile.id == "tageditor-mp3-v23":
        cmd += ["--id3v2-version", "3"]
    cmd += ["--script", str(script), "-f", str(out)]
    run(cmd)
    if profile.format == "opus":
        normalize_ogg_serial(out, 1)


def _write_misc(profile: WriterProfile, out: Path, base_dir: Path, work_dir: Path) -> None:
    pid = profile.id
    fmt = profile.format
    if pid.startswith("eyed3-"):
        _copy_base(base_dir, fmt, out)
        ver = "v2.4" if pid.endswith("v24") else "v2.3"
        cmd = eyed3_cmd() + [f"--to-{ver}"]
        for val in EXPECTED["artist"]:
            cmd += ["-a", val]
        for val in EXPECTED["album_artist"]:
            cmd += ["-b", val]
        for val in EXPECTED["genre"]:
            cmd += ["-G", val]
        cmd.append(str(out))
        run(cmd)
    elif pid == "id3v2-mp3":
        _copy_base(base_dir, fmt, out)
        id3v2 = require_bin("id3v2")
        cmd = [id3v2]
        for val in EXPECTED["artist"]:
            cmd += ["-a", val]
        for val in EXPECTED["album_artist"]:
            cmd += ["--TPE2", val]
        for val in EXPECTED["genre"]:
            cmd += ["--TCON", val]
        cmd.append(str(out))
        run(cmd)
    elif pid == "atomicparsley-mp4":
        _copy_base(base_dir, fmt, out)
        ap = require_bin("AtomicParsley")
        cmd = [ap, str(out), "--overWrite"]
        for val in EXPECTED["artist"]:
            cmd += ["--artist", val]
        for val in EXPECTED["album_artist"]:
            cmd += ["--albumArtist", val]
        for val in EXPECTED["genre"]:
            cmd += ["--genre", val]
        run(cmd)
    elif pid == "exiftool-mp4":
        _copy_base(base_dir, fmt, out)
        run(
            exiftool_cmd()
            + [
                "-overwrite_original",
                "-sep",
                "; ",
                f"-Artist={'; '.join(EXPECTED['artist'])}",
                f"-AlbumArtist={'; '.join(EXPECTED['album_artist'])}",
                f"-Genre={'; '.join(EXPECTED['genre'])}",
                str(out),
            ]
        )
    elif pid == "metaflac-flac":
        _copy_base(base_dir, fmt, out)
        metaflac = require_bin("metaflac")
        cmd = [metaflac]
        for field, key in (("artist", "ARTIST"), ("album_artist", "ALBUMARTIST"), ("genre", "GENRE")):
            for val in EXPECTED[field]:
                cmd.append(f"--set-tag={key}={val}")
        cmd.append(str(out))
        run(cmd)
    elif pid == "flac-flac":
        flac = require_bin("flac")
        wav = base_dir / "silence_flac.wav"
        if not wav.is_file():
            build_base_for_format("flac", base_dir)
        cmd = [flac, "-s", "-f"]
        for field, key in (("artist", "ARTIST"), ("album_artist", "ALBUMARTIST"), ("genre", "GENRE")):
            for val in EXPECTED[field]:
                cmd.append(f"--tag={key}={val}")
        cmd += [str(wav), "-o", str(out)]
        run(cmd)
    elif pid == "opusenc-opus":
        opusenc = require_bin("opusenc")
        wav = base_dir / "silence_opus.wav"
        if not wav.is_file():
            build_base_for_format("opus", base_dir)
        cmd = [opusenc, "--quiet", "--serial", "1"]
        for field, key in (("artist", "ARTIST"), ("album_artist", "ALBUMARTIST"), ("genre", "GENRE")):
            for val in EXPECTED[field]:
                cmd += ["--comment", f"{key}={val}"]
        cmd += [str(wav), str(out)]
        run(cmd)
    elif pid == "opustags-opus":
        _copy_base(base_dir, fmt, out)
        opustags = require_bin("opustags")
        cmd = [opustags, "-i"]
        for field, key in (("artist", "ARTIST"), ("album_artist", "ALBUMARTIST"), ("genre", "GENRE")):
            for val in EXPECTED[field]:
                cmd += ["-a", f"{key}={val}"]
        cmd.append(str(out))
        run(cmd)
        normalize_ogg_serial(out, 1)
    else:
        raise ValueError(f"unhandled profile {pid}")


def write_fixture(profile_id: str, out_path: Path, base_dir: Path, work_dir: Path) -> Path:
    """Run one real writer profile into out_path, rebuilding its silent base."""
    profile = PROFILE_BY_ID[profile_id]
    base_dir.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    # Ensure the base and silence wav for this container exist freshly.
    build_base_for_format(profile.format, base_dir)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    if out_path.exists():
        out_path.unlink()
    if profile.tool == "mutagen":
        _write_mutagen(profile, out_path, base_dir, work_dir)
    elif profile.tool == "taglib":
        _write_taglib(profile, out_path, base_dir, work_dir)
    elif profile.tool == "kid3-cli":
        _write_kid3(profile, out_path, base_dir, work_dir)
    elif profile.tool == "ffmpeg":
        _write_ffmpeg(profile, out_path, base_dir, work_dir)
    elif profile.tool == "tageditor":
        _write_tageditor(profile, out_path, base_dir, work_dir)
    else:
        _write_misc(profile, out_path, base_dir, work_dir)
    if not out_path.is_file() or out_path.stat().st_size == 0:
        raise RuntimeError(f"writer {profile_id} produced no output at {out_path}")
    if profile.format == "mp4":
        normalize_mp4_timestamps(out_path)
    return out_path


def fixture_filename(profile_id: str, fmt: str) -> str:
    return f"{profile_id}__{fmt}{EXTENSIONS[fmt]}"


def generate_all(dest: Path) -> list[dict]:
    """Generate all 40 fixtures from generated silence and return manifest rows."""
    dest.mkdir(parents=True, exist_ok=True)
    base_dir = dest / "_bases"
    work_dir = dest / "_work"
    manifest: list[dict] = []
    for profile in PROFILES:
        out = dest / fixture_filename(profile.id, profile.format)
        write_fixture(profile.id, out, base_dir, work_dir)
        manifest.append(
            {
                "profile": profile.id,
                "writer_tool": profile.tool,
                "format": profile.format,
                "ext": EXTENSIONS[profile.format],
                "filename": out.name,
                "description": profile.description,
                "intent": {k: list(v) for k, v in EXPECTED.items()},
                "size": out.stat().st_size,
                "sha256": sha256_file(out),
                "silence_derived": True,
            }
        )
    return manifest


def build_fixture_from_silence(profile_id: str, dest: Path, work_dir: Path) -> tuple[Path, dict]:
    """Clean-checkout repro helper: rebuild base from generated silence + fixture."""
    profile = PROFILE_BY_ID[profile_id]
    dest.mkdir(parents=True, exist_ok=True)
    work_dir.mkdir(parents=True, exist_ok=True)
    out = dest / fixture_filename(profile.id, profile.format)
    write_fixture(profile.id, out, work_dir / "bases", work_dir / "writer")
    info = {
        "profile": profile.id,
        "format": profile.format,
        "path": str(out),
        "sha256": sha256_file(out),
        "size": out.stat().st_size,
    }
    return out, info
