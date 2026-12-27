#!/usr/bin/env bash
# Fetch/build pinned open-source tools into ignored .runtime/ for manyartists.
# Works as a normal user (downloads debs and extracts them) or on CI with sudo.
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
RT="$ROOT/.runtime"
DL="$RT/downloads"
mkdir -p "$RT/bin" "$DL"

if ! command -v uv >/dev/null 2>&1; then
  echo "error: uv is required (https://docs.astral.sh/uv/)" >&2
  exit 1
fi

fetch() {
  local url="$1" dest="$2" sha="$3"
  if [ ! -f "$dest" ]; then
    echo "fetching $(basename "$dest")"
    curl -fsSL --retry 3 --max-time 300 -o "$dest.tmp" "$url"
    echo "$sha  $dest.tmp" | sha256sum -c - >/dev/null
    mv "$dest.tmp" "$dest"
  else
    echo "$sha  $dest" | sha256sum -c - >/dev/null
  fi
}

# 1. Python environment (mutagen 1.48.1, tinytag 2.3.4, eyeD3 0.9.11, pytest, ruff)
echo "== uv sync --locked"
(cd "$ROOT" && uv sync --locked)

# 2. FFmpeg 7.0.2 static (provides ffmpeg + ffprobe)
if [ ! -x "$RT/ffmpeg/ffmpeg" ]; then
  FF_TAR="$DL/ffmpeg-7.0.2-amd64-static.tar.xz"
  fetch "https://johnvansickle.com/ffmpeg/releases/ffmpeg-7.0.2-amd64-static.tar.xz" \
    "$FF_TAR" "abda8d77ce8309141f83ab8edf0596834087c52467f6badf376a6a2a4c87cf67"
  rm -rf "$RT/ffmpeg"
  mkdir -p "$RT/ffmpeg"
  tar -xJf "$FF_TAR" -C "$RT/ffmpeg" --strip-components=1
fi

# 3. ExifTool 13.71 (Perl script + bundled modules)
if [ ! -f "$RT/exiftool/exiftool" ]; then
  ET_TAR="$DL/Image-ExifTool-13.71.tar.gz"
  fetch "https://github.com/exiftool/exiftool/archive/refs/tags/13.71.tar.gz" \
    "$ET_TAR" "271030b6882de268b7a6b45d62289b549b1560bb2803df135c421b78f62856c7"
  rm -rf "$RT/exiftool"
  mkdir -p "$RT/exiftool"
  tar -xzf "$ET_TAR" -C "$RT/exiftool" --strip-components=1
fi

# 4. Monkey's Audio SDK 13.73 -> build mac console encoder
if [ ! -x "$RT/bin/mac" ]; then
  MAC_ZIP="$DL/MAC_1373_SDK.zip"
  fetch "https://monkeysaudio.com/files/MAC_1373_SDK.zip" \
    "$MAC_ZIP" "5d63001d69690e5f9459d319efe294ad53c8e3c51ab4352483d5e2cf3b500e65"
  rm -rf "$RT/mac_sdk"
  mkdir -p "$RT/mac_sdk"
  if command -v unzip >/dev/null 2>&1; then
    unzip -oq "$MAC_ZIP" -d "$RT/mac_sdk"
  else
    python3 -m zipfile -e "$MAC_ZIP" "$RT/mac_sdk"
  fi
  (
    cd "$RT/mac_sdk"
    g++ -std=c++17 -O2 -DPLATFORM_LINUX \
      -ISource/MACLib -ISource/Shared -ISource/Console \
      Source/Console/Console.cpp Source/MACLib/*.cpp Source/MACLib/Old/*.cpp Source/Shared/*.cpp \
      -o "$RT/bin/mac" -lpthread
  )
  chmod +x "$RT/bin/mac"
fi

# 5. TagLib 2.2.1 from pinned source + our small writer/reader CLI
if [ ! -x "$RT/bin/taglib_cli" ] || [ ! -f "$RT/taglib/include/taglib/taglib.h" ]; then
  TL_TAR="$DL/taglib-2.2.1.tar.gz"
  fetch "https://github.com/taglib/taglib/releases/download/v2.2.1/taglib-2.2.1.tar.gz" \
    "$TL_TAR" "7e76b5299dcef427c486bffe455098470c8da91cf3ccb9ea804893df57389b5e"
  rm -rf "$RT/taglib-src" "$RT/taglib-build" "$RT/taglib"
  mkdir -p "$RT/taglib-src"
  tar -xzf "$TL_TAR" -C "$RT/taglib-src" --strip-components=1
  cmake -S "$RT/taglib-src" -B "$RT/taglib-build" \
    -DCMAKE_BUILD_TYPE=Release -DBUILD_TESTING=OFF -DBUILD_BINDINGS=OFF -DBUILD_EXAMPLES=OFF \
    -DCMAKE_INSTALL_PREFIX="$RT/taglib" -DCMAKE_INSTALL_LIBDIR=lib >/dev/null
  cmake --build "$RT/taglib-build" -j"$(nproc 2>/dev/null || echo 2)" >/dev/null
  cmake --install "$RT/taglib-build" >/dev/null
  if [ -f "$RT/taglib/lib/libtag.a" ]; then
    g++ -std=c++17 -O2 -I"$RT/taglib/include" "$ROOT/tools/taglib_cli.cpp" \
      "$RT/taglib/lib/libtag.a" -lz -o "$RT/bin/taglib_cli"
  else
    g++ -std=c++17 -O2 -I"$RT/taglib/include" "$ROOT/tools/taglib_cli.cpp" \
      -L"$RT/taglib/lib" -Wl,-rpath,"$RT/taglib/lib" -ltag -o "$RT/bin/taglib_cli"
  fi
fi

# 6. tageditor 3.9.12 Linux binary (supports MP4/ID3/Vorbis/Opus/FLAC)
if [ ! -x "$RT/tageditor" ]; then
  TE_TAR="$DL/tageditor-3.9.12-x86_64-pc-linux-gnu.tar.xz"
  fetch "https://github.com/Martchus/tageditor/releases/download/v3.9.12/tageditor-3.9.12-x86_64-pc-linux-gnu.tar.xz" \
    "$TE_TAR" "5f813b059d7b918490c68ab857b433e73d36fb4d8523acc559dc9f764afe33ce"
  tar -xJf "$TE_TAR" -C "$RT" tageditor
  chmod +x "$RT/tageditor"
fi

# 7. Distribution CLI tools: kid3-cli 3.9.7, flac 1.5.0, opus-tools 0.2,
#    id3v2 0.1.12, AtomicParsley 20240608, opustags 1.10.1, mediainfo 26.01,
#    plus libopengl0 for the tageditor binary.
APT_PACKAGES=(kid3-cli flac opus-tools id3v2 atomicparsley opustags mediainfo libopengl0)
SUDO=""
if [ "$(id -u)" -eq 0 ]; then
  SUDO=""
elif command -v sudo >/dev/null 2>&1 && sudo -n true 2>/dev/null; then
  SUDO="sudo"
fi

write_pins() {
  python3 - "$RT/pins.json" "$@" <<'PY'
import json, sys
out = sys.argv[1]
pins = {}
for arg in sys.argv[2:]:
    pkg, ver = arg.split("=", 1)
    pins[pkg] = ver
with open(out, "w") as fh:
    json.dump(pins, fh, indent=2, sort_keys=True)
    fh.write("\n")
PY
}

if [ -n "$SUDO" ] || [ "$(id -u)" -eq 0 ]; then
  need_install=0
  for cmd in kid3-cli flac opusenc metaflac id3v2 AtomicParsley opustags mediainfo; do
    command -v "$cmd" >/dev/null 2>&1 || need_install=1
  done
  if [ "$need_install" = "1" ]; then
    echo "== installing apt CLI tools"
    $SUDO apt-get update -qq
    DEBIAN_FRONTEND=noninteractive $SUDO apt-get install -y -qq "${APT_PACKAGES[@]}" >/dev/null
  fi
  pins=()
  for pkg in atomicparsley kid3-cli flac opus-tools id3v2 opustags mediainfo; do
    ver="$(dpkg-query -W -f='${Version}' "$pkg" 2>/dev/null || true)"
    [ -n "$ver" ] && pins+=("$pkg=$ver")
  done
  write_pins "${pins[@]}"
else
  # Non-root: extract pinned-era apt debs into .runtime/root (works on this host).
  if [ ! -x "$RT/root/usr/bin/kid3-cli" ] || [ ! -f "$RT/pins.json" ]; then
    echo "== downloading apt CLI packages and dependency closure (non-root)"
    mkdir -p "$RT/debs" "$RT/root"
    (
      cd "$RT/debs"
      apt-get download "${APT_PACKAGES[@]}" >/dev/null 2>&1 || true
      deps="$(apt-cache depends --recurse --no-recommends --no-suggests --no-conflicts \
        --no-breaks --no-replaces --no-enhances "${APT_PACKAGES[@]}" 2>/dev/null \
        | grep -E '^[a-z][a-z0-9+.-]+$' | sort -u || true)"
      if [ -n "$deps" ]; then
        # shellcheck disable=SC2086
        apt-get download $deps >/dev/null 2>&1 || true
      fi
    )
    for deb in "$RT"/debs/*.deb; do
      [ -f "$deb" ] || continue
      dpkg-deb -x "$deb" "$RT/root"
    done
    pins=()
    for deb in "$RT"/debs/*.deb; do
      base="$(basename "$deb")"
      pkg="${base%%_*}"
      rest="${base#*_}"
      ver="${rest%%_*}"
      case "$pkg" in
        atomicparsley) ver="${ver%%-*}" ;;
        opus-tools) pkg="opus-tools" ;;
      esac
      pins+=("$pkg=$ver")
    done
    write_pins "${pins[@]}"
  fi
fi

echo "== runtime ready:"
for tool in "$RT/ffmpeg/ffmpeg" "$RT/ffmpeg/ffprobe" "$RT/bin/mac" "$RT/bin/taglib_cli" "$RT/tageditor"; do
  [ -x "$tool" ] && echo "  $tool"
done
echo "  python deps: $(cd "$ROOT" && uv run python -c 'import eyed3, mutagen, tinytag; print(mutagen.version_string)')"
