#include "voxelier/studio.hpp"
#include <algorithm>
#include <cmath>
#include <stdexcept>
namespace voxelier
{
using Args = std::vector<int>;
static void need(bool ok, const char *msg)
{
    if (!ok)
        throw std::runtime_error(msg);
}
bool Studio::selected(Point p) const
{
    for (int i = 0; i < 3; i++)
        if (p[i] < lo[i] || p[i] > hi[i])
            return false;
    return true;
}
void Studio::check(Point p) const
{
    for (int i = 0; i < 3; i++)
        need(p[i] >= 0 && p[i] < model.size[i], "coordinate outside canvas");
}
void Studio::combine(const std::map<Point, int> &input)
{
    // Reflect the complete brush before CSG so intersection keeps every copy.
    std::map<Point, int> copies;
    if (symmetry)
    {
        for (auto &[p, id] : input)
        {
            for (int mask = symmetry;; mask = (mask - 1) & symmetry)
            {
                auto q = p;
                for (int i = 0; i < 3; i++)
                    if (mask & (1 << i))
                        q[i] = lo[i] + hi[i] - q[i];
                copies[q] = id;
                need(copies.size() <= 1048576, "symmetry brush too large");
                if (!mask)
                    break;
            }
        }
    }
    auto &brush = symmetry ? copies : input;
    if (op == 0 && model.cells.size() + brush.size() > 1048576)
    {
        auto total = model.cells.size();
        for (const auto &item : brush)
            if (!model.cells.contains(item.first))
                need(++total <= 1048576, "voxel limit exceeded");
    }
    if (op == 2)
    {
        std::erase_if(model.cells, [&](auto &it) { return selected(it.first) && !brush.contains(it.first); });
    }
    else
        for (auto [p, c] : brush)
        {
            if (op == 1)
                model.cells.erase(p);
            else
                model.cells[p] = c;
        }
    need(model.cells.size() <= 1048576, "voxel limit exceeded");
}
void Studio::transform(const std::string &name, const Args &a)
{
    int axis = a[0], value = a[1];
    need(axis >= 0 && axis < 3, "expected X, Y or Z");
    int u = (axis + 1) % 3, v = (axis + 2) % 3;
    if (name == "rotate")
    {
        value = (value % 4 + 4) % 4;
        need(value % 2 == 0 || hi[u] - lo[u] == hi[v] - lo[v], "quarter turn needs a square selection");
    }
    if (name == "mirror")
        need(value == 0 || value == 1, "mirror copy flag must be 0 or 1");
    if (name == "extrude")
        need(value >= -255 && value <= 255, "invalid extrusion");
    auto result = model.cells;
    bool move = name == "rotate" || (name == "mirror" && !value);
    if (move)
        std::erase_if(result, [&](auto &item) { return selected(item.first); });
    for (auto [source, c] : model.cells)
    {
        if (!selected(source))
            continue;
        auto p = source;
        if (name == "mirror")
            p[axis] = lo[axis] + hi[axis] - p[axis];
        if (name == "rotate")
        {
            for (int i = 0; i < value; i++)
            {
                int x = p[u] - lo[u];
                p[u] = lo[u] + hi[v] - p[v];
                p[v] = lo[v] + x;
            }
        }
        if (name == "extrude")
        {
            for (int step = 0; step < std::abs(value); step++)
            {
                p[axis] += value < 0 ? -1 : 1;
                check(p);
                result.try_emplace(p, c);
                need(result.size() <= 1048576, "voxel limit exceeded");
            }
        }
        else
            result[p] = c;
    }
    need(result.size() <= 1048576, "voxel limit exceeded");
    model.cells.swap(result);
}
void Studio::command(const std::string &name, const Args &a)
{
    auto count = [&](size_t n) { need(a.size() == n, "wrong argument count"); };
    auto point = [&](int i) { return Point{a.at(i), a.at(i + 1), a.at(i + 2)}; };
    auto valid = [&](int c) { need(c >= 1 && c <= 255 && model.rgba[c - 1], "undefined palette index"); };
    if (name == "size")
    {
        count(3);
        need(!model.size[0], "size already set");
        for (auto n : a)
            need(n >= 1 && n <= 256, "size must be 1..256");
        model.size = point(0);
        for (int i = 0; i < 3; i++)
            hi[i] = a[i] - 1;
        return;
    }
    need(model.size[0] != 0, "call size first");
    if (name == "stroke" || name == "smooth" || name == "erode" || name == "texture" || name == "terrain" ||
        name == "ramp" || name == "dielectric")
        return art(name, a);
    if (name == "color")
    {
        count(2);
        need(a[0] > 0 && a[0] < 256 && a[1] >= 0 && a[1] <= 0xffffff, "invalid palette entry");
        auto rgb = unsigned(a[1]);
        model.rgba[a[0] - 1] = 0xff000000u | (rgb >> 16) | (rgb & 0xff00) | ((rgb & 255) << 16);
        return;
    }
    if (name == "metal" || name == "glass")
    {
        count(2);
        valid(a[0]);
        need(a[1] >= 0 && a[1] <= 100, "roughness must be 0..100");
        auto &mat = model.materials[a[0]];
        mat = {{"_type", "_" + name}, {"_rough", a[1] == 100 ? "1" : "0." + std::to_string(100 + a[1]).substr(1)}};
        if (name == "metal")
            mat["_metal"] = "1";
        else
        {
            mat["_trans"] = "1";
            mat["_ior"] = "0.5";
            mat["_ri"] = "1.5";
        }
        return;
    }
    if (name == "emit")
    {
        count(3);
        valid(a[0]);
        need(a[1] >= 0 && a[1] <= 100 && a[2] >= 0 && a[2] <= 4, "emit expects strength 0..100 and flux 0..4");
        if (!a[1])
            model.materials.erase(a[0]);
        else
            model.materials[a[0]] = {{"_type", "_emit"},
                                     {"_emit", a[1] == 100 ? "1" : "0." + std::to_string(100 + a[1]).substr(1)},
                                     {"_flux", std::to_string(a[2])}};
        return;
    }
    if (name == "symmetry")
    {
        count(1);
        need(a[0] >= 0 && a[0] <= 7, "symmetry expects XYZ bit mask 0..7");
        symmetry = a[0];
        return;
    }
    if (name == "mode")
    {
        count(1);
        need(a[0] >= 0 && a[0] <= 2, "invalid CSG mode");
        op = a[0];
        return;
    }
    if (name == "all")
    {
        count(0);
        lo = {};
        for (int i = 0; i < 3; i++)
            hi[i] = model.size[i] - 1;
        return;
    }
    if (name == "select")
    {
        count(6);
        auto l = point(0), h = point(3);
        check(l);
        check(h);
        for (int i = 0; i < 3; i++)
            need(l[i] <= h[i], "reversed selection");
        lo = l;
        hi = h;
        return;
    }
    if (name == "rotate" || name == "mirror" || name == "extrude")
    {
        count(2);
        transform(name, a);
        return;
    }
    if (name == "clear")
    {
        count(0);
        std::erase_if(model.cells, [&](auto &entry) { return selected(entry.first); });
        return;
    }
    if (name == "paint" || name == "gradient" || name == "outline" || name == "quantize" || name == "shade")
    {
        style(name, a);
        return;
    }
    std::map<Point, int> brush;
    auto emit = [&](Point p) {
        check(p);
        if (selected(p))
            brush[p] = a.back();
        need(brush.size() <= 1048576, "brush too large");
    };
    need(!a.empty(), "missing arguments");
    valid(a.back());
    if (name == "line" || name == "curve")
    {
        count(name == "line" ? 7 : 13);
        for (size_t j = 0; j + 1 < a.size(); j += 3)
            check(point(int(j)));
        auto line = [&](Point l, Point r) {
            int n = 1;
            for (int i = 0; i < 3; i++)
                n = std::max(n, std::abs(l[i] - r[i]));
            for (int t = 0; t <= n; t++)
            {
                Point p;
                for (int i = 0; i < 3; i++)
                    p[i] = (l[i] * (n - t) + r[i] * t + n / 2) / n;
                emit(p);
            }
        };
        Point prev = point(0);
        if (name == "line")
            line(prev, point(3));
        else
            for (int t = 1; t <= 256; t++)
            {
                long long b = t, s = 256 - b;
                Point p;
                for (int i = 0; i < 3; i++)
                    p[i] = int((s * s * s * a[i] + 3 * s * s * b * a[3 + i] + 3 * s * b * b * a[6 + i] +
                                b * b * b * a[9 + i] + 8388608) /
                               16777216);
                line(prev, p);
                prev = p;
            }
    }
    else
    {
        bool box = name == "box", round = name == "sphere" || name == "ellipsoid";
        need(box || round || name == "cone" || name == "cylinder", "unknown brush");
        count(name == "sphere" ? 5 : box || name == "ellipsoid" ? 7 : 6);
        Point center = point(0), l = center, h = center, r{};
        check(center);
        if (box)
            h = point(3);
        else
        {
            r = name == "ellipsoid" ? point(3) : Point{a[3], a[3], a[3]};
            for (int i = 0; i < 3; i++)
            {
                need(r[i] > 0 && r[i] <= 255, "invalid radius");
                l[i] -= r[i];
                h[i] += r[i];
            }
            if (!round)
            {
                need(a[4] > 0 && a[4] <= 256, "invalid height");
                l[2] = center[2];
                h[2] = l[2] + a[4] - 1;
            }
        }
        check(l);
        check(h);
        for (int i = 0; i < 3; i++)
            need(l[i] <= h[i], "reversed box");
        for (int z = l[2]; z <= h[2]; z++)
            for (int y = l[1]; y <= h[1]; y++)
                for (int x = l[0]; x <= h[0]; x++)
                {
                    if (!box)
                    {
                        auto sq = [](double t) { return t * t; };
                        double d = sq(double(x - center[0]) / r[0]) + sq(double(y - center[1]) / r[1]);
                        if (round)
                            d += sq(double(z - center[2]) / r[2]);
                        double bound = name == "cone" && a[4] > 1 ? sq(double(h[2] - z) / (a[4] - 1)) : 1.;
                        if (d > bound + 1e-12)
                            continue;
                    }
                    emit({x, y, z});
                }
    }
    combine(brush);
}
} // namespace voxelier
