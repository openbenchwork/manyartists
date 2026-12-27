"""Deterministic MP4 header normalization (zero movie/track timestamps).

Some taggers (AtomicParsley) stamp the current time into `mvhd`, which makes
otherwise identical fixtures differ byte-for-byte between runs. Timestamps are
container metadata unrelated to audio or tags, so fixture generation zeroes the
creation/modification fields of `mvhd`/`tkhd`/`mdhd`. Tag payloads are untouched.
"""

from __future__ import annotations

from pathlib import Path


def _iter_boxes(data: bytes | bytearray, start: int, end: int):
    pos = start
    while pos + 8 <= end:
        size = int.from_bytes(data[pos : pos + 4], "big")
        typ = bytes(data[pos + 4 : pos + 8])
        header = 8
        if size == 1:
            if pos + 16 > end:
                break
            size = int.from_bytes(data[pos + 8 : pos + 16], "big")
            header = 16
        elif size == 0:
            size = end - pos
        if size < header or pos + size > end:
            break
        yield typ, pos, size, header
        pos += size


def normalize_mp4_timestamps(path: Path) -> bool:
    """Zero mvhd/tkhd/mdhd times; returns True when bytes changed."""
    original = path.read_bytes()
    data = bytearray(original)

    def walk(start: int, end: int) -> None:
        for typ, pos, size, header in _iter_boxes(data, start, end):
            if typ in (b"moov", b"trak", b"mdia"):
                walk(pos + header, pos + size)
            elif typ in (b"mvhd", b"tkhd", b"mdhd"):
                p = pos + header
                if p + 4 > end:
                    continue
                version = data[p]
                off = p + 4
                if version == 1:
                    if off + 16 <= pos + size:
                        data[off : off + 16] = b"\x00" * 16
                else:
                    if off + 8 <= pos + size:
                        data[off : off + 8] = b"\x00" * 8

    walk(0, len(data))
    if bytes(data) != original:
        path.write_bytes(bytes(data))
        return True
    return False
