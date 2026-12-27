"""Deterministic Ogg bitstream serial normalization.

Ogg encoders/muxers pick a random logical-stream serial number by default
(FFmpeg's ogg muxer, opusenc unless --serial is passed, and tools that rewrite
Ogg streams). The serial is container metadata unrelated to tags or audio, so
we normalize it to a fixed value and recompute page CRCs. This makes generated
`.opus` fixtures byte-identical across runs without touching any comments.
"""

from __future__ import annotations

from pathlib import Path

_OGG_CRC_POLY = 0x04C11DB7


def _ogg_crc(data: bytes) -> int:
    crc = 0
    for byte in data:
        crc ^= byte << 24
        for _ in range(8):
            if crc & 0x80000000:
                crc = ((crc << 1) ^ _OGG_CRC_POLY) & 0xFFFFFFFF
            else:
                crc = (crc << 1) & 0xFFFFFFFF
    return crc


def normalize_ogg_serial(path: Path, serial: int = 1) -> bool:
    """Rewrite an Ogg file with a fixed serial number on every page.

    Returns True if the file was modified. Raises ValueError on malformed data.
    """
    data = path.read_bytes()
    if not data.startswith(b"OggS"):
        raise ValueError(f"not an Ogg file: {path}")
    out = bytearray()
    pos = 0
    changed = False
    while pos < len(data):
        if data[pos : pos + 4] != b"OggS":
            raise ValueError(f"bad Ogg page sync at offset {pos} in {path}")
        if pos + 27 > len(data):
            raise ValueError(f"truncated Ogg page header at offset {pos}")
        nsegs = data[pos + 26]
        header_len = 27 + nsegs
        if pos + header_len > len(data):
            raise ValueError(f"truncated Ogg segment table at offset {pos}")
        body_len = sum(data[pos + 27 : pos + header_len])
        page_end = pos + header_len + body_len
        if page_end > len(data):
            raise ValueError(f"truncated Ogg page body at offset {pos}")
        page = bytearray(data[pos:page_end])
        new_serial = serial.to_bytes(4, "little")
        if bytes(page[14:18]) != new_serial:
            changed = True
        page[14:18] = new_serial
        page[22:26] = b"\x00\x00\x00\x00"
        crc = _ogg_crc(bytes(page))
        page[22:26] = crc.to_bytes(4, "little")
        out.extend(page)
        pos = page_end
    if changed:
        path.write_bytes(bytes(out))
    return changed
