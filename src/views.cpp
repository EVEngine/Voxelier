#include "scene.hpp"
#include "texture.hpp"
#include <algorithm>
#include <cmath>
#include <set>
#define STB_IMAGE_WRITE_IMPLEMENTATION
#define STBI_WRITE_NO_STDIO
#include <stb/stb_image_write.h>
namespace voxelier
{
namespace
{
using Bytes = std::vector<unsigned char>;
std::string encode(const ImageMap &map)
{
    std::string bytes;
    auto write = [](void *p, void *b, int n) { static_cast<std::string *>(p)->append(static_cast<char *>(b), n); };
    require(stbi_write_png_to_func(write, &bytes, map.w, map.h, 4, map.pixels.data(), map.w * 4) != 0,
            "PNG encoding failed");
    return bytes;
}
ImageMap loadMap(const std::filesystem::path &path, size_t &budget)
{
    auto bytes = sibling(path, path.filename().string());
    auto m = decodeMap(reinterpret_cast<const unsigned char *>(bytes.data()), bytes.size(), budget);
    return std::move(*m);
}
void separate(ImageMap &im, int tolerance)
{
    // Use the medoid of four opaque corners. Flood only matching border-connected pixels.
    auto &bytes = im.pixels;
    int w = im.w, h = im.h;
    auto distance = [&](int a, int b) {
        int sum = 0;
        for (int k = 0; k < 3; ++k)
        {
            int d = bytes[a * 4 + k] - bytes[b * 4 + k];
            sum += d * d;
        }
        return sum;
    };
    std::array<int, 4> corners{0, w - 1, w * (h - 1), w * h - 1};
    for (int i : corners)
        if (bytes[4 * i + 3] < 128)
            return;
    int bg = 0, score = 1000000;
    for (auto i : corners)
    {
        int cost = 0;
        for (auto j : corners)
            cost += distance(i, j);
        if (cost < score)
        {
            score = cost;
            bg = i;
        }
    }
    std::vector<int> q;
    auto visit = [&](int p) {
        if (bytes[4 * p + 3] && distance(bg, p) <= tolerance * tolerance)
        {
            bytes[4 * p + 3] = 0;
            q.push_back(p);
        }
    };
    for (int x = 0; x < w; ++x)
    {
        visit(x);
        visit(x + w * (h - 1));
    }
    for (int y = 0; y < h; ++y)
    {
        visit(y * w);
        visit(y * w + w - 1);
    }
    for (size_t i = 0; i < q.size(); i++)
    {
        int p = q[i];
        if (p % w)
            visit(p - 1);
        if (p % w != w - 1)
            visit(p + 1);
        if (p >= w)
            visit(p - w);
        if (p < w * (h - 1))
            visit(p + w);
    }
    require(q.size() < size_t(w * h), "background removal left no foreground; reduce tolerance");
}
// Signed 1-based axes: image right, image up, camera forward.
const std::map<std::string, Point> axes = {{"front", {1, 3, 2}}, {"back", {-1, 3, -2}}, {"right", {2, 3, -1}},
                                           {"left", {-2, 3, 1}}, {"top", {1, 2, -3}},   {"bottom", {-1, 2, 3}}};
struct Ray
{
    int rgb = -1, depth = -1, actual = 256;
};
struct View
{
    std::string name;
    Point axis, dims;
    int w, h, length;
    std::vector<Ray> rays;
    View(const std::string &label, Point size) : name(label), axis(axes.at(label)), dims(size)
    {
        w = extent(0);
        h = extent(1);
        length = extent(2);
        rays.resize(w * h);
    }
    int extent(int i) const
    {
        return dims[std::abs(axis[i]) - 1];
    }
    int coord(Point p, int i) const
    {
        int x = p[std::abs(axis[i]) - 1];
        return axis[i] > 0 ? x : extent(i) - 1 - x;
    }
    int index(Point p) const
    {
        return coord(p, 0) + w * (h - 1 - coord(p, 1));
    }
    void project(const Model &m)
    {
        for (auto &r : rays)
            r.actual = 256;
        for (auto &[p, id] : m.cells)
        {
            auto &r = rays[index(p)];
            r.actual = std::min(r.actual, coord(p, 2));
        }
    }
    void read(const Json &spec, const std::filesystem::path &root, size_t &budget)
    {
        require(spec.is_object(), "view must be an object");
        for (auto &[k, v] : spec.items())
            require(k == "image" || k == "depth" || k == "tolerance", "unknown view option " + k);
        auto input = [&](std::string key) {
            auto file = spec.at(key).get<std::string>();
            std::filesystem::path leaf = file;
            require(!leaf.has_parent_path() && !leaf.has_root_path() &&
                        file.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.") ==
                            std::string::npos,
                    "expected simple image filename");
            require(file.ends_with(".png") || file.ends_with(".jpg") || file.ends_with(".jpeg"),
                    "expected PNG or JPEG");
            return loadMap(root / leaf, budget);
        };
        auto img = input("image");
        if (spec.contains("tolerance"))
            separate(img, integer(spec.at("tolerance"), 0, 255));
        ImageMap depth{};
        bool has = spec.contains("depth");
        if (has)
        {
            depth = input("depth");
            require(depth.w == img.w && depth.h == img.h, "depth and color image sizes differ");
        }
        size_t count = 0;
        for (int y = 0; y < h; y++)
            for (int x = 0; x < w; x++)
            {
                int px = (2 * x + 1) * img.w / (2 * w), py = (2 * y + 1) * img.h / (2 * h),
                    offset = 4 * (px + img.w * py);
                auto p = img.pixels.data() + offset;
                if (p[3] < 128)
                    continue;
                auto &r = rays[y * w + x];
                r.rgb = p[0] + 256 * p[1] + 65536 * p[2];
                ++count;
                if (has && depth.pixels[offset + 3] >= 128)
                    r.depth = (depth.pixels[offset] * (length - 1) + 127) / 255;
            }
        require(count > 0, "empty silhouette: " + name);
    }
};
void put(ImageMap &image, int i, int rgb)
{
    for (int k = 0; k < 3; k++)
        image.pixels[4 * i + k] = static_cast<unsigned char>((rgb >> (k * 8)) & 255);
    image.pixels[4 * i + 3] = 255;
}
Json compare(std::vector<View> &views, const Model &m)
{
    Json result;
    int total = 0, match = 0;
    for (auto &v : views)
    {
        v.project(m);
        int missed = 0, extra = 0, hit = 0, badDepth = 0;
        int minU = v.w, minV = v.h, maxU = -1, maxV = -1;
        for (int i = 0; i < int(v.rays.size()); i++)
        {
            auto &r = v.rays[i];
            bool a = r.actual != 256, b = r.rgb >= 0;
            if (!a && !b)
                continue;
            if (a && b)
                ++hit;
            else if (a)
                ++extra;
            else
                ++missed;
            bool bad = a && b && r.depth >= 0 && r.depth != r.actual;
            badDepth += bad;
            if (a != b || bad)
            {
                int u = i % v.w, y = i / v.w;
                minU = std::min(u, minU);
                minV = std::min(y, minV);
                maxU = std::max(u, maxU);
                maxV = std::max(y, maxV);
            }
        }
        int n = hit + missed + extra;
        total += n;
        match += hit - badDepth;
        result["views"][v.name] = {
            {"iou", double(hit) / n}, {"missing", missed}, {"extra", extra}, {"depthMismatch", badDepth}};
        if (maxU >= 0)
            result["views"][v.name]["errorPixels"] = {minU, minV, maxU, maxV};
    }
    result["agreement"] = double(match) / total;
    return result;
}
int nearest(const Model &m, int rgb, const std::set<int> &ids)
{
    int best = 200000, id = 0;
    for (int c : ids)
    {
        int d = 0;
        for (int k = 0; k < 24; k += 8)
        {
            int t = ((rgb >> k) & 255) - int((m.rgba[c - 1] >> k) & 255);
            d += t * t;
        }
        if (d < best)
        {
            best = d;
            id = c;
        }
    }
    return id;
}
} // namespace
std::string cutout(const std::filesystem::path &path, int tolerance)
{
    size_t budget = 16777216;
    auto map = loadMap(path, budget);
    separate(map, tolerance);
    return encode(map);
}
std::string projection(const Model &m, const std::string &label, bool depth)
{
    View v(label, m.size);
    ImageMap result{v.w, v.h, Bytes(4 * v.w * v.h)};
    for (auto &[p, id] : m.cells)
    {
        int i = v.index(p), z = v.coord(p, 2);
        auto &r = v.rays[i];
        if (z >= r.actual)
            continue;
        r.actual = z;
        int d = int(std::round(z * 255. / std::max(1, v.length - 1)));
        put(result, i, depth ? d * 65793 : int(m.rgba[id - 1] & 0xffffff));
    }
    return encode(result);
}
Json multiView(const std::filesystem::path &root, const Json &spec, Model &m, const std::string &action)
{
    require(spec.is_object(), "expected plan object");
    for (auto &[k, v] : spec.items())
        require(k == "size" || k == "views" || k == "colors", "unknown plan option " + k);
    auto &size = spec.at("size");
    require(size.is_array() && size.size() == 3, "expected size [x,y,z]");
    Point dims;
    for (int k = 0; k < 3; k++)
        dims[k] = integer(size[k], 1, 256);
    bool create = action == "reconstruct";
    if (create)
        m.size = dims;
    else
        require(m.size == dims, "source canvas must match plan size");
    int colors = integer(spec.value("colors", Json(255)), 1, 255);
    auto &entries = spec.at("views");
    require(entries.is_object() && entries.size() <= 6, "expected named views");
    size_t budget = 33554432;
    std::vector<View> views;
    std::set<int> directions;
    for (auto &[name, config] : entries.items())
    {
        require(axes.contains(name), "expected front/back/left/right/top/bottom");
        auto &v = views.emplace_back(name, dims);
        directions.insert(std::abs(v.axis[2]));
        v.read(config, root, budget);
    }
    require(directions.size() >= 2, "provide at least two perpendicular views");
    if (action == "compare")
        return compare(views, m);
    Json report;
    std::set<int> ids;
    if (!create)
    {
        report["before"] = compare(views, m);
        for (auto &[p, id] : m.cells)
            ids.insert(id);
    }
    auto allowed = [&](Point p) {
        for (auto &v : views)
        {
            auto &r = v.rays[v.index(p)];
            if (r.rgb < 0 || v.coord(p, 2) < r.depth)
                return false;
        }
        return true;
    };
    size_t removed = 0, added = 0;
    if (!create)
    {
        removed = std::erase_if(m.cells, [&](auto &item) { return !allowed(item.first); });
        for (auto &v : views)
            v.project(m);
    }
    // Candidate supports all silhouettes. A correction only fills a missing
    // ray or a measured depth surface, preserving unobserved cavities.
    std::map<int, int> cache;
    for (int z = 0; z < dims[2]; z++)
        for (int y = 0; y < dims[1]; y++)
            for (int x = 0; x < dims[0]; x++)
            {
                Point p{x, y, z};
                if (!allowed(p) || (!create && m.cells.contains(p)))
                    continue;
                int rgb = 0, best = 100000;
                bool needed = create;
                for (auto &v : views)
                {
                    auto &r = v.rays[v.index(p)];
                    int d = v.coord(p, 2);
                    int cost = r.depth < 0 ? 512 + d : d - r.depth;
                    if (cost < best)
                    {
                        best = cost;
                        rgb = r.rgb;
                    }
                    if ((r.depth < 0 && r.actual == 256) || (r.depth == d && r.actual != d))
                        needed = true;
                }
                if (!needed)
                    continue;
                require(m.cells.size() < 1048576, "reconstruction exceeds 1048576 cells; reduce size");
                if (create)
                    m.cells[p] = rgb;
                else
                {
                    auto [it, fresh] = cache.try_emplace(rgb, 0);
                    if (fresh)
                        it->second = nearest(m, rgb, ids);
                    m.cells[p] = it->second;
                    for (auto &v : views)
                    {
                        auto &r = v.rays[v.index(p)];
                        r.actual = std::min(r.actual, v.coord(p, 2));
                    }
                }
                ++added;
            }
    require(!m.cells.empty(), "views do not intersect; check orientation, depth and alignment");
    if (create)
        indexColors(m, colors);
    report["after"] = compare(views, m);
    report["voxels"] = m.cells.size();
    report["added"] = added;
    report["removed"] = removed;
    if (!create)
        require(report["after"]["agreement"].get<double>() >= report["before"]["agreement"].get<double>(),
                "correction would reduce agreement; inspect views");
    return report;
}
} // namespace voxelier
