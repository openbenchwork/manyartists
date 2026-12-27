"""Fixed experiment constants. Pre-registered in GATE.md before any run."""

FORMATS = ("mp3", "mp4", "flac", "opus", "ape")

EXTENSIONS = {
    "mp3": ".mp3",
    "mp4": ".m4a",
    "flac": ".flac",
    "opus": ".opus",
    "ape": ".ape",
}

FIELDS = ("artist", "album_artist", "genre")

EXPECTED = {
    "artist": ["Alpha Artist", "Beta Artist"],
    "album_artist": ["Alpha Album", "Beta Album"],
    "genre": ["Rock", "Jazz"],
}

# Synthetic, boring values chosen so that disagreements are about multi-value
# encoding rather than Unicode, punctuation or embedded separators.
SILENCE_SPEC = {
    "seconds": 0.2,
    "sample_rate": 44100,
    "channels": 1,
    "sample_width_bytes": 2,
    "encoding": "pcm_s16le",
    "content": "digital silence (all zero samples)",
}

# Versions observed and pinned when the reference report was generated.
# Tool versions are always probed live by runtime.collect_tool_versions();
# this table records the expected pin for the checked-in environment.
TOOL_PINS = {
    "mutagen": "1.48.1",
    "tinytag": "2.3.4",
    "eyeD3": "0.9.11",
    "ffmpeg": "7.0.2",
    "ffprobe": "7.0.2",
    "exiftool": "13.71",
    "monkeys-audio-mac": "13.73",
    "taglib": "2.2.1",
    "kid3-cli": "3.9.7",
    "mediainfo": "26.01",
    "flac": "1.5.0",
    "metaflac": "1.5.0",
    "opusenc": "0.2",
    "opustags": "1.10.1",
    "atomicparsley": "20240608.083822.1ed9031",
    "id3v2": "0.1.12",
    "tageditor": "3.9.12",
}

READER_CAPABILITIES = {
    "mutagen": list(FORMATS),
    "ffprobe": list(FORMATS),
    "exiftool": list(FORMATS),
    "taglib": list(FORMATS),
    "kid3": list(FORMATS),
    "tinytag": ["mp3", "mp4", "flac", "opus"],
    "mediainfo": list(FORMATS),
    "tageditor": ["mp3", "mp4", "flac", "opus"],
}

READER_TOOLS = {
    "mutagen": "mutagen",
    "ffprobe": "ffprobe",
    "exiftool": "exiftool",
    "taglib": "taglib",
    "kid3": "kid3-cli",
    "tinytag": "tinytag",
    "mediainfo": "mediainfo",
    "tageditor": "tageditor",
}
