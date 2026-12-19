#include "live.hpp"
#include "voxel/Frustum.h"
#include <glm/gtc/matrix_transform.hpp>
#include <glm/gtc/type_ptr.hpp>
#define STB_IMAGE_WRITE_IMPLEMENTATION
#define STBI_WRITE_NO_STDIO
#include <algorithm>
#include <chrono>
#include <fstream>
#include <future>
#include <iostream>
#include <regex>
#include <set>
#include <stb/stb_image_write.h>
#include <thread>
#ifdef _WIN32
#define NOMINMAX
#include <windows.h>
#endif

namespace live {
using namespace std::chrono;
using Clock = steady_clock;
using Vec = glm::vec3;
using namespace std::chrono_literals;
std::string readFile(const fs::path &file) {
  check(fs::file_size(file) < 16777216, "manifest too large");
  std::ifstream in(file, std::ios::binary);
  check(bool(in), "cannot open manifest");
  return std::string(std::istreambuf_iterator<char>(in), {});
}
void publish(const fs::path &path, const std::string &data) {
  auto tmp = path;
  tmp += ".tmp";
  check(!fs::is_symlink(tmp), "unexpected link");
  std::ofstream out(tmp, std::ios::binary);
  out.write(data.data(), data.size());
  out.close();
  check(bool(out), "write failed");
#ifdef _WIN32
  for (int i = 0; i < 25; i++) {
    if (MoveFileExW(tmp.c_str(), path.c_str(), MOVEFILE_REPLACE_EXISTING))
      return;
    std::this_thread::sleep_for(4ms);
  }
  throw std::runtime_error("cannot replace preview");
#else
  fs::rename(tmp, path);
#endif
}
Vec vec(const Json &v) {
  check(v.is_array() && v.size() == 3, "expected vec3");
  Vec a(v[0], v[1], v[2]);
  check(glm::length(a) < 1e6f, "invalid vector");
  return a;
}
uint64_t limit(const Json &q, const char *key, int fallback) {
  auto n = q.value(key, int64_t(fallback));
  check(n >= 0 && n <= (1ll << 33), "invalid cache budget");
  return uint64_t(n);
}
struct Tile {
  std::string signature;
  Mesh mesh;
  Geometry gpu;
  uint64_t cost = 0;
  int lod = 0;
  uint64_t cpuBytes() const { return mesh.capacity() * sizeof(Quad); }
};
struct Plan {
  std::string id, signature;
  int lod;
  float distance;
  bool visible;
  Request req;
};
struct Runtime {
  Renderer renderer;
  std::map<std::string, Tile> tiles;
  std::map<std::string, std::string> hashes;
  std::vector<std::future<void>> retiring;
  struct Job {
    std::string signature;
    int lod;
    std::future<Mesh> task;
  };
  std::map<std::string, Job> jobs;
  int sequence = 0;
  uint64_t cpu = 0, gpu = 0;
  void retire(Mesh mesh) {
    if (mesh.empty())
      return;
    retiring.emplace_back(
        std::async(std::launch::async,
                   [data = std::move(mesh)]() mutable { Mesh().swap(data); }));
    if (retiring.size() >= 4) {
      retiring.front().get();
      retiring.erase(retiring.begin());
    }
  }
  Json frame(const fs::path &folder, const Json &atlas, const Json &q,
             const fs::path &output) {
    auto started = Clock::now();
    auto eye = vec(q.at("eye")), target = vec(q.at("target")),
         velocity = vec(q.value("velocity", Json::array({0, 0, 0})));
    float lead = q.value("lookahead", .8f), radius = q.value("radius", 300.f),
          nearLOD = q.value("detail", 145.f);
    float fov = q.value("fov", 48.f);
    check(radius > 0 && radius <= 24000 && nearLOD > 0 && lead >= 0 &&
              lead <= 8 && fov >= 10 && fov < 140 &&
              glm::length(eye - target) > 1,
          "invalid camera");
    auto cpuLimit = limit(q, "cpuBytes", 67108864),
         gpuLimit = limit(q, "gpuBytes", 67108864);
    int h = atlas.at("size")[2];
    check(h > 0 && h <= 2048 && atlas.at("regions").is_object(),
          "invalid Atlas");
    Vec up = glm::length(
                 glm::cross(glm::normalize(target - eye), Vec(0, 0, 1))) < .01f
                 ? Vec(0, 1, 0)
                 : Vec(0, 0, 1);
    auto projection =
        glm::perspectiveRH_ZO(glm::radians(fov), 1.5f, .5f, 50000.f);
    projection[1][1] *= -1;
    auto matrix = projection * glm::lookAtRH(eye, target, up);
    auto frustum = [&](Vec delta) {
      auto m = glm::perspectiveRH_NO(glm::radians(fov), 1.5f, .5f, 50000.f) *
               glm::lookAtRH(eye + delta, target + delta, up);
      return eve::voxel::Frustum::fromViewProjColumnMajor(glm::value_ptr(m));
    };
    auto current = frustum(Vec(0)), future = frustum(velocity * lead);
    std::vector<Plan> work;
    int culled = 0, outside = 0;
    std::map<std::string, std::string> next;
    std::vector<std::string> changed;
    static const std::regex valid("[0-9]+_[0-9]+");
    for (auto &[id, r] : atlas.at("regions").items()) {
      check(id.size() <= 12 && std::regex_match(id, valid),
            "invalid region key");
      auto o = vec(r.at("origin"));
      check(o.x >= 0 && o.y >= 0 && o.x <= 16384 && o.y <= 16384 && o.z == 0,
            "invalid region origin");
      auto sig =
          r.at("pages").dump() + r.at("origin").dump() + std::to_string(h);
      next[id] = sig;
      if (!hashes.empty() && (!hashes.count(id) || hashes.at(id) != sig))
        changed.push_back(id);
      auto distance = [&](Vec p) {
        auto local = glm::abs(glm::vec2(p - o) - glm::vec2(64)) - glm::vec2(64);
        return glm::length(glm::max(local, glm::vec2(0)));
      };
      float d = distance(target), pred = distance(target + velocity * lead);
      auto sees = [&](const auto &f) {
        return f.intersectsAABB(o.x, o.y, 0, o.x + 128, o.y + 128, h);
      };
      bool visible = d <= radius && sees(current);
      if (!visible && !(pred <= radius && sees(future))) {
        if (d > radius)
          outside++;
        else
          culled++;
        continue;
      }
      float range = visible ? d : pred;
      int lod = range < nearLOD ? 0 : range < nearLOD * 2 ? 1 : 2;
      auto dir = folder / "regions" / id;
      check(fs::weakly_canonical(dir) == folder / "regions" / id,
            "unexpected region link");
      work.push_back({id, sig, lod, range, visible, {dir, r, h, lod}});
    }
    for (auto &[id, s] : hashes)
      if (!next.count(id))
        changed.push_back(id);
    hashes = std::move(next);
    std::sort(work.begin(), work.end(), [](auto &a, auto &b) {
      return a.visible != b.visible     ? a.visible > b.visible
             : a.distance != b.distance ? a.distance < b.distance
                                        : a.id < b.id;
    });
    std::map<std::string, size_t> priority;
    for (size_t i = 0; i < work.size(); i++)
      priority[work[i].id] = i;
    int evicted = 0, unloaded = 0, uploads = 0, loaded = 0, hits = 0,
        limited = 0;
    auto dropGPU = [&](Tile &t) {
      if (t.gpu) {
        gpu -= renderer.bytes(t.gpu);
        t.gpu.reset();
        evicted++;
      }
    };
    auto dropCPU = [&](Tile &t) {
      if (!t.mesh.empty()) {
        cpu -= t.cpuBytes();
        retire(std::move(t.mesh));
        t.mesh = Mesh{};
        unloaded++;
      }
    };
    for (auto it = tiles.begin(); it != tiles.end();) {
      auto &[id, t] = *it;
      if (!priority.count(id) || t.signature != work[priority[id]].signature ||
          t.lod != work[priority[id]].lod) {
        dropGPU(t);
        dropCPU(t);
        it = tiles.erase(it);
      } else
        ++it;
    }
    auto trim = [&](size_t first, uint64_t bytes, bool device) {
      auto enough = [&]() {
        return (device ? gpu : cpu) + bytes <= (device ? gpuLimit : cpuLimit);
      };
      for (size_t k = work.size(); k > first && !enough(); --k) {
        auto it = tiles.find(work[k - 1].id);
        if (it != tiles.end()) {
          if (device)
            dropGPU(it->second);
          else
            dropCPU(it->second);
        }
      }
      return enough();
    };
    trim(0, 0, true);
    trim(0, 0, false);
    bool settle = q.value("settle", true);
    int pending = 0;
    for (auto it = jobs.begin(); it != jobs.end();) {
      auto match = priority.find(it->first);
      if (match == priority.end() ||
          work[match->second].signature != it->second.signature ||
          work[match->second].lod != it->second.lod) {
        if (settle ||
            it->second.task.wait_for(0ms) == std::future_status::ready) {
          it = jobs.erase(it);
          continue;
        }
      }
      ++it;
    }
    auto enqueue = [&](const Plan &plan) {
      if (jobs.size() < 3 && !jobs.count(plan.id))
        jobs.emplace(plan.id,
                     Job{plan.signature, plan.lod,
                         std::async(std::launch::async, build, plan.req)});
    };
    std::vector<Geometry> draws;
    Json visible = Json::array(), prefetch = Json::array(),
         lods = Json::object();
    size_t nextJob = 0;
    uint64_t rectangles = 0;
    for (size_t i = 0; i < work.size(); i++) {
      while (nextJob < work.size() && jobs.size() < 3) {
        size_t j = nextJob++;
        auto &slot = tiles[work[j].id];
        if (!slot.gpu && slot.mesh.empty() && !slot.cost)
          enqueue(work[j]);
      }
      auto &plan = work[i];
      auto &tile = tiles[plan.id];
      tile.signature = plan.signature;
      tile.lod = plan.lod;
      if (!tile.gpu) {
        if (tile.mesh.empty()) {
          if (tile.cost &&
              (tile.cost > cpuLimit || !trim(i + 1, tile.cost, false))) {
            limited++;
            continue;
          }
          enqueue(plan);
          if (!jobs.count(plan.id) && settle) {
            // The priority pass can evict a previously cached lower-ranked
            // tile.
            auto spare = jobs.begin();
            jobs.erase(spare);
            enqueue(plan);
          }
          auto worker = jobs.find(plan.id);
          if (worker == jobs.end() ||
              worker->second.signature != plan.signature ||
              worker->second.lod != plan.lod ||
              (!settle && worker->second.task.wait_for(0ms) !=
                              std::future_status::ready)) {
            pending++;
            continue;
          }
          auto job = jobs.extract(worker);
          auto mesh = job.mapped().task.get();
          loaded++;
          uint64_t bytes = mesh.capacity() * sizeof(Quad);
          tile.cost = bytes;
          if (bytes > cpuLimit || !trim(i + 1, bytes, false)) {
            limited++;
            continue;
          }
          cpu += bytes;
          tile.mesh = std::move(mesh);
        }
        auto bytes = tile.mesh.size() * sizeof(Quad);
        if (bytes > gpuLimit || !trim(i + 1, bytes, true)) {
          limited++;
          continue;
        }
        tile.gpu = renderer.upload(tile.mesh, gpuLimit - gpu);
        if (!tile.gpu) {
          limited++;
          continue;
        }
        gpu += renderer.bytes(tile.gpu);
        uploads++;
      } else
        hits++;
      lods[plan.id] = plan.lod;
      if (plan.visible) {
        draws.push_back(tile.gpu);
        visible.push_back(plan.id);
        rectangles += renderer.count(tile.gpu);
      } else
        prefetch.push_back(plan.id);
    }
    glm::vec4 boxes[4]{};
    for (int i = 0; i < 2; ++i) {
      const char *key = i ? "edited" : "selection";
      if (q.contains(key)) {
        const auto &box = q.at(key);
        check(box.is_array() && box.size() == 2, "expected two box corners");
        boxes[2 * i] = glm::vec4(vec(box.at(0)), 1);
        boxes[2 * i + 1] = glm::vec4(vec(box.at(1)), 1);
      }
    }
    auto pixels = renderer.draw(matrix, draws, boxes);
    std::string png;
    auto callback = [](void *user, void *data, int size) {
      static_cast<std::string *>(user)->append(static_cast<char *>(data), size);
    };
    check(stbi_write_png_to_func(callback, &png, Renderer::width,
                                 Renderer::height, 4, pixels.data(),
                                 Renderer::width * 4) != 0,
          "PNG failed");
    publish(output / "frame.png", png);
    auto report = renderer.stats();
    report.update(Json{
        {"frame", ++sequence},
        {"atlas", folder.filename().string()},
        {"visible", visible},
        {"prefetch", prefetch},
        {"lod", lods},
        {"culled", culled},
        {"outside", outside},
        {"loaded", loaded},
        {"pending", pending},
        {"uploads", uploads},
        {"gpuHits", hits},
        {"evicted", evicted},
        {"unloaded", unloaded},
        {"changed", changed},
        {"limited", limited},
        {"cpuBytes", cpu},
        {"gpuBytes", gpu},
        {"cpuLimit", cpuLimit},
        {"gpuLimit", gpuLimit},
        {"quads", rectangles},
        {"ms", duration<double, std::milli>(Clock::now() - started).count()}});
    return report;
  }
};
} // namespace live

int main(int argc, char **argv) {
  using namespace live;
  try {
    check(argc == 3 || argc == 4,
          "usage: voxelier_live WORKSPACE PREVIEW [--watch]");
    bool watch = argc == 4;
    check(!watch || std::string(argv[3]) == "--watch", "unknown option");
    fs::path root = fs::canonical(argv[1]), out = argv[2];
    fs::create_directories(out);
    Runtime engine;
    std::string last;
    for (;;) {
      std::string line;
      try {
        if (watch) {
          std::this_thread::sleep_for(100ms);
          line = readFile(out / "camera.json");
        } else if (!std::getline(std::cin, line))
          break;
        auto q = Json::parse(line);
        if (q.value("stop", false))
          break;
        auto name = q.at("atlas").get<std::string>();
        check(std::regex_match(name, std::regex("[a-zA-Z][a-zA-Z0-9_-]{0,63}")),
              "invalid atlas name");
        auto folder = root / name;
        check(fs::canonical(folder) == folder &&
                  !fs::is_symlink(folder / "atlas.json"),
              "invalid atlas path");
        auto raw = readFile(folder / "atlas.json");
        if (watch && last == line + raw)
          continue;
        auto result = engine.frame(folder, Json::parse(raw), q, out);
        last = result["pending"] == 0 ? line + raw : "";
        publish(out / "frame.json", result.dump(2));
        std::cout << result.dump() << std::endl;
      } catch (std::exception &e) {
        std::cout << Json{{"error", e.what()}}.dump() << std::endl;
        if (watch)
          std::this_thread::sleep_for(500ms);
      }
    }
  } catch (std::exception &e) {
    std::cerr << e.what() << std::endl;
    return 1;
  }
}
