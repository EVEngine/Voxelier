#include "scene.hpp"
#include "texture.hpp"
#include <algorithm>
#include <cmath>
#include <set>
namespace voxelier
{
namespace
{
using Color = uint32_t;
int channel(Color c, int i)
{
    return int(c >> (8 * i) & 255);
}
double light(Color c)
{
    return (.2126 * channel(c, 0) + .7152 * channel(c, 1) + .0722 * channel(c, 2)) / 255.;
}
Color swapRB(Color c)
{
    return (c & 0xff00) | ((c & 255) << 16) | ((c >> 16) & 255);
}
const std::map<std::string, std::vector<Color>> presets = {
    {"ember", {0x231e37, 0x603044, 0xa23b49, 0xde6040, 0xf69a51, 0xffd282, 0xfff0bd}},
    {"lagoon", {0x10233a, 0x114962, 0x007778, 0x28ae92, 0x93dba3, 0xffda81, 0xfffadd}},
    {"orchid", {0x20193d, 0x483772, 0x75569e, 0xbd6da1, 0xe996a7, 0xffc9b8, 0xfff4cf}},
    {"frost", {0x172438, 0x2d4163, 0x4d7390, 0x74aaca, 0x9bd5df, 0xd0e7ed, 0xf7feff}},
    {"forest", {0x152a2b, 0x265447, 0x4b7750, 0x8ca44f, 0xccc96b, 0xffdea2, 0xfff4c2}}};
std::set<int> slots(const Model &m)
{
    std::set<int> ids;
    for (auto &[p, c] : m.cells)
        ids.insert(c);
    return ids;
}
} // namespace
Json artCatalog()
{
    return {
        {"presets", presets},
        {"multiview",
         {{"size", {32, 24, 40}},
          {"views",
           {{"front", {{"image", "front.png"}, {"depth", "depth.png"}}},
            {"right", {{"image", "right.png"}, {"tolerance", 22}}}}}}},
        {"registration", "Full orthographic canvas. Front +X right, right +Y right, back -X right, left -Y right, top "
                         "+X right +Y up. Depth 0 near, 255 far. Optional tolerance removes border background."},
        {"palette", "style accepts auto, preset name or a PNG/JPEG filename for 12-color transfer. Emitting, metal and "
                    "glass slots are protected."},
        {"reference", "Alpha >=128. Depth along Y. flat: extrusion, relief: luminance, round: silhouette distance."},
        {"rig", "Upright character facing -Y. Review generated JSON before game export."}};
}
Model reference(const std::filesystem::path &path, int edge, int depth, const std::string &mode, int colors)
{
    require(mode == "flat" || mode == "round" || mode == "relief", "expected flat, round or relief");
    auto s = sibling(path, path.filename().string());
    size_t budget = 16777216;
    auto image = decodeMap(reinterpret_cast<const unsigned char *>(s.data()), s.size(), budget);
    // Crop transparent padding before fitting. Rows in images run down, world Z runs up.
    int l = image->w, t = image->h, r = -1, b = -1;
    auto pixel = [&](int x, int y) { return image->pixels.data() + 4 * (x + y * image->w); };
    for (int y = 0; y < image->h; ++y)
        for (int x = 0; x < image->w; ++x)
            if (pixel(x, y)[3] >= 128)
            {
                l = std::min(l, x);
                t = std::min(t, y);
                r = std::max(x, r);
                b = std::max(y, b);
            }
    require(r >= l, "image has no opaque pixels");
    double scale = double(edge) / std::max(r - l + 1, b - t + 1);
    int w = std::max(1, int(std::round((r - l + 1) * scale))), h = std::max(1, int(std::round((b - t + 1) * scale)));
    Model m;
    m.size = {w, depth, h};
    std::vector<int> dist((w + 2) * (h + 2)), rgb(w * h);
    auto D = [&](int x, int z) -> int & { return dist[x + 1 + (z + 1) * (w + 2)]; };
    for (int z = 0; z < h; ++z)
        for (int x = 0; x < w; ++x)
        {
            auto p = pixel(l + (2 * x + 1) * (r - l + 1) / (2 * w), b - (2 * z + 1) * (b - t + 1) / (2 * h));
            if (p[3] < 128)
                continue;
            rgb[x + w * z] = p[0] + 256 * p[1] + 65536 * p[2];
            D(x, z) = 1 + std::min(D(x - 1, z), D(x, z - 1));
        }
    int radius = 1;
    for (int z = h - 1; z >= 0; --z)
        for (int x = w - 1; x >= 0; --x)
        {
            D(x, z) = std::min(D(x, z), 1 + std::min(D(x + 1, z), D(x, z + 1)));
            radius = std::max(radius, D(x, z));
        }
    for (int z = 0; z < h; ++z)
        for (int x = 0; x < w; ++x)
            if (D(x, z))
            {
                int c = rgb[x + w * z], n = depth;
                if (mode == "round")
                {
                    double u = double(D(x, z)) / radius;
                    n = std::max(1, int(std::round(depth * std::sqrt(u * (2 - u)))));
                }
                if (mode == "relief")
                    n = 1 + int(std::round((depth - 1) * light(c)));
                require(m.cells.size() + n <= 1048576, "reduce depth or resolution to fit VOX");
                int start = mode == "relief" ? depth - n : (depth - n) / 2;
                for (int y = 0; y < n; ++y)
                    m.cells[{x, start + y, z}] = c;
            }
    require(!m.cells.empty(), "thin image features missed; raise resolution");
    indexColors(m, colors);
    return m;
}
Json restyle(Model &m, const std::string &style, const Model *sample)
{
    std::vector<Color> ramp;
    if (sample)
    {
        for (int id : slots(*sample))
            ramp.push_back(sample->rgba[id - 1]);
    }
    else if (style != "auto")
    {
        require(presets.contains(style), "unknown palette preset");
        for (auto c : presets.at(style))
            ramp.push_back(swapRB(c) | 0xff000000u);
    }
    auto byLight = [](Color a, Color b) { return light(a) < light(b); };
    std::stable_sort(ramp.begin(), ramp.end(), byLight);
    auto ids = slots(m);
    double lo = 1, hi = 0;
    int edited = 0;
    for (int id : ids)
        if (!m.materials.contains(id))
        {
            auto v = light(m.rgba[id - 1]);
            lo = std::min(lo, v);
            hi = std::max(hi, v);
        }
    Json mapping = Json::object();
    for (int id : ids)
    {
        if (m.materials.contains(id))
            continue;
        Color &c = m.rgba[id - 1];
        double lum = light(c), u = hi - lo > .0001 ? (lum - lo) / (hi - lo) : .5;
        Color next = 0xff000000u;
        if (!ramp.empty())
            next = ramp[size_t(std::round(u * (ramp.size() - 1)))];
        else
            for (int i = 0; i < 3; i++)
            {
                double v = (channel(c, i) - lum * 255) * 1.15 + (0.13 + .78 * u) * 255;
                next |= Color(std::clamp(std::round(v), 0., 255.)) << (8 * i);
            }
        edited += next != c;
        c = next;
        mapping[std::to_string(id)] = swapRB(c);
    }
    return {{"style", style}, {"changed", edited}, {"paletteRGB", mapping}, {"protected", ids.size() - mapping.size()}};
}
Json autoRig(const Model &m)
{
    // Estimate the pelvis at the first solid bridge between the two legs.
    Point lo{256, 256, 256}, hi{};
    std::array<std::set<int>, 256> rows;
    for (auto &[p, c] : m.cells)
    {
        for (int k = 0; k < 3; k++)
        {
            lo[k] = std::min(lo[k], p[k]);
            hi[k] = std::max(hi[k], p[k]);
        }
        rows[p[2]].insert(p[0]);
    }
    int w = hi[0] - lo[0] + 1, h = hi[2] - lo[2] + 1;
    require(w >= 5 && h >= 8 && h >= w, "expected upright front-facing biped (at least 5 wide and 8 tall)");
    int mid = lo[0] + w / 2, hip = lo[2] + h / 4, neck = lo[2] + h * 3 / 5;
    bool gap = false, bridge = false;
    for (int z = lo[2]; z < lo[2] + h / 2; ++z)
    {
        auto &row = rows[z];
        if (row.empty())
            continue;
        bool split = *row.begin() < mid && *row.rbegin() >= mid && (!row.contains(mid) || !row.contains(mid - 1));
        if (split)
            gap = true;
        else if (gap && row.contains(mid) && row.contains(mid - 1))
        {
            hip = z;
            bridge = true;
            break;
        }
    }
    require(gap && bridge && hip < neck - 1, "could not separate legs; supply a manual rig");
    int shoulder = neck - 1;
    auto &upper = rows[shoulder];
    require(!upper.empty(), "missing shoulders");
    int left = *upper.begin(), right = *upper.rbegin();
    require(right - left >= 4, "shoulders too narrow");
    int arm = std::max(1, (right - left + 1) / 5);
    double cy = .5 * (lo[1] + hi[1] + 1), cx = .5 * (lo[0] + hi[0] + 1);
    Json rig = Json::array({{{"name", "body"}, {"parent", -1}, {"pivot", {cx, cy, hip}}}});
    auto limb = [&](std::string name, int x0, int x1, int z0, int z1, int sign) {
        int minX = 256, maxX = -1, minY = 256, maxY = -1, top = -1;
        for (auto &[p, c] : m.cells)
            if (p[0] >= x0 && p[0] <= x1 && p[2] >= z0 && p[2] <= z1)
            {
                minX = std::min(minX, p[0]);
                maxX = std::max(maxX, p[0]);
                minY = std::min(minY, p[1]);
                maxY = std::max(maxY, p[1]);
                top = std::max(top, p[2]);
            }
        require(top >= z0, "missing " + name);
        Json bone = {{"name", name},
                     {"parent", 0},
                     {"pivot", {.5 * (minX + maxX + 1), .5 * (minY + maxY + 1), sign ? top + .5 : double(z0)}},
                     {"box", {x0, lo[1], z0, x1, hi[1], z1}}};
        if (sign)
            for (int i = 0; i < 5; i++)
            {
                double angle = sign * (i == 1 ? .22 : i == 3 ? -.22 : 0);
                bone["keys"].push_back({i * .25, std::sin(angle), 0, 0, std::cos(angle)});
            }
        rig.push_back(bone);
    };
    limb("armL", lo[0], left + arm - 1, hip, shoulder, 1);
    limb("armR", right - arm + 1, hi[0], hip, shoulder, -1);
    limb("legL", lo[0], mid - 1, lo[2], hip - 1, -1);
    limb("legR", mid, hi[0], lo[2], hip - 1, 1);
    limb("head", lo[0], hi[0], neck, hi[2], 0);
    return rig;
}
Json quality(Assembly &s)
{
    auto info = analyze(s);
    auto &m = s.model;
    size_t mirror = 0, ground = 0;
    int lo = 256, hi = 0;
    for (auto &[p, c] : m.cells)
    {
        lo = std::min(lo, p[0]);
        hi = std::max(hi, p[0]);
    }
    for (auto &[p, c] : m.cells)
    {
        mirror += m.cells.contains({lo + hi - p[0], p[1], p[2]});
        ground += p[2] == 0;
    }
    double dark = 1, bright = 0;
    auto ids = slots(m);
    for (int i : ids)
    {
        double v = light(m.rgba[i - 1]);
        dark = std::min(dark, v);
        bright = std::max(bright, v);
    }
    int floating = info["floating"], singles = info["singletons"];
    int score = (ground ? 25 : 0) + std::max(0, 35 - 7 * floating) + std::max(0, 15 - 3 * singles) +
                int(std::round(25 * std::min(1., (bright - dark) / .6)));
    Json tips = Json::array();
    if (!ground)
        tips.push_back("Check placement against Z=0.");
    if (floating)
        tips.push_back("Review floating islands before repair.");
    if (singles)
        tips.push_back("Check isolated voxels.");
    if (bright - dark < .6)
        tips.push_back("Consider increasing palette contrast.");
    info.erase("details");
    info.erase("truncated");
    info.erase("removedVoxels");
    info["score"] = score;
    info["suggestions"] = tips;
    info["groundCells"] = ground;
    info["symmetryX"] = double(mirror) / m.cells.size();
    info["lumaRange"] = bright - dark;
    info["colors"] = ids.size();
    return info;
}
} // namespace voxelier
#ifdef VOXELIER_SURFACE
namespace voxelier
{
namespace
{
Json measure(const Model &m, const std::string &view)
{
    auto png = sprites({m}, view, 128, 1);
    size_t budget = 128 * 128;
    auto im = decodeMap(reinterpret_cast<const unsigned char *>(png.data()), png.size(), budget);
    double sum = 0, sum2 = 0, clipped = 0, n = 0;
    for (size_t i = 0; i < im->pixels.size(); i += 4)
    {
        auto *p = im->pixels.data() + i;
        if (p[3] < 128)
            continue;
        auto y = light(p[0] + 256 * p[1] + 65536 * p[2]);
        sum += y;
        sum2 += y * y;
        clipped += y < .04 || y > .96;
        ++n;
    }
    require(n > 0, "no visible pixels in this view");
    double mean = sum / n, contrast = std::sqrt(std::max(0., sum2 / n - mean * mean));
    double score = 100 - 80 * std::abs(mean - .53) - 120 * std::abs(contrast - .22) - 60 * clipped / n;
    return {{"score", std::clamp(score, 0., 100.)},
            {"mean", mean},
            {"contrast", contrast},
            {"clipped", clipped / n},
            {"pixels", int(n)}};
}
} // namespace
Json refine(Model &m, const std::string &view, int steps)
{
    require(m.cells.size() <= 262144, "refine supports up to 262144 occupied cells");
    auto ids = slots(m);
    auto before = measure(m, view), best = before;
    Json trials = Json::array();
    for (int step = 0; step < steps; step++)
    {
        auto base = m.rgba, winner = base;
        double gain = best.at("contrast").get<double>() < .22 ? 1.18 : .85;
        double shift = std::clamp((.53 - best.at("mean").get<double>()) * 120., -35., 35.);
        for (int i = 0; i < 3; i++)
        {
            m.rgba = base;
            for (auto id : ids)
            {
                if (m.materials.contains(id))
                    continue;
                auto &c = m.rgba[id - 1];
                double y = light(c) * 255;
                double delta = (i == 1 ? 0 : shift) + (i == 0 ? 0 : (y - 128) * (gain - 1));
                Color value = 0xff000000;
                for (int k = 0; k < 3; k++)
                    value |= Color(std::clamp(std::round(channel(c, k) + delta), 0., 255.)) << (8 * k);
                c = value;
            }
            if (m.rgba == base)
                continue;
            auto candidate = measure(m, view);
            bool accept = candidate["score"].get<double>() > best["score"].get<double>() + .001;
            trials.push_back({{"round", step + 1},
                              {"adjustment", i == 0   ? "brightness"
                                             : i == 1 ? "contrast"
                                                      : "both"},
                              {"metrics", candidate},
                              {"bestSoFar", accept}});
            if (accept)
            {
                best = candidate;
                winner = m.rgba;
            }
        }
        m.rgba = winner;
        if (winner == base)
            break;
    }
    return {{"view", view}, {"before", before}, {"after", best}, {"trials", trials}};
}
} // namespace voxelier
#endif
