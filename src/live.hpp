#pragma once
#include <cstdint>
#include <filesystem>
#include <glm/glm.hpp>
#include <memory>
#include <nlohmann/json.hpp>
#include <string>
#include <vector>

namespace live {
namespace fs = std::filesystem;
using Json = nlohmann::json;
struct Quad {
  uint32_t xy, zw, color, ao;
};
using Mesh = std::vector<Quad>;
struct Request {
  fs::path folder;
  Json region;
  int height, lod;
};
Mesh build(const Request &);
struct Buffer;
using Geometry = std::shared_ptr<Buffer>;
struct Renderer {
  struct Impl;
  std::unique_ptr<Impl> p;
  Renderer();
  ~Renderer();
  Geometry upload(const Mesh &, uint64_t available);
  uint32_t count(const Geometry &) const;
  uint64_t bytes(const Geometry &) const;
  Json stats() const;
  std::vector<unsigned char> draw(const glm::mat4 &,
                                  const std::vector<Geometry> &,
                                  const glm::vec4 *boxes);
  static constexpr int width = 960, height = 640;
};
inline void check(bool ok, const char *message) {
  if (!ok)
    throw std::runtime_error(message);
}
} // namespace live
