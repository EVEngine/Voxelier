#include "scene.hpp"
#include <algorithm>
#include <bit>
#include <cmath>
#include <set>
namespace voxelier
{
namespace
{
using F = std::array<float, 3>;
struct Bone
{
    std::string name;
    int parent;
    Point lower{}, upper{};
    F pivot{};
    Json keys;
};
F coord(const Json &j)
{
    require(j.is_array() && j.size() == 3, "expected xyz");
    F v{};
    for (int i = 0; i < 3; i++)
    {
        v[i] = j[i].get<float>();
        require(std::abs(v[i]) <= 4096, "invalid pivot");
    }
    return v;
}
std::vector<Bone> skeleton(const Json &rig)
{
    std::vector<Bone> bones;
    require(rig.is_array() && rig.size() <= 128, "rig must be an array of up to 128 bones");
    std::set<std::string> names;
    for (auto &b : rig)
    {
        int i = int(bones.size());
        Bone a{b.at("name").get<std::string>(), integer(b.at("parent"), i ? 0 : -1, i ? i - 1 : -1)};
        require(!a.name.empty() && names.insert(a.name).second, "duplicate or empty bone");
        auto pivot = coord(b.at("pivot"));
        a.pivot = {pivot[0], pivot[2], -pivot[1]};
        if (i)
        {
            auto &box = b.at("box");
            require(box.is_array() && box.size() == 6, "bone needs inclusive box");
            for (int k = 0; k < 3; k++)
            {
                a.lower[k] = integer(box[k], 0, 255);
                a.upper[k] = integer(box[k + 3], a.lower[k], 255);
            }
        }
        a.keys = b.value("keys", Json::array());
        require(a.keys.is_array() && a.keys.size() <= 1024, "invalid rotation keys");
        bones.push_back(a);
    }
    return bones;
}
int joint(const std::vector<Bone> &bones, Point p)
{
    for (int i = int(bones.size()) - 1; i > 0; i--)
    {
        bool match = true;
        for (int k = 0; k < 3; k++)
            match &= p[k] >= bones[i].lower[k] && p[k] <= bones[i].upper[k];
        if (match)
            return i;
    }
    return 0;
}
struct Primitive
{
    std::vector<float> positions, normals, weights;
    std::vector<uint8_t> joints;
    std::vector<uint32_t> indices;
    F lo{1000, 1000, 1000}, hi{-1000, -1000, -1000};
    void vertex(F p, F n, int bone)
    {
        for (int i = 0; i < 3; i++)
        {
            lo[i] = std::min(lo[i], p[i]);
            hi[i] = std::max(hi[i], p[i]);
            positions.push_back(p[i]);
            normals.push_back(n[i]);
        }
        if (bone >= 0)
        {
            joints.insert(joints.end(), {uint8_t(bone), 0, 0, 0});
            weights.insert(weights.end(), {1.f, 0.f, 0.f, 0.f});
        }
    }
};
struct Glb
{
    Json doc = Json::parse(
        R"({"asset":{"version":"2.0","generator":"Voxelier"},"scene":0,"scenes":[{"nodes":[0]}],"nodes":[{"mesh":0,"name":"Voxelier"}],"meshes":[{"primitives":[]}],"materials":[],"accessors":[],"bufferViews":[]})");
    std::string bin;
    template <class T> int data(const std::vector<T> &v, const char *type, int width)
    {
        static_assert(std::endian::native == std::endian::little);
        while (bin.size() % 4)
            bin += '\0';
        int index = int(doc["bufferViews"].size());
        doc["bufferViews"].push_back({{"buffer", 0}, {"byteOffset", bin.size()}, {"byteLength", v.size() * sizeof(T)}});
        bin.append(reinterpret_cast<const char *>(v.data()), v.size() * sizeof(T));
        doc["accessors"].push_back({{"bufferView", index},
                                    {"componentType", std::is_same_v<T, float> ? 5126
                                                      : sizeof(T) == 1         ? 5121
                                                                               : 5125},
                                    {"count", v.size() / width},
                                    {"type", type}});
        return index;
    }
    void skin(const std::vector<Bone> &bones)
    {
        if (bones.empty())
            return;
        doc["nodes"][0]["skin"] = 0;
        doc["scenes"][0]["nodes"].push_back(1);
        Json ids = Json::array(), channels = Json::array(), samplers = Json::array();
        std::vector<float> inverse;
        for (size_t i = 0; i < bones.size(); ++i)
        {
            auto &b = bones[i];
            ids.push_back(i + 1);
            F delta = b.pivot;
            if (i)
            {
                for (int k = 0; k < 3; k++)
                    delta[k] -= bones[b.parent].pivot[k];
                doc["nodes"][b.parent + 1]["children"].push_back(i + 1);
            }
            doc["nodes"].push_back({{"name", b.name}, {"translation", delta}});
            inverse.insert(inverse.end(),
                           {1, 0, 0, 0, 0, 1, 0, 0, 0, 0, 1, 0, -b.pivot[0], -b.pivot[1], -b.pivot[2], 1});
            if (b.keys.empty())
                continue;
            std::vector<float> times, rot;
            for (auto &key : b.keys)
            {
                require(key.is_array() && key.size() == 5, "expected [seconds,qx,qy,qz,qw]");
                float t = key[0].get<float>();
                require(t >= 0 && t <= 3600 && (times.empty() || t > times.back()), "times must increase");
                times.push_back(t);
                float x = key[1], y = key[2], z = key[3], w = key[4], r = std::sqrt(x * x + y * y + z * z + w * w);
                require(r > 1e-6f && std::isfinite(r), "invalid quaternion");
                rot.insert(rot.end(), {x / r, z / r, -y / r, w / r});
            }
            int input = data(times, "SCALAR", 1);
            doc["accessors"][input]["min"] = {times.front()};
            doc["accessors"][input]["max"] = {times.back()};
            channels.push_back({{"sampler", samplers.size()}, {"target", {{"node", i + 1}, {"path", "rotation"}}}});
            samplers.push_back({{"input", input}, {"output", data(rot, "VEC4", 4)}, {"interpolation", "LINEAR"}});
        }
        doc["skins"] =
            Json::array({{{"joints", ids}, {"skeleton", 1}, {"inverseBindMatrices", data(inverse, "MAT4", 16)}}});
        if (!channels.empty())
            doc["animations"] = Json::array({{{"name", "Action"}, {"channels", channels}, {"samplers", samplers}}});
    }
    std::string encode()
    {
        while (bin.size() % 4)
            bin += '\0';
        doc["buffers"] = Json::array({{{"byteLength", bin.size()}}});
        auto json = doc.dump();
        while (json.size() % 4)
            json += ' ';
        std::string out = "glTF";
        auto word = [&](uint32_t n) { out.append(reinterpret_cast<const char *>(&n), 4); };
        word(2);
        word(uint32_t(json.size() + bin.size() + 28));
        word(uint32_t(json.size()));
        out += "JSON";
        out += json;
        word(uint32_t(bin.size()));
        word(0x004e4942);
        out += bin;
        return out;
    }
};
Json material(const Model &m, int id)
{
    auto c = m.rgba[id - 1];
    F rgb{};
    for (int k = 0; k < 3; k++)
    {
        float x = ((c >> (8 * k)) & 255) / 255.f;
        rgb[k] = x <= .04045f ? x / 12.92f : std::pow((x + .055f) / 1.055f, 2.4f);
    }
    std::string type;
    float rough = .85f;
    if (m.materials.contains(id))
    {
        auto &mat = m.materials.at(id);
        if (mat.contains("_type"))
            type = mat.at("_type");
        if (mat.contains("_rough"))
        {
            rough = std::stof(mat.at("_rough"));
            require(rough >= 0 && rough <= 1, "invalid roughness");
        }
    }
    Json res = {{"name", "palette_" + std::to_string(id)},
                {"pbrMetallicRoughness",
                 {{"baseColorFactor", {rgb[0], rgb[1], rgb[2], type == "_glass" ? .4 : 1.}},
                  {"metallicFactor", type == "_metal" ? 1. : 0.},
                  {"roughnessFactor", rough}}}};
    if (type == "_emit")
        res["emissiveFactor"] = rgb;
    if (type == "_glass")
        res["alphaMode"] = "BLEND";
    return res;
}
} // namespace
std::string gameAsset(const Model &m, int lod, const Json &rig, Json &report)
{
    auto bones = skeleton(rig);
    int step = 1 << lod;
    Point dims;
    for (int i = 0; i < 3; i++)
        dims[i] = (m.size[i] + step - 1) / step;
    auto index = [&](Point p) { return p[0] + dims[0] * (p[1] + dims[1] * p[2]); };
    std::vector<int> grid(dims[0] * dims[1] * dims[2]);
    // Downsample occupied blocks by majority (material, joint) with deterministic ties.
    std::map<std::pair<int, int>, int> freq;
    for (auto &[p, id] : m.cells)
    {
        Point q = p;
        for (auto &x : q)
            x /= step;
        int pos = index(q), tag = id + 256 * joint(bones, p);
        if (!lod)
            grid[pos] = tag;
        else
            ++freq[{pos, tag}];
    }
    int previous = -1, best = 0;
    for (auto &[pair, n] : freq)
    {
        auto [pos, tag] = pair;
        if (pos != previous)
        {
            best = 0;
            previous = pos;
        }
        if (n > best)
        {
            grid[pos] = tag;
            best = n;
        }
    }
    std::map<int, Primitive> groups;
    int faces = 0, quads = 0;
    for (int axis = 0; axis < 3; ++axis)
        for (int sign : {-1, 1})
        {
            int u = (axis + 1) % 3, v = (axis + 2) % 3, w = dims[u], h = dims[v];
            std::vector<int> mask(w * h);
            for (int slice = 0; slice < dims[axis]; ++slice)
            {
                for (int y = 0; y < h; y++)
                    for (int x = 0; x < w; x++)
                    {
                        Point p{};
                        p[axis] = slice;
                        p[u] = x;
                        p[v] = y;
                        int tag = grid[index(p)];
                        if (!tag)
                            continue;
                        p[axis] += sign;
                        int other = p[axis] >= 0 && p[axis] < dims[axis] ? grid[index(p)] : 0;
                        if (other && other / 256 == tag / 256)
                            continue;
                        mask[x + y * w] = tag;
                        ++faces;
                    }
                for (int y = 0; y < h; y++)
                    for (int x = 0; x < w; x++)
                    {
                        int tag = mask[x + y * w];
                        if (!tag)
                            continue;
                        int a = 1, b = 1;
                        while (x + a < w && mask[x + a + y * w] == tag)
                            ++a;
                        while (y + b < h)
                        {
                            int i = 0;
                            while (i < a && mask[x + i + (y + b) * w] == tag)
                                i++;
                            if (i != a)
                                break;
                            ++b;
                        }
                        for (int j = 0; j < b; j++)
                            std::fill_n(mask.begin() + x + (y + j) * w, a, 0);
                        require(++quads <= 500000, "mesh exceeds 500000 quads; increase LOD");
                        auto &g = groups[tag % 256];
                        uint32_t start = uint32_t(g.positions.size() / 3);
                        for (int corner : {0, 1, 3, 2})
                        {
                            Point p{};
                            p[axis] = slice + (sign > 0);
                            p[u] = x + (corner & 1 ? a : 0);
                            p[v] = y + (corner & 2 ? b : 0);
                            F n{};
                            n[axis] = float(sign);
                            for (int k = 0; k < 3; k++)
                                p[k] = std::min(p[k] * step, m.size[k]);
                            g.vertex({float(p[0]), float(p[2]), -float(p[1])}, {n[0], n[2], -n[1]},
                                     bones.empty() ? -1 : tag / 256);
                        }
                        for (unsigned i : {0, 1, 2, 0, 2, 3})
                            g.indices.push_back(start + (sign > 0 ? i : (4 - i) % 4));
                    }
            }
        }
    Glb out;
    for (auto &[id, g] : groups)
    {
        int pos = out.data(g.positions, "VEC3", 3);
        out.doc["accessors"][pos]["min"] = g.lo;
        out.doc["accessors"][pos]["max"] = g.hi;
        Json attrs = {{"POSITION", pos}, {"NORMAL", out.data(g.normals, "VEC3", 3)}};
        if (!bones.empty())
        {
            attrs["JOINTS_0"] = out.data(g.joints, "VEC4", 4);
            attrs["WEIGHTS_0"] = out.data(g.weights, "VEC4", 4);
        }
        out.doc["meshes"][0]["primitives"].push_back({{"attributes", attrs},
                                                      {"indices", out.data(g.indices, "SCALAR", 1)},
                                                      {"material", out.doc["materials"].size()}});
        out.doc["materials"].push_back(material(m, id));
    }
    for (auto &view : out.doc["bufferViews"])
        view["target"] = 34962;
    for (auto &prim : out.doc["meshes"][0]["primitives"])
        out.doc["bufferViews"][prim["indices"].get<int>()]["target"] = 34963;
    out.skin(bones);
    report = {{"lod", lod},
              {"faces", faces},
              {"quads", quads},
              {"triangles", quads * 2},
              {"joints", bones.size()},
              {"materials", groups.size()}};
    return out.encode();
}
} // namespace voxelier
