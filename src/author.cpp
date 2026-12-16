#include "scene.hpp"
#include "texture.hpp"
#include <algorithm>
#include <cmath>
#include <set>
namespace voxelier
{
namespace
{
const std::array<std::string, 4> names{"front", "right", "back", "left"};
void categoryCheck(const std::string &c)
{
    require(c == "character" || c == "building" || c == "plant" || c == "prop",
            "category must be character, building, plant or prop");
}
struct Tile
{
    int x, y, w, h, l, t, r, b;
    std::vector<int> raw, grid;
    int width() const
    {
        return r - l + 1;
    }
    int height() const
    {
        return b - t + 1;
    }
};
Tile segment(const ImageMap &image, int index)
{
    int w = image.w / 2, h = image.h / 2;
    Tile a{index % 2 * w, index / 2 * h, w, h, w, h, -1, -1};
    a.raw.assign(w * h, -1);
    auto pixel = [&](int x, int y) { return image.pixels.data() + 4 * ((a.y + y) * image.w + a.x + x); };
    // Estimate paper color per channel from the perimeter. Alpha is authoritative
    // for transparent sheets. Flat paper inside enclosed holes is empty too.
    Point paper{};
    int opaque = 0;
    for (int k = 0; k < 3; k++)
    {
        std::vector<int> samples;
        auto add = [&](int x, int y) {
            auto p = pixel(x, y);
            if (p[3] >= 128)
                samples.push_back(p[k]);
        };
        for (int x = 0; x < w; x++)
        {
            add(x, 0);
            add(x, h - 1);
        }
        for (int y = 0; y < h; y++)
        {
            add(0, y);
            add(w - 1, y);
        }
        opaque = int(samples.size());
        if (opaque)
        {
            std::sort(samples.begin(), samples.end());
            paper[k] = samples[opaque / 2];
        }
    }
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++)
        {
            auto p = pixel(x, y);
            if (p[3] < 128)
                continue;
            int d = 0;
            for (int k = 0; k < 3; k++)
            {
                int diff = int(p[k]) - paper[k];
                d += diff * diff;
            }
            if (opaque > w + h && d < 40 * 40)
                continue;
            a.raw[x + w * y] = p[0] + (p[1] << 8) + (p[2] << 16);
        }
    // Exclude isolated specks and boundary debris from the registration box.
    std::vector<int> queue;
    std::vector<bool> visited(w * h);
    int kept = 0;
    for (int i = 0; i < w * h; i++)
        if (!visited[i] && a.raw[i] >= 0)
        {
            queue.clear();
            queue.push_back(i);
            visited[i] = true;
            for (size_t j = 0; j < queue.size(); ++j)
            {
                int q = queue[j];
                for (int delta : {-1, 1, -w, w})
                {
                    int n = q + delta;
                    if (n < 0 || n >= w * h || std::abs(n % w - q % w) > 1 || visited[n] || a.raw[n] < 0)
                        continue;
                    visited[n] = true;
                    queue.push_back(n);
                }
            }
            if (int(queue.size()) < std::max(2, w * h / 500))
            {
                for (int q : queue)
                    a.raw[q] = -1;
                continue;
            }
            kept += int(queue.size());
            for (int q : queue)
            {
                a.l = std::min(a.l, q % w);
                a.r = std::max(a.r, q % w);
                a.t = std::min(a.t, q / w);
                a.b = std::max(a.b, q / w);
            }
        }
    require(kept > w * h / 100 && a.height() > 2 && a.width() > 2, "no usable object in " + names[index]);
    return a;
}
int sample(const Tile &a, int x, int z, int w, int h, bool normalized)
{
    int u = normalized ? a.l : 0, v = normalized ? a.t : 0;
    int width = normalized ? a.width() : a.w, height = normalized ? a.height() : a.h;
    int pos = 0;
    int sums[3]{};
    for (int dx = 0; dx < 3; dx++)
        for (int dy = 0; dy < 3; dy++)
        {
            int px = u + ((6 * x + 2 * dx + 1) * width) / (6 * w);
            int py = v + ((6 * (h - 1 - z) + 2 * dy + 1) * height) / (6 * h);
            int rgb = a.raw[px + a.w * py];
            if (rgb < 0)
                continue;
            ++pos;
            for (int k = 0; k < 3; k++)
                sums[k] += (rgb >> (8 * k)) & 255;
        }
    if (pos < 4)
        return -1;
    int rgb = 0;
    for (int k = 0; k < 3; k++)
        rgb |= (sums[k] / pos) << (8 * k);
    return rgb;
}
double overlap(const std::vector<int> &a, const std::vector<int> &b)
{
    int both = 0, either = 0;
    for (size_t i = 0; i < a.size(); ++i)
    {
        bool x = a[i] >= 0, y = b[i] >= 0;
        both += x && y;
        either += x || y;
    }
    return double(both) / std::max(1, either);
}
std::string semantic(const Model &m, const std::string &kind, Point p, int id)
{
    double x = (p[0] + .5) / m.size[0], z = (p[2] + .5) / m.size[2];
    auto c = m.rgba[id - 1];
    int r = c & 255, g = (c >> 8) & 255, b = (c >> 16) & 255;
    if (kind == "character")
    {
        if (z > .56)
            return "head";
        if (z < .24)
            return x < .5 ? "leftFoot" : "rightFoot";
        if (x < .21 || x > .79)
            return x < .5 ? "leftArm" : "rightArm";
        return "body";
    }
    if (kind == "building")
    {
        if (z > .88 && r < 175 && std::abs(g - b) < 35)
            return "chimney";
        if (z > .52 && (r > g * 1.4 || z > .79))
            return "roof";
        if (z < .11)
            return "base";
        if (b > r && g > r && z < .6)
            return "door";
        if (r > 180 && g > 115 && b < 115)
            return "window";
        return "walls";
    }
    if (kind == "plant")
    {
        if (z < .36)
            return "pot";
        if (z > .50 && r > g * 1.15 && r > b * .9 && r > 145)
            return "flowers";
        if (g > r && g > b)
            return "leaves";
        return "stem";
    }
    if (z > .78)
        return "handle";
    if (z < .19)
        return "base";
    if (z > .64 && b > r)
        return "cap";
    if (r > 190 && g > 105 && r > b * 1.4)
        return "light";
    return "frame";
}
Json parts(const Model &m, const std::string &kind)
{
    std::map<std::string, int> counts;
    for (auto &[p, id] : m.cells)
        ++counts[semantic(m, kind, p, id)];
    return counts;
}
// Unlit orthographic rendering in registered coordinates. Front and right
// see the lowest Y and highest X respectively. Back and left are already flipped.
struct RayHit
{
    Point p{};
    int depth = 256, count = 0;
};
using Frames = std::array<std::vector<RayHit>, 4>;
Frames renderRegistered(const Model &m)
{
    Frames f;
    auto [w, d, h] = m.size;
    for (int j = 0; j < 4; ++j)
        f[j].resize((j % 2 ? d : w) * h);
    for (auto &[p, id] : m.cells)
    {
        auto [x, y, z] = p;
        int depths[] = {y, w - 1 - x, d - 1 - y, x};
        for (int j = 0; j < 4; ++j)
        {
            auto &hit = f[j][j % 2 ? z * d + y : z * w + x];
            ++hit.count;
            if (depths[j] < hit.depth)
            {
                hit.depth = depths[j];
                hit.p = p;
            }
        }
    }
    return f;
}
int difference(int a, int b)
{
    int sum = 0;
    for (int k = 0; k < 24; k += 8)
        sum += std::abs(((a >> k) & 255) - ((b >> k) & 255));
    return sum;
}
struct Evidence
{
    std::vector<int> colors;
    bool thick = true;
};
using Observations = std::map<Point, Evidence>;
Observations visible(const Frames &frames, const std::vector<Tile> &tiles)
{
    Observations points;
    for (int j = 0; j < 4; ++j)
        for (size_t i = 0; i < frames[j].size(); ++i)
        {
            auto &hit = frames[j][i];
            if (!hit.count)
                continue;
            auto &p = points[hit.p];
            p.thick &= hit.count > 2;
            int c = tiles[j].grid[i];
            if (c >= 0)
                p.colors.push_back(c);
        }
    return points;
}
Json measure(const Model &m, const Frames &frames, const std::vector<Tile> &tiles)
{
    Json report;
    double total = 0;
    for (int j = 0; j < 4; ++j)
    {
        int n = 0, error = 0;
        for (size_t i = 0; i < frames[j].size(); ++i)
        {
            auto &hit = frames[j][i];
            int target = tiles[j].grid[i];
            if (target < 0 || !hit.count)
                continue;
            ++n;
            error += difference(m.rgba[m.cells.at(hit.p) - 1] & 0xffffff, target);
        }
        double mae = n ? double(error) / (3 * n) : 255.;
        report["views"][names[j]] = mae;
        total += mae;
    }
    report["rgbMAE"] = total / 4;
    return report;
}
void fitSurfaces(Model &m, const std::vector<Tile> &tiles, int steps, Json &report)
{
    auto frames = renderRegistered(m);
    auto current = measure(m, frames, tiles);
    auto &trace = report["feedback"];
    trace["before"] = current;
    trace["trials"] = Json::array();
    std::set<int> palette;
    for (auto &[p, id] : m.cells)
        palette.insert(id);
    int accepted = 0;
    for (int pass = 0; pass < steps; ++pass)
    {
        auto observations = visible(frames, tiles);
        bool improved = false;
        for (std::string mode : {"corners", "supported", "paint", "single"})
        {
            bool carve = mode == "corners" || mode == "supported";
            Model candidate = m;
            int removed = 0, painted = 0;
            if (carve)
            {
                // Resolve conflicting projections by exposing separate surfaces.
                // Only shave convex corners with solid support behind both faces.
                for (auto &[p, e] : observations)
                {
                    if (!e.thick || e.colors.size() != 2 || difference(e.colors[0], e.colors[1]) < 96)
                        continue;
                    int neighbors[2]{};
                    bool supported = true;
                    for (int axis : {0, 1})
                        for (int dir : {-1, 1})
                        {
                            Point q = p;
                            q[axis] += dir;
                            if (candidate.cells.contains(q))
                            {
                                ++neighbors[axis];
                                // Moving along X exposes a side ray, moving along Y a front/back ray.
                                int view = axis == 0 ? (dir > 0 ? 3 : 1) : (dir > 0 ? 0 : 2);
                                int target = tiles[view].grid[p[2] * m.size[1 - axis] + p[1 - axis]];
                                if (auto it = observations.find(q); it != observations.end())
                                    for (int c : it->second.colors)
                                        if (target < 0 || difference(c, target) > 48)
                                            supported = false;
                            }
                        }
                    if (neighbors[0] == 1 && neighbors[1] == 1 && (mode != "supported" || supported))
                    {
                        candidate.cells.erase(p);
                        ++removed;
                    }
                }
                if (!removed)
                    continue;
            }
            auto next = carve ? renderRegistered(candidate) : frames;
            bool valid = true;
            for (int j = 0; j < 4; ++j)
                for (size_t i = 0; i < frames[j].size(); ++i)
                    if (bool(frames[j][i].count) != bool(next[j][i].count))
                        valid = false;
            auto evidence = carve ? visible(next, tiles) : observations;
            for (auto &[p, e] : evidence)
            {
                if (e.colors.empty() || (mode == "single" && e.colors.size() > 1))
                    continue;
                auto &id = candidate.cells.at(p);
                int old = id;
                auto loss = [&](int k) {
                    int err = 0;
                    for (int c : e.colors)
                        err += difference(c, candidate.rgba[k - 1] & 0xffffff);
                    return err;
                };
                int best = loss(id);
                for (int k : palette)
                {
                    int score = loss(k);
                    if (score < best)
                    {
                        best = score;
                        id = k;
                    }
                }
                painted += id != old;
            }
            auto score = measure(candidate, next, tiles);
            bool better = score["rgbMAE"].get<double>() + 1e-6 < current["rgbMAE"].get<double>();
            for (auto &name : names)
                if (score["views"][name] > current["views"][name])
                    better = false;
            if (valid && better && carve)
            {
                Assembly check;
                check.model = std::move(candidate);
                auto info = analyze(check);
                candidate = std::move(check.model);
                valid = info["components"] == 1 && info["floating"] == 0;
            }
            bool take = valid && better;
            trace["trials"].push_back({{"mode", mode},
                                       {"pass", pass + 1},
                                       {"removed", removed},
                                       {"repainted", painted},
                                       {"score", score},
                                       {"accepted", take},
                                       {"reason", !valid    ? "geometry"
                                                  : !better ? "no_pareto_gain"
                                                            : "improved"}});
            if (take)
            {
                ++accepted;
                improved = true;
                m = std::move(candidate);
                frames = std::move(next);
                current = score;
                break;
            }
        }
        if (!improved)
            break;
    }
    trace["after"] = current;
    trace["accepted"] = accepted;
}
void suggest(Model &m, const std::string &kind, Json &report)
{
    std::set<int> used;
    for (auto &[p, id] : m.cells)
        used.insert(id);
    Json hints = Json::array();
    for (int id : used)
    {
        auto c = m.rgba[id - 1];
        int r = c & 255, g = (c >> 8) & 255, b = (c >> 16) & 255;
        std::string mat = "diffuse";
        if ((kind == "prop" || kind == "building" || kind == "character") && r > 215 && g > 150 && b < 125)
            mat = "emit";
        else if ((kind == "character" || kind == "prop") && ((b > r && b > g * .9) || (r > g * 1.2 && g > b * 1.25)))
            mat = "metal";
        if (mat == "emit")
            m.materials[id] = {{"_type", "_emit"}, {"_emit", "0.25"}, {"_flux", "0"}};
        if (mat == "metal")
            m.materials[id] = {{"_type", "_metal"}, {"_metal", "1"}, {"_rough", "0.55"}};
        hints.push_back({{"id", id}, {"rgb", {r, g, b}}, {"type", mat}});
    }
    report["materials"] = hints;
}
} // namespace
Json extractPart(Model &m, const std::string &kind, const std::string &label)
{
    categoryCheck(kind);
    auto labels = parts(m, kind);
    if (label != "all")
    {
        require(labels.contains(label), "unknown part; use all to list labels");
        std::erase_if(m.cells, [&](auto &pair) { return semantic(m, kind, pair.first, pair.second) != label; });
    }
    return {{"parts", labels}, {"voxels", m.cells.size()}};
}
Json author(const std::filesystem::path &file, const std::string &kind, int edge, Model &m, int steps)
{
    categoryCheck(kind);
    require(edge >= 16 && edge <= 96, "edge must be 16..96");
    size_t budget = 16777216;
    auto bytes = sibling(file, file.filename().string());
    auto im = decodeMap(reinterpret_cast<const unsigned char *>(bytes.data()), bytes.size(), budget);
    require(im->w >= 32 && im->h >= 32 && im->w % 2 == 0 && im->h % 2 == 0,
            "expected a 2x2 turnaround with even dimensions");
    std::vector<Tile> tiles;
    Json report;
    for (int i = 0; i < 4; i++)
    {
        auto &a = tiles.emplace_back(segment(*im, i));
        report["crop"][names[i]] = {a.l, a.t, a.r, a.b};
    }
    double ratios[2]{};
    for (int j = 0; j < 2; j++)
        for (int i : {j, j + 2})
            ratios[j] += .5 * tiles[i].width() / tiles[i].height();
    int h = std::max(4, int(std::round(edge / std::max({1., ratios[0], ratios[1]}))));
    int w = std::clamp(int(std::round(h * ratios[0])), 3, edge),
        d = std::clamp(int(std::round(h * ratios[1])), 3, edge);
    m.size = {w, d, h};
    report["size"] = m.size;
    std::array<std::vector<int>, 2> mask;
    int inferred = 0;
    for (int j = 0; j < 2; j++)
    {
        int width = j ? d : w;
        std::vector<int> original[2];
        for (int k = 0; k < 2; k++)
        {
            auto &tile = tiles[j + 2 * k];
            for (int z = 0; z < h; z++)
                for (int x = 0; x < width; x++)
                {
                    int u = k ? width - x - 1 : x;
                    original[k].push_back(sample(tile, u, z, width, h, false));
                    tile.grid.push_back(sample(tile, u, z, width, h, true));
                }
        }
        auto &a = tiles[j].grid;
        auto &b = tiles[j + 2].grid;
        auto &out = mask[j];
        out.assign(width * h, -1);
        report["opposite"][names[j]] = {{"rawIoU", overlap(original[0], original[1])}, {"alignedIoU", overlap(a, b)}};
        // Fill a disputed silhouette only when the other view supports a nearby
        // sample, or a view is wholly occluded on this scan line.
        for (int z = 0; z < h; z++)
        {
            int occupied[2]{};
            for (int x = 0; x < width; ++x)
            {
                int i = z * width + x;
                occupied[0] += a[i] >= 0;
                occupied[1] += b[i] >= 0;
            }
            for (int x = 0; x < width; x++)
            {
                int i = z * width + x;
                if (a[i] >= 0 && b[i] >= 0)
                {
                    out[i] = a[i];
                    continue;
                }
                if (a[i] < 0 && b[i] < 0)
                    continue;
                auto &other = a[i] >= 0 ? b : a;
                bool near = occupied[0] == 0 || occupied[1] == 0;
                for (int dx = -2; dx <= 2; dx++)
                    if (x + dx >= 0 && x + dx < width && other[i + dx] >= 0)
                        near = true;
                if (near)
                {
                    out[i] = std::max(a[i], b[i]);
                    ++inferred;
                }
            }
        }
        // Bridge a single missing row, preserving larger openings.
        auto old = out;
        for (int i = width; i < width * (h - 1); i++)
            if ((a[i] >= 0 || b[i] >= 0) && out[i] < 0 && old[i - width] >= 0 && old[i + width] >= 0)
            {
                out[i] = old[i - width];
                ++inferred;
            }
    }
    report["inferredPixels"] = inferred;
    int fallback = 0;
    for (int z = 0; z < h; z++)
    {
        auto span = [&](int j, int n) {
            int l = n, r = -1;
            for (int x = 0; x < n; x++)
                if (mask[j][z * n + x] >= 0)
                {
                    l = std::min(l, x);
                    r = x;
                }
            return std::pair(l, r);
        };
        auto [xl, xr] = span(0, w);
        auto [yl, yr] = span(1, d);
        for (int y = yl; y <= yr; y++)
            for (int x = xl; x <= xr; x++)
            {
                int ix = z * w + x, iy = z * d + y;
                if (mask[0][ix] < 0 || mask[1][iy] < 0)
                    continue;
                double u = (2. * x - xl - xr) / (xr - xl + 1), v = (2. * y - yl - yr) / (yr - yl + 1);
                if ((kind == "plant" || kind == "character") && std::pow(u, 4) + std::pow(v, 4) > 1.02)
                    continue;
                int distance[4] = {y - yl, xr - x, yr - y, x - xl};
                int color = -1, best = 1000;
                for (int i = 0; i < 4; i++)
                {
                    int c = tiles[i].grid[i % 2 ? iy : ix];
                    if (c >= 0 && distance[i] < best)
                    {
                        color = c;
                        best = distance[i];
                    }
                }
                if (color < 0)
                {
                    color = mask[0][ix];
                    ++fallback;
                }
                m.cells[{x, y, z}] = color;
            }
    }
    require(!m.cells.empty(), "inconsistent turnaround; no shared volume");
    report["fallbackVoxels"] = fallback;
    indexColors(m, 32);
    if (steps)
        fitSurfaces(m, tiles, steps, report);
    suggest(m, kind, report);
    report["parts"] = parts(m, kind);
    report["voxels"] = m.cells.size();
    // Compare to the four registered masks BEFORE fusion, never to our own target.
    double total = 0;
    for (int j = 0; j < 4; j++)
    {
        int n = j % 2 ? d : w;
        std::vector<int> observed(n * h, -1);
        for (auto &[p, id] : m.cells)
            observed[p[2] * n + p[j % 2]] = id;
        auto value = overlap(tiles[j].grid, observed);
        report["viewIoU"][names[j]] = value;
        total += value;
    }
    report["meanIoU"] = total / 4;
    return report;
}
} // namespace voxelier
