#include "cmdline/Sha256.h"
#include "live.hpp"
#include "voxel/GreedyMesher.h"
#include "voxel/VoxelRectDecode.h"
#include <array>
#include <cstring>
#include <fstream>
#include <map>
#include <sstream>
#include <unordered_map>

namespace live {
using namespace eve::voxel;
struct Reader {
  std::string data;
  size_t at = 0;
  void skip(size_t n) {
    check(n <= data.size() - at, "truncated VOX");
    at += n;
  }
  int number() {
    skip(4);
    int i;
    std::memcpy(&i, data.data() + at - 4, 4);
    return i;
  }
  std::string text() {
    int n = number();
    check(n >= 0 && n <= 4096, "invalid string");
    skip(n);
    return data.substr(at - n, n);
  }
  std::map<std::string, std::string> attrs() {
    std::map<std::string, std::string> r;
    int n = number();
    check(n >= 0 && n <= 64, "invalid dictionary");
    while (n--) {
      auto key = text();
      r[key] = text();
    }
    return r;
  }
};
struct Model {
  int x, y, z, n;
  size_t offset;
};
struct Pose {
  int id, x, y, z, t;
};
using Block = std::array<uint32_t, 32768>;
struct Volume {
  std::map<int, Block> blocks;
  static int key(int x, int y, int z) {
    return x / 32 + 4 * (y / 32) + 16 * (z / 32);
  }
  static int index(int x, int y, int z) {
    return (x % 32) + 32 * (y % 32) + 1024 * (z % 32);
  }
  static uint8_t sample(void *ctx, int cx, int cy, int cz, int dx, int dy,
                        int dz) {
    auto &v = *static_cast<Volume *>(ctx);
    int x = cx * 32 + dx, y = cy * 32 + dy, z = cz * 32 + dz;
    if (x < 0 || y < 0 || z < 0 || x >= 128 || y >= 128 || z >= 2048)
      return 0;
    auto it = v.blocks.find(key(x, y, z));
    return it != v.blocks.end() && it->second[index(x, y, z)] ? 1 : 0;
  }
};
void decode(Volume &vol, const Request &req, int page) {
  auto file = req.folder / (std::to_string(page) + ".vox");
  check(!fs::is_symlink(file) && fs::file_size(file) <= 67108864,
        "invalid page");
  Reader r;
  r.data.resize(fs::file_size(file));
  check(bool(std::ifstream(file, std::ios::binary)
                 .read(r.data.data(), r.data.size())),
        "page read failed");
  eve::cmd::sdk::detail::Sha256 hash;
  hash.update(r.data.data(), r.data.size());
  check(hash.finish() ==
            req.region.at("pages")[page].at("sha256").get<std::string>(),
        "page checksum mismatch");
  check(r.data.substr(0, 4) == "VOX ", "expected VOX");
  r.skip(20);
  std::vector<Model> models;
  std::map<int, int> shapes;
  std::vector<Pose> frames;
  std::array<uint32_t, 256> colors{};
  int sx = 0, sy = 0, sz = 0;
  while (r.at < r.data.size()) {
    auto tag = r.data.substr(r.at, 4);
    r.skip(4);
    int n = r.number();
    check(n >= 0 && r.number() == 0 && size_t(n) <= r.data.size() - r.at,
          "invalid chunk");
    auto end = r.at + n;
    if (tag == "SIZE") {
      sx = r.number();
      sy = r.number();
      sz = r.number();
      check(sx > 0 && sx <= 256 && sy > 0 && sy <= 256 && sz > 0 && sz <= 256,
            "invalid model size");
    }
    if (tag == "XYZI") {
      int count = r.number();
      check(count > 0 && count <= 16777216 && 4 + 4 * count == n,
            "invalid XYZI");
      models.push_back({sx / 2, sy / 2, sz / 2, count, r.at});
    }
    if (tag == "RGBA") {
      check(n == 1024, "invalid palette");
      for (int i = 1; i < 256; i++)
        colors[i] = uint32_t(r.number()) | 0xff000000u;
    }
    if (tag == "nTRN") {
      int id = r.number();
      r.attrs();
      int child = r.number();
      if (id) {
        r.skip(8);
        check(r.number() == 1, "expected static atlas");
        auto info = r.attrs();
        Pose pose{child, 0, 0, 0, std::stoi(info.at("_r"))};
        check(bool(std::istringstream(info.at("_t")) >> pose.x >> pose.y >>
                   pose.z),
              "invalid pose");
        frames.push_back(pose);
      }
    }
    if (tag == "nSHP") {
      int id = r.number();
      r.attrs();
      check(r.number() == 1, "expected single shape");
      shapes[id] = r.number();
    }
    check(r.at <= end, "invalid VOX lengths");
    r.at = end;
  }
  check(!frames.empty() && frames.size() <= 32768,
        "missing or oversized scene");
  size_t cells = 0;
  for (auto f : frames) {
    auto m = models.at(shapes.at(f.id));
    cells += m.n;
    check(cells <= 32000000, "invalid page volume");
    auto raw =
        reinterpret_cast<const unsigned char *>(r.data.data() + m.offset);
    for (int k = 0; k < m.n; k++, raw += 4) {
      int i = raw[0] - m.x, j = raw[1] - m.y;
      int x = f.x + 64, y = f.y + 64, z = f.z + req.height / 2 + raw[2] - m.z;
      switch (f.t) {
      case 4:
        x += i;
        y += j;
        break;
      case 17:
        x += -1 - j;
        y += i;
        break;
      case 52:
        x += -1 - i;
        y += -1 - j;
        break;
      case 33:
        x += j;
        y += -1 - i;
        break;
      default:
        throw std::runtime_error("unsupported rotation");
      }
      check(unsigned(x) < 128 && unsigned(y) < 128 &&
                unsigned(z) < unsigned(req.height),
            "voxel outside tile");
      int scale = 1 << req.lod;

      x /= scale;
      y /= scale;

      auto &value = vol.blocks[Volume::key(x, y, z)][Volume::index(x, y, z)];
      // Thin bridges and water keep their original elevation at every LOD.
      value = colors[raw[3]];
    }
  }
}

Mesh build(const Request &req) {
  Volume vol;
  for (int i = 0; i < int(req.region.at("pages").size()); i++)
    decode(vol, req, i);
  Mesh mesh;
  int scale = 1 << req.lod, ox = req.region.at("origin")[0],
      oy = req.region.at("origin")[1];
  for (auto &[key, b] : vol.blocks) {
    int x = key % 4, y = key / 4 % 4, z = key / 16;
    std::array<uint8_t, 32768> dense{};
    std::vector<PackedRect> faces[6];
    std::vector<uint32_t> ambient[6];
    // Remap locally. PackedRect has seven texture bits; split oversized
    // palettes by emitting exact-color faces for surplus entries using a second
    // pass.
    std::unordered_map<uint32_t, int> ids;
    std::vector<uint32_t> palette{0};
    for (size_t i = 0; i < b.size(); i++)
      if (b[i]) {
        uint32_t rgb = b[i] & 0xffffffu;
        auto [it, added] = ids.emplace(rgb, int(palette.size()));
        if (added)
          palette.push_back(rgb);
        dense[i] = uint8_t(std::min(it->second, 127));
      }
    GreedyMesher::meshChunk(dense.data(), faces, CubeTypeRegistry::empty(),
                            Volume::sample, &vol, x, y, z, ambient);
    for (int face = 0; face < 6; face++)
      for (size_t n = 0; n < faces[face].size(); n++) {
        auto q = faces[face][n];
        auto d =
            decodePackedRect(q, FaceDir(face), 0, 0, 0, 16, ambient[face][n]);
        auto emit = [&](int i, int j, int k, int w, int h, uint32_t color) {
          uint32_t X = ox + (x * 32 + i) * scale, Y = oy + (y * 32 + j) * scale,
                   Z = (z * 32 + k);
          if (face == 0)
            X += scale;
          if (face == 2)
            Y += scale;
          if (face == 4)
            Z += 1;
          mesh.push_back(
              {X | (Y << 16),
               Z | (uint32_t(w * (face < 2 ? 1 : scale)) << 16) |
                   (uint32_t(h * (face == 2 || face == 3 ? 1 : scale)) << 24),
               color | (uint32_t(face) << 24), ambient[face][n]});
        };
        if (d.tex == 127 && palette.size() > 128) {
          for (int u = 0; u < q.width(); u++)
            for (int v = 0; v < q.height(); v++) {
              int i = q.x() + (face >= 2 ? u : 0),
                  j = q.y() + (face < 2 || face >= 4 ? v : 0),
                  k = q.z() + (face < 2   ? u
                               : face < 4 ? v
                                          : 0);
              emit(i, j, k, 1, 1, b[Volume::index(i, j, k)] & 0xffffffu);
            }
        } else
          emit(q.x(), q.y(), q.z(), q.width(), q.height(), palette.at(d.tex));
        check(mesh.size() <= 4000000, "mesh exceeds worker limit");
      }
  }
  check(!mesh.empty(), "empty mesh");
  return mesh;
}
} // namespace live
