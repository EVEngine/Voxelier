#include "render.hpp"
#include "graphics/PathTracing.h"
#include "voxelier/model.hpp"
#include <algorithm>
#include <atomic>
#include <cerrno>
#include <charconv>
#include <cmath>
#include <cstdlib>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <sstream>
#include <string>
#include <thread>
#include <type_traits>
// PNG implementation shared with the orthographic view exporter.
#define STBI_WRITE_NO_STDIO
#include <stb/stb_image_write.h>
namespace voxelier
{
namespace
{
using namespace glm;
namespace fs = std::filesystem;
struct Tracer
{
    const Params &p;
    const std::vector<uint32_t> &grid;
    const std::vector<vec4> &data;
#include "trace.inc"
};
void cpuRender(const Scene &scene, Pixels &pixels, int samples)
{
    std::atomic<int> row = 0;
    std::vector<std::thread> workers;
    auto join = [&] {
        for (auto &worker : workers)
            if (worker.joinable())
                worker.join();
    };
    try
    {
        for (unsigned i = 0; i < std::clamp(std::thread::hardware_concurrency(), 1u, 24u); i++)
            workers.emplace_back([&] {
                Tracer tracer{scene.p, scene.grid, scene.data, 0};
                int n = scene.p.dims.w;
                for (int y = row++; y < n; y = row++)
                    for (int x = 0; x < n; x++)
                    {
                        vec3 sum(0);
                        int covered = 0;
                        for (int s = 0; s < samples; s++)
                        {
                            sum += tracer.samplePixel(x, y, s);
                            if (tracer.guide > 0)
                                ++covered;
                        }
                        if (scene.p.atmosphere.w > 0)
                        {
                            tracer.guide = float(covered) / samples;
                            if (covered)
                                sum *= float(samples) / covered;
                        }
                        pixels[y * n + x] = vec4(sum, tracer.guide);
                    }
            });
    }
    catch (...)
    {
        join();
        throw;
    }
    join();
}
template <class T> T number(std::string_view value, T lo, T hi)
{
    T v{};
    const char *begin = value.data();
    const char *end = begin + value.size();
    if constexpr (std::is_floating_point_v<T>)
    {
        std::string text(value);
        char *parsed = nullptr;
        errno = 0;
        v = T(std::strtod(text.c_str(), &parsed));
        if (parsed != text.c_str() + text.size() || errno == ERANGE || !std::isfinite(v) || !(v >= lo && v <= hi))
            throw std::runtime_error("invalid render value: " + std::string(value));
    }
    else
    {
        auto result = std::from_chars(begin, end, v);
        if (result.ec != std::errc{} || result.ptr != end || !(v >= lo && v <= hi))
            throw std::runtime_error("invalid render value: " + std::string(value));
    }
    return v;
}
struct Options
{
    bool denoise = true;
    int size = 512, samples = 0;
    float fog = 0, warmth = 0, azimuth = 0;
    float bloom = 0.085f;
    float sun = 1.35f, sky = 0.56f, exposure = 1;
    std::string renderer = "preview", device = "auto", views = "iso", output;
};
Scene prepare(const Model &model, const Options &opt)
{
    Scene scene;
    auto [w, h, z] = model.size;
    scene.p.atmosphere = {opt.fog, opt.warmth, radians(opt.azimuth), 0};
    scene.p.dims = {w, h, z, opt.size};
    scene.p.pass = {0, 0, opt.renderer == "preview" ? 4 : 8, 0};
    scene.grid.resize(w * h * z);
    for (auto &[q, id] : model.cells)
        scene.grid[q[0] + w * (q[1] + q[2] * h)] = id;
    scene.data.resize(512);
    scene.data[0] = vec4(0.38f, 0.44f, 0.52f, 1.0f);
    for (int id = 1; id <= 255; id++)
    {
        auto c = model.rgba[id - 1];
        eve::graphics::PathMaterial mat;
        mat.baseColor = pow(vec3(c & 255, (c >> 8) & 255, (c >> 16) & 255) / 255.0f, vec3(2.2f));
        float glass = 0;
        auto found = model.materials.find(id);
        if (found != model.materials.end())
        {
            auto &m = found->second;
            auto read = [&](const char *key, float fallback) {
                return m.contains(key) ? number(m.at(key), 0.f, 100.f) : fallback;
            };
            auto type = m.contains("_type") ? m.at("_type") : "_diffuse";
            mat.roughness = std::clamp(read("_rough", 0.15f), 0.f, 1.f);
            if (type == "_emit")
                mat.emission = mat.baseColor * read("_emit", 1.f) * std::exp2(std::min(read("_flux", 0.f), 8.f) + 2.f);
            if (type == "_metal")
                mat.metallic = std::clamp(read("_metal", 1.f), 0.f, 1.f);
            if (type == "_glass")
                glass = std::clamp(read("_ri", 1.f + read("_ior", .5f)), 1.f, 2.5f);
        }
        scene.data[2 * id] = vec4(mat.baseColor, mat.roughness);
        scene.data[2 * id + 1] = vec4(mat.emission, glass ? -glass : mat.metallic);
    }
    for (auto &[q, id] : model.cells)
    {
        if (length(vec3(scene.data[id * 2 + 1])) == 0)
            continue;
        for (int face = 0; face < 6; face++)
        {
            auto neighbor = q;
            int axis = face / 2, sign = face % 2 ? -1 : 1;
            neighbor[axis] += sign;
            if (model.cells.contains(neighbor))
                continue;
            vec3 pos = vec3(q[0], q[1], q[2]) + 0.5f;
            pos[axis] += 0.5f * sign;
            scene.data.emplace_back(pos, float(id * 6 + face));
            ++scene.p.pass.w;
        }
    }
    return scene;
}
void camera(Scene &scene, const Model &m, const Options &opt, const std::string &name)
{
    static const std::map<std::string, vec3> views = {
        {"iso", {-1, 1, -1}},  {"front", {0, 1, 0}}, {"back", {0, -1, 0}},  {"left", {1, 0, 0}},
        {"right", {-1, 0, 0}}, {"top", {0, 0, -1}},  {"bottom", {0, 0, 1}}, {"three-quarter", {-0.6f, 1, -0.53f}}};
    if (!views.contains(name))
        throw std::runtime_error("unknown view: " + name);
    auto d = normalize(views.at(name));
    auto right = normalize(cross(d, abs(d.z) > 0.99f ? vec3(0, 1, 0) : vec3(0, 0, 1)));
    auto up = cross(right, d);
    vec2 lo(1e5f), hi(-1e5f);
    for (auto &[p, id] : m.cells)
    {
        vec3 pos = vec3(p[0], p[1], p[2]) + 0.5f;
        vec2 pt(dot(pos, right), dot(pos, up));
        lo = min(lo, pt);
        hi = max(hi, pt);
    }
    auto mid = (lo + hi) * 0.5f;
    vec2 extent = hi - lo + vec2(dot(abs(right), vec3(1)), dot(abs(up), vec3(1)));
    scene.p.center = vec4(right * mid.x + up * mid.y, max(extent.x, extent.y) * 1.16f);
    scene.p.right = vec4(right, opt.sky);
    scene.p.up = vec4(up, opt.renderer == "preview" ? 6.f : 0.f);
    scene.p.toward = vec4(d, opt.sun);
}
// Two edge-aware passes in linear light. W holds the first-hit material and face.
void filter(Pixels &pixels, const Options &opt)
{
    int n = opt.size;
    Pixels scratch(pixels.size());
    for (int step : {1, 2})
    {
        for (int y = 0; y < n; y++)
            for (int x = 0; x < n; x++)
            {
                auto &center = pixels[y * n + x];
                vec3 sum(0);
                float total = 0;
                for (int dy = -1; dy <= 1; dy++)
                    for (int dx = -1; dx <= 1; dx++)
                    {
                        int xx = x + step * dx, yy = y + step * dy;
                        if (xx < 0 || yy < 0 || xx >= n || yy >= n)
                            continue;
                        auto &other = pixels[yy * n + xx];
                        if (other.w != center.w)
                            continue;
                        float weight = float((dx ? 1 : 2) * (dy ? 1 : 2));
                        float lum = dot(vec3(other), vec3(0.2126f, 0.7152f, 0.0722f));
                        float diff = length(vec3(other - center)) / (opt.samples * 0.20f + lum);
                        if (step == 2)
                            weight /= 1.f + diff * diff * 4.f;
                        sum += vec3(other) * weight;
                        total += weight;
                    }
                scratch[y * n + x] = vec4(sum / total, center.w);
            }
        scratch.swap(pixels);
    }
}
// Diffuse only highlights, before tone mapping. Separable running sums keep
// the cost independent of the blur radius.
void glow(Pixels &pixels, const Options &opt)
{
    const int n = opt.size;
    Pixels a(pixels.size()), b(pixels.size());
    for (size_t i = 0; i < a.size(); i++)
    {
        vec3 v = vec3(pixels[i]);
        float peak = max(v.r, max(v.g, v.b));
        float threshold = 1.5f * opt.samples / opt.exposure;
        a[i] = vec4(v * max(0.f, 1.f - threshold / max(peak, 0.0001f)), 0);
    }
    auto blur = [&](int r, int stride, int advance) {
        for (int y = 0; y < n; y++)
        {
            vec4 sum(0);
            auto at = [&](int x) { return y * advance + x * stride; };
            for (int j = 0; j < r; j++)
                sum += a[at(j)];
            for (int x = 0; x < n; x++)
            {
                if (x + r < n)
                    sum += a[at(x + r)];
                if (x > r)
                    sum -= a[at(x - r - 1)];
                b[at(x)] = sum / float(2 * r + 1);
            }
        }
        a.swap(b);
    };
    for (int scale : {120, 36})
    {
        int r = std::max(1, n / scale);
        for (int pass = 0; pass < 2; pass++)
        {
            blur(r, 1, n);
            blur(r, n, 1);
        }
        for (size_t i = 0; i < a.size(); i++)
            pixels[i] += a[i] * (opt.bloom * 0.5f);
    }
}
std::vector<unsigned char> tone(const Pixels &pixels, const Options &opt)
{
    std::vector<unsigned char> bytes;
    bytes.reserve(3 * pixels.size());
    for (auto &pixel : pixels)
    {
        vec3 c = vec3(pixel) * (opt.exposure / opt.samples);
        for (int k = 0; k < 3; k++)
        {
            if (!std::isfinite(c[k]))
                throw std::runtime_error("non-finite radiance");
            float v = c[k];
            float mapped = (v * (2.51f * v + 0.03f)) / (v * (2.43f * v + 0.59f) + 0.14f);
            bytes.push_back(
                static_cast<unsigned char>(255 * std::pow(std::clamp(mapped, 0.f, 1.f), 1.f / 2.2f) + 0.5f));
        }
    }

    return bytes;
}
void png(std::ostream &file, const Pixels &pixels, const Options &opt)
{
    auto bytes = tone(pixels, opt);
    auto write = [](void *f, void *b, int n) { static_cast<std::ostream *>(f)->write(static_cast<char *>(b), n); };
    if (!file || !stbi_write_png_to_func(write, static_cast<std::ostream *>(&file), opt.size, opt.size, 3, bytes.data(),
                                         opt.size * 3))
        throw std::runtime_error("cannot write PNG");

    if (!file)
        throw std::runtime_error("PNG write failed");
}
} // namespace
std::string sprites(const std::vector<Model> &frames, const std::string &view, int size, int columns)
{
    int rows = (int(frames.size()) + columns - 1) / columns;
    int w = columns * size, h = rows * size;
    if (w > 8192 || h > 8192 || w * h > 16777216)
        throw std::runtime_error("atlas too large");
    Options opt;
    opt.size = size;
    opt.samples = 8;
    Model bounds;
    for (auto &m : frames)
        bounds.cells.insert(m.cells.begin(), m.cells.end());
    std::vector<unsigned char> rgba(size_t(w) * h * 4);
    for (int i = 0; i < int(frames.size()); i++)
    {
        auto scene = prepare(frames[i], opt);
        camera(scene, bounds, opt, view);
        scene.p.atmosphere.w = 1;
        Pixels pixels(size * size);
        cpuRender(scene, pixels, opt.samples);
        auto rgb = tone(pixels, opt);
        for (int y = 0; y < size; y++)
            for (int x = 0; x < size; x++)
            {
                int j = y * size + x, k = ((i / columns * size + y) * w + i % columns * size + x) * 4;
                for (int c = 0; c < 3; c++)
                    rgba[k + c] = rgb[j * 3 + c];
                rgba[k + 3] = static_cast<unsigned char>(pixels[j].w * 255 + .5f);
            }
    }
    std::string bytes;
    auto write = [](void *f, void *b, int n) { static_cast<std::string *>(f)->append(static_cast<char *>(b), n); };
    if (!stbi_write_png_to_func(write, &bytes, w, h, 4, rgba.data(), w * 4))
        throw std::runtime_error("cannot encode sheet");
    return bytes;
}
std::string preview(const Model &model, const std::string &view, const std::map<std::string, float> &light)
{
    Options opt;
    opt.size = 320;
    opt.samples = 8;
    if (!light.empty())
    {
        opt.samples = 16;
        opt.renderer = "pathtrace";
        opt.fog = light.at("fog");
        opt.warmth = light.at("warmth");
        opt.azimuth = light.at("azimuth");
        opt.sun = light.at("sun");
        opt.sky = light.at("sky");
    }
    auto scene = prepare(model, opt);
    camera(scene, model, opt, view);
    Pixels pixels(opt.size * opt.size);
    cpuRender(scene, pixels, opt.samples);
    filter(pixels, opt);
    glow(pixels, opt);
    std::ostringstream stream;
    png(stream, pixels, opt);
    return stream.str();
}
int render(int argc, char **argv)
{
    Options opt;
    if (argc < 5 || argc % 2 == 0)
        throw std::runtime_error("render input.vox --output image.png [--views iso,front]");
    for (int i = 3; i < argc; i += 2)
    {
        std::string key = argv[i], value = argv[i + 1];
        if (key == "--size")
            opt.size = number(value, 16, 2048);
        else if (key == "--samples")
            opt.samples = number(value, 1, 4096);
        else if (key == "--exposure")
            opt.exposure = number(value, 0.01f, 16.f);
        else if (key == "--denoise" && (value == "on" || value == "off"))
            opt.denoise = value == "on";
        else if (key == "--bloom")
            opt.bloom = number(value, 0.f, 1.f);
        else if (key == "--fog")
            opt.fog = number(value, 0.f, 1.f);
        else if (key == "--warmth")
            opt.warmth = number(value, 0.f, 1.f);
        else if (key == "--azimuth")
            opt.azimuth = number(value, -360.f, 360.f);
        else if (key == "--sun")
            opt.sun = number(value, 0.f, 16.f);
        else if (key == "--sky")
            opt.sky = number(value, 0.f, 16.f);
        else if (key == "--renderer")
            opt.renderer = value;
        else if (key == "--device")
            opt.device = value;
        else if (key == "--views" || key == "--view")
            opt.views = value;
        else if (key == "--output")
            opt.output = value;
        else
            throw std::runtime_error("unknown render option: " + key);
    }
    if (opt.renderer != "pathtrace" && opt.renderer != "preview")
        throw std::runtime_error("choose preview or pathtrace");
    if (opt.device != "cpu" && opt.device != "gpu" && opt.device != "auto")
        throw std::runtime_error("choose cpu, gpu or auto");
    if (!opt.samples)
        opt.samples = opt.renderer == "preview" ? 8 : 64;
    if (opt.output.empty() || opt.views.empty() || opt.views.back() == ',')
        throw std::runtime_error("missing output or view");
    std::ifstream file(argv[2], std::ios::binary);
    if (!file)
        throw std::runtime_error("cannot open VOX");
    auto m = read_vox(file);
    auto scene = prepare(m, opt);
    std::vector<std::pair<std::string, fs::path>> jobs;
    std::istringstream list(opt.views);
    std::set<std::string> seen;
    for (std::string view; std::getline(list, view, ',');)
    {
        camera(scene, m, opt, view);
        if (!seen.insert(view).second)
            throw std::runtime_error("duplicate view");
        fs::path path = opt.output;
        if (path.extension() != ".png")
            throw std::runtime_error("expected .png output");
        if (opt.views.find(',') != std::string::npos)
            path = path.parent_path() / (path.stem().string() + "-" + view + ".png");
        if (fs::exists(fs::symlink_status(path)))
            throw std::runtime_error("output exists: " + path.string());
        jobs.emplace_back(view, path);
    }
    bool gpu = opt.device != "cpu";
    for (auto &[view, path] : jobs)
    {
        camera(scene, m, opt, view);
        Pixels pixels(opt.size * opt.size);
        if (gpu)
        {
            try
            {
#ifdef VOXELIER_VULKAN
                auto device = gpuRender(scene, pixels, opt.samples);
                std::cerr << "Vulkan: " << device << "\n";
#else
                throw std::runtime_error("Vulkan not compiled");
#endif
            }
            catch (const std::exception &e)
            {
                if (opt.device == "gpu")
                    throw;
                std::cerr << e.what() << ", using CPU\n";
                gpu = false;
            }
        }
        if (!gpu)
            cpuRender(scene, pixels, opt.samples);
        if (opt.denoise)
            filter(pixels, opt);
        if (opt.bloom > 0)
            glow(pixels, opt);
        std::ofstream file(path, std::ios::binary);
        png(file, pixels, opt);
        file.close();
        if (!file)
            throw std::runtime_error("PNG write failed");
    }
    std::cout << "{\"renderer\":\"" << opt.renderer << "\",\"device\":\"" << (gpu ? "gpu" : "cpu")
              << "\",\"size\":" << opt.size << ",\"samples\":" << opt.samples << ",\"views\":" << jobs.size() << "}\n";
    return 0;
}
} // namespace voxelier
