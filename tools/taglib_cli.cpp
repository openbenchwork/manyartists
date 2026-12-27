// Minimal real TagLib 2.x writer/reader CLI used by manyartists.
// Build: g++ -std=c++17 -O2 -I.runtime/root/usr/include tools/taglib_cli.cpp \
//          .runtime/root/usr/lib/x86_64-linux-gnu/libtag.so.2 -o .runtime/bin/taglib_cli
#include <algorithm>
#include <cctype>
#include <cstdio>
#include <iostream>
#include <string>
#include <vector>

#include <taglib/apefile.h>
#include <taglib/apetag.h>
#include <taglib/apeitem.h>
#include <taglib/fileref.h>
#include <taglib/flacfile.h>
#include <taglib/id3v2tag.h>
#include <taglib/mp4file.h>
#include <taglib/mp4item.h>
#include <taglib/mp4tag.h>
#include <taglib/mpegfile.h>
#include <taglib/opusfile.h>
#include <taglib/textidentificationframe.h>
#include <taglib/taglib.h>
#include <taglib/tpropertymap.h>
#include <taglib/xiphcomment.h>

using namespace TagLib;

static std::string js(const std::string &s) {
  std::string out = "\"";
  for (unsigned char c : s) {
    switch (c) {
      case '"': out += "\\\""; break;
      case '\\': out += "\\\\"; break;
      case '\n': out += "\\n"; break;
      case '\r': out += "\\r"; break;
      case '\t': out += "\\t"; break;
      default:
        if (c < 0x20) {
          char buf[8];
          std::snprintf(buf, sizeof(buf), "\\u%04x", c);
          out += buf;
        } else {
          out += (char)c;
        }
    }
  }
  out += "\"";
  return out;
}

static std::string upper(std::string s) {
  for (auto &c : s) c = (char)std::toupper((unsigned char)c);
  return s;
}

static std::string extOf(const std::string &p) {
  auto dot = p.find_last_of('.');
  if (dot == std::string::npos) return "";
  return upper(p.substr(dot + 1));
}

static void emitField(const std::string &name, const std::vector<std::string> &vals) {
  std::cout << "\"" << name << "\":[";
  for (size_t i = 0; i < vals.size(); ++i) {
    if (i) std::cout << ",";
    std::cout << js(vals[i]);
  }
  std::cout << "]";
}

static int doWrite(const std::string &mode, const std::string &path,
                   const std::vector<std::string> &a,
                   const std::vector<std::string> &al,
                   const std::vector<std::string> &g) {
  const std::string ext = extOf(path);
  auto mklist = [](const std::vector<std::string> &v) {
    StringList l;
    for (const auto &s : v) l.append(String(s, String::UTF8));
    return l;
  };
  bool ok = false;
  if (ext == "MP3") {
    MPEG::File f(path.c_str());
    ID3v2::Tag *tag = f.ID3v2Tag(true);
    if (!tag) return 2;
    for (const char *id : {"TPE1", "TPE2", "TCON"}) tag->removeFrames(id);
    auto add = [&](const char *id, const std::vector<std::string> &v) {
      auto *fr = new ID3v2::TextIdentificationFrame(id, String::UTF8);
      fr->setText(mklist(v));
      tag->addFrame(fr);
    };
    add("TPE1", a); add("TPE2", al); add("TCON", g);
    ID3v2::Version ver = (mode == "v3") ? ID3v2::v3 : ID3v2::v4;
    ok = f.save(MPEG::File::ID3v2, File::StripNone, ver);
  } else if (ext == "M4A" || ext == "MP4") {
    MP4::File f(path.c_str());
    MP4::Tag *tag = f.tag();
    if (!tag) return 2;
    tag->setItem("\xa9""ART", MP4::Item(mklist(a)));
    tag->setItem("aART", MP4::Item(mklist(al)));
    tag->setItem("\xa9""gen", MP4::Item(mklist(g)));
    ok = f.save();
  } else if (ext == "FLAC") {
    FLAC::File f(path.c_str());
    Ogg::XiphComment *tag = f.xiphComment(true);
    if (!tag) return 2;
    auto setmulti = [&](const char *key, const std::vector<std::string> &v) {
      tag->removeFields(key);
      for (const auto &s : v) tag->addField(key, String(s, String::UTF8), false);
    };
    setmulti("ARTIST", a); setmulti("ALBUMARTIST", al); setmulti("GENRE", g);
    ok = f.save();
  } else if (ext == "OPUS") {
    Ogg::Opus::File f(path.c_str());
    Ogg::XiphComment *tag = f.tag();
    if (!tag) return 2;
    auto setmulti = [&](const char *key, const std::vector<std::string> &v) {
      tag->removeFields(key);
      for (const auto &s : v) tag->addField(key, String(s, String::UTF8), false);
    };
    setmulti("ARTIST", a); setmulti("ALBUMARTIST", al); setmulti("GENRE", g);
    ok = f.save();
  } else if (ext == "APE") {
    APE::File f(path.c_str(), true);
    APE::Tag *tag = f.APETag(true);
    if (!tag) return 2;
    tag->setItem("Artist", APE::Item("Artist", mklist(a)));
    tag->setItem("Album Artist", APE::Item("Album Artist", mklist(al)));
    tag->setItem("Genre", APE::Item("Genre", mklist(g)));
    ok = f.save();
  } else {
    std::cerr << "unsupported extension " << ext << "\n";
    return 3;
  }
  return ok ? 0 : 4;
}

static int doRead(const std::string &path) {
  const std::string ext = extOf(path);
  std::vector<std::string> artist, albumartist, genre;
  if (ext == "MP3" || ext == "M4A" || ext == "MP4" || ext == "FLAC" || ext == "OPUS" || ext == "APE") {
    FileRef ref(path.c_str());
    if (!ref.isNull()) {
      PropertyMap props = ref.properties();
      for (auto it = props.begin(); it != props.end(); ++it) {
        const std::string k = upper(it->first.to8Bit(true));
        std::vector<std::string> *dst = nullptr;
        if (k == "ARTIST") dst = &artist;
        else if (k == "ALBUMARTIST" || k == "ALBUM ARTIST") dst = &albumartist;
        else if (k == "GENRE") dst = &genre;
        if (dst)
          for (const auto &s : it->second) dst->push_back(s.to8Bit(true));
      }
    }
  } else {
    return 3;
  }
  std::cout << "{";
  emitField("artist", artist); std::cout << ",";
  emitField("album_artist", albumartist); std::cout << ",";
  emitField("genre", genre);
  std::cout << "}\n";
  return 0;
}

int main(int argc, char **argv) {
  if (argc >= 2 && std::string(argv[1]) == "version") {
    std::cout << TAGLIB_MAJOR_VERSION << "." << TAGLIB_MINOR_VERSION << "."
              << TAGLIB_PATCH_VERSION << "\n";
    return 0;
  }
  if (argc >= 3 && std::string(argv[1]) == "read") return doRead(argv[2]);
  if (argc == 10 && std::string(argv[1]) == "write") {
    std::vector<std::string> a{argv[4], argv[5]}, al{argv[6], argv[7]}, g{argv[8], argv[9]};
    return doWrite(argv[2], argv[3], a, al, g);
  }
  std::cerr << "usage: taglib_cli read <file> | write <v3|v4> <file> a1 a2 al1 al2 g1 g2\n";
  return 1;
}
