#include "voxelier/studio.hpp"
#include <algorithm>
#include <cmath>
#include <stdexcept>
namespace voxelier
{
namespace
{
void checkArt(bool ok, const char *msg)
{
    if (!ok)
        throw std::runtime_error(msg);
}
double noise(Point p, int scale, unsigned seed)
{
    double sum = 0;
    for (unsigned mask = 0; mask < 8; ++mask)
    {
        unsigned h = seed ^ 0x9e3779b9u;
        double weight = 1;
        for (int i = 0; i < 3; ++i)
        {
            int b = (mask >> i) & 1;
            double f = double(p[i] % scale) / scale;
            f = f * f * (3 - 2 * f);
            weight *= b ? f : 1 - f;
            h = (h ^ unsigned(p[i] / scale + b)) * 16777619u;
        }
        h ^= h >> 16;
        h *= 0x7feb352du;
        h ^= h >> 15;
        h *= 0x846ca68bu;
        h ^= h >> 16;
        sum += weight * (h / 4294967296.);
    }
    return sum;
}
double fractal(Point p, int scale, unsigned seed)
{
    return (4 * noise(p, scale, seed) + 2 * noise(p, std::max(1, scale / 2), seed + 17) +
            noise(p, std::max(1, scale / 4), seed + 31)) /
           7;
}
} // namespace
void Studio::art(const std::string &name, const std::vector<int> &a)
{
    auto count = [&](size_t n) { checkArt(a.size() == n, "wrong art argument count"); };
    auto range = [&](int c, int low, int high) { checkArt(c >= low && c <= high, "art parameter outside range"); };
    auto valid = [&](int c) {
        range(c, 1, 255);
        checkArt(model.rgba[c - 1] != 0, "undefined palette entry");
    };
    if (name == "ramp")
    {
        count(4);
        range(a[0], 1, 254);
        range(a[1], a[0] + 1, 255);
        range(a[2], 0, 0xffffff);
        range(a[3], 0, 0xffffff);
        int n = a[1] - a[0];
        for (int i = 0; i <= n; ++i)
        {
            int rgb = 0;
            for (int k = 0; k < 24; k += 8)
            {
                double t = double(i) / n;
                double x = (a[2] >> k) & 255, y = (a[3] >> k) & 255;
                rgb |= int(std::round(std::sqrt(x * x * (1 - t) + y * y * t))) << k;
            }
            command("color", {i + a[0], rgb});
        }
        return;
    }
    if (name == "dielectric")
    {
        count(3);
        valid(a[0]);
        range(a[2], 100, 250);
        command("glass", {a[0], a[1]});
        auto dec = [](int v) { return std::to_string(v / 100) + "." + std::to_string(100 + v % 100).substr(1); };
        model.materials[a[0]]["_ri"] = dec(a[2]);
        model.materials[a[0]]["_ior"] = dec(a[2] - 100);
        return;
    }
    if (name == "smooth" || name == "erode")
    {
        bool smooth = name == "smooth";
        count(smooth ? 1 : 2);
        range(a[0], 1, 8);
        if (!smooth)
            range(a[1], 1, 6);
        // Snapshot each generation to avoid traversal-order bias.
        for (int step = 0; step < a[0]; ++step)
        {
            auto next = model.cells;
            std::map<Point, std::pair<int, int>> empty;
            for (auto &[p, id] : model.cells)
            {
                int neighbors = 0;
                for (int i = 0; i < 3; ++i)
                    for (int d : {-1, 1})
                    {
                        auto q = p;
                        q[i] += d;
                        if (model.cells.contains(q))
                            ++neighbors;
                        else if (smooth && selected(q))
                        {
                            auto &v = empty[q];
                            if (!v.first)
                                v.second = id;
                            ++v.first;
                            checkArt(empty.size() <= 2097152, "smoothing budget exceeded");
                        }
                    }
                if (selected(p) && neighbors < (smooth ? 3 : a[1]))
                    next.erase(p);
            }
            for (auto &[q, v] : empty)
                if (v.first >= 4)
                    next[q] = v.second;
            checkArt(next.size() <= 1048576, "voxel limit exceeded");
            model.cells.swap(next);
        }
        return;
    }
    std::map<Point, int> brush;
    auto put = [&](Point p, int id) {
        if (selected(p))
            brush[p] = id;
        checkArt(brush.size() <= 1048576, "brush too large");
    };
    if (name == "stroke")
    {
        count(8);
        Point start{a[0], a[1], a[2]}, end{a[3], a[4], a[5]};
        check(start);
        check(end);
        range(a[6], 1, 32);
        valid(a[7]);
        Point l, h;
        double norm = 0;
        for (int i = 0; i < 3; ++i)
        {
            l[i] = std::max(lo[i], std::min(start[i], end[i]) - a[6]);
            h[i] = std::min(hi[i], std::max(start[i], end[i]) + a[6]);
            norm += std::pow(end[i] - start[i], 2);
        }
        for (int x = l[0]; x <= h[0]; ++x)
            for (int y = l[1]; y <= h[1]; ++y)
                for (int z = l[2]; z <= h[2]; ++z)
                {
                    Point p{x, y, z};
                    double t = 0, dist = 0;
                    for (int i = 0; i < 3; ++i)
                        t += (p[i] - start[i]) * (end[i] - start[i]);
                    t = std::clamp(t / std::max(1., norm), 0., 1.);
                    for (int i = 0; i < 3; ++i)
                    {
                        double delta = p[i] - start[i] - t * (end[i] - start[i]);
                        dist += delta * delta;
                    }
                    if (dist <= a[6] * a[6])
                        put(p, a[7]);
                }
    }
    else
    {
        bool terrain = name == "terrain";
        count(terrain ? 5 : 4);
        range(a[0], 1, 255);
        range(a[1], a[0], 255);
        range(a[2], 1, 256);
        range(a[3], 0, 65535);
        for (int i = a[0]; i <= a[1]; ++i)
            valid(i);
        auto index = [&](double v) { return std::clamp(a[0] + int(v * (a[1] - a[0] + 1)), a[0], a[1]); };
        if (!terrain)
        {
            for (auto &[p, c] : model.cells)
                if (selected(p))
                    c = index(fractal(p, a[2], a[3]));
            return;
        }
        range(a[4], 1, hi[2] - lo[2] + 1);
        for (int x = lo[0]; x <= hi[0]; ++x)
            for (int y = lo[1]; y <= hi[1]; ++y)
            {
                double v = fractal({x, y, 0}, a[2], a[3]);
                int top = lo[2] + int(v * (a[4] - 1) + .5);
                for (int z = lo[2]; z <= top; ++z)
                    put({x, y, z}, index(v - .16 * (top - z)));
            }
    }
    combine(brush);
}
} // namespace voxelier
