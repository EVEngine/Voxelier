#include "scene.hpp"
#include "texture.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <memory>
#include <sstream>
#define CGLTF_IMPLEMENTATION
#include <cgltf/cgltf.h>
namespace voxelier
{
namespace
{
using V = std::array<double, 3>;
struct Face
{
    V v[3];
    unsigned rgb;
    Texture texture;
};
constexpr unsigned neutral = 0xffc4b499;
V sub(V a, V b)
{
    for (int i = 0; i < 3; i++)
        a[i] -= b[i];
    return a;
}
V cross(V a, V b)
{
    return {a[1] * b[2] - a[2] * b[1], a[2] * b[0] - a[0] * b[2], a[0] * b[1] - a[1] * b[0]};
}
double dot(V a, V b)
{
    return a[0] * b[0] + a[1] * b[1] + a[2] * b[2];
}
void add(std::vector<Face> &faces, Face f)
{
    require(faces.size() < 500000, "triangle budget exceeded");
    for (auto &v : f.v)
        for (double t : v)
            require(std::isfinite(t) && std::abs(t) < 1e12, "invalid mesh coordinate");
    auto n = cross(sub(f.v[1], f.v[0]), sub(f.v[2], f.v[0]));
    if (dot(n, n) > 0)
        faces.push_back(f);
}
void obj(const std::filesystem::path &path, std::istream &file, std::vector<Face> &faces)
{
    std::vector<V> points;
    std::vector<std::array<float, 2>> coords;
    std::map<std::string, std::string> textures;
    std::map<std::string, std::shared_ptr<ImageMap>> images;
    size_t budget = 16777216;
    std::string material;
    bool library = false;
    std::string line;
    while (std::getline(file, line))
    {
        std::istringstream in(line);
        std::string key;
        in >> key;
        if (key == "v")
        {
            V p;
            require(bool(in >> p[0] >> p[1] >> p[2]) && points.size() < 1000000, "invalid OBJ vertex");
            points.push_back(p);
        }
        else if (key == "vt")
        {
            float u, v;
            require(bool(in >> u >> v), "invalid vt");
            coords.push_back({u, 1 - v});
        }
        else if (key == "usemtl")
            in >> material;
        else if (key == "mtllib")
        {
            std::string name, mtl;
            in >> name;
            require(!library && name.ends_with(".mtl"), "expected one .mtl");
            library = true;
            std::istringstream input(sibling(path, name));
            std::string row;
            while (std::getline(input, row))
            {
                std::istringstream fields(row);
                std::string op;
                fields >> op;
                if (op == "newmtl")
                    fields >> mtl;
                if (op == "map_Kd")
                {
                    std::string uri;
                    fields >> uri;
                    textures[mtl] = uri;
                }
            }
        }
        else if (key == "f")
        {
            std::vector<V> poly;
            std::vector<std::array<float, 2>> uv;
            auto uri = textures.contains(material) ? textures.at(material) : std::string{};
            if (!uri.empty() && !images.contains(uri))
            {
                require(uri.ends_with(".png") || uri.ends_with(".jpg") || uri.ends_with(".jpeg"), "expected PNG/JPEG");
                auto bytes = sibling(path, uri);
                images[uri] = decodeMap(reinterpret_cast<const unsigned char *>(bytes.data()), bytes.size(), budget);
            }
            std::string token;
            while (in >> token && !token.starts_with("#"))
            {
                if (!uri.empty())
                {
                    auto slash = token.find('/');
                    require(slash != std::string::npos, "missing vt index");
                    auto field = token.substr(slash + 1, token.find('/', slash + 1) - slash - 1);
                    int t = std::stoi(field);
                    require(t && std::abs(double(t)) <= coords.size(), "invalid vt index");
                    uv.push_back(coords[t > 0 ? t - 1 : int(coords.size()) + t]);
                }
                auto prefix = token.substr(0, token.find('/'));
                size_t end = 0;
                long long i = std::stoll(prefix, &end);
                require(end == prefix.size() && i && std::abs(double(i)) <= points.size(), "bad OBJ index");
                poly.push_back(points[i > 0 ? i - 1 : static_cast<long long>(points.size()) + i]);
                require(poly.size() <= 4096, "too many polygon vertices");
            }
            require(poly.size() >= 3, "bad OBJ polygon");
            for (size_t i = 2; i < poly.size(); i++)
            {
                Face f{{poly[0], poly[i - 1], poly[i]}, neutral, {}};
                if (!uri.empty())
                {
                    f.rgb = 0xffffffff;
                    f.texture.image = images.at(uri);
                    f.texture.uv[0] = uv[0];
                    f.texture.uv[1] = uv[i - 1];
                    f.texture.uv[2] = uv[i];
                }
                add(faces, f);
            }
        }
    }
}
void gltf(const std::filesystem::path &path, std::istream &file, std::vector<Face> &faces)
{
    std::string bytes((std::istreambuf_iterator<char>(file)), {});
    cgltf_options opts{};
    cgltf_data *data = nullptr;
    require(cgltf_parse(&opts, bytes.data(), bytes.size(), &data) == cgltf_result_success, "invalid glTF/GLB");
    std::unique_ptr<cgltf_data, decltype(&cgltf_free)> owner(data, cgltf_free);
    require(data->nodes_count <= 8192 && data->buffers_count <= 128, "glTF resource limit");
    size_t budget = 64 * 1024 * 1024;
    for (size_t i = 0; i < data->buffers_count; ++i)
    {
        auto &b = data->buffers[i];
        require(b.size && b.size <= budget, "invalid buffer size");
        budget -= b.size;
        if (!b.uri)
        {
            require(i == 0 && data->bin, "missing GLB data");
            continue;
        }
        std::string uri = b.uri;
        if (uri.starts_with("data:"))
            continue;
        require(uri.ends_with(".bin") && uri.find('.') == uri.size() - 4 && uri.size() <= 100 &&
                    uri.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.") ==
                        std::string::npos,
                "expected local .bin buffer");
        auto p = path.parent_path() / uri;
        require(std::filesystem::is_regular_file(std::filesystem::symlink_status(p)) &&
                    std::filesystem::hard_link_count(p) == 1 && std::filesystem::file_size(p) >= b.size,
                "missing local buffer");
    }
    auto filename = path.string();
    require(cgltf_load_buffers(&opts, data, filename.c_str()) == cgltf_result_success, "cannot read mesh buffers");
    for (size_t i = 0; i < data->buffer_views_count; ++i)
    {
        auto &v = data->buffer_views[i];
        require(v.buffer && v.offset <= v.buffer->size && v.size <= v.buffer->size - v.offset &&
                    !v.has_meshopt_compression,
                "invalid or compressed view");
    }
    for (size_t i = 0; i < data->accessors_count; ++i)
    {
        auto &a = data->accessors[i];
        auto size = cgltf_calc_size(a.type, a.component_type);
        require(!a.is_sparse && a.buffer_view && a.count && a.count <= 3000000 && a.stride >= size && a.stride <= 256 &&
                    a.offset <= a.buffer_view->size &&
                    size + (a.count - 1) * a.stride <= a.buffer_view->size - a.offset,
                "invalid or sparse accessor");
    }
    require(cgltf_validate(data) == cgltf_result_success, "glTF validation failed");
    std::map<cgltf_image *, std::shared_ptr<ImageMap>> cache;
    size_t texBudget = 16777216;
    auto image = [&](cgltf_image *im) {
        require(im, "missing texture source");
        if (cache.contains(im))
            return cache.at(im);
        std::shared_ptr<ImageMap> decoded;
        if (im->buffer_view)
        {
            auto v = im->buffer_view;
            decoded = decodeMap(cgltf_buffer_view_data(v), v->size, texBudget);
        }
        else
        {
            require(im->uri, "missing texture URI");
            std::string uri = im->uri;
            if (uri.starts_with("data:"))
            {
                auto sep = uri.find(",");
                require(sep != std::string::npos && uri.substr(0, sep).ends_with(";base64"), "expected base64 image");
                auto encoded = uri.substr(sep + 1);
                size_t n = encoded.size();
                while (n && encoded[n - 1] == '=')
                    --n;
                std::vector<unsigned char> bytes;
                unsigned bits = 0, acc = 0;
                const std::string alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
                for (size_t i = 0; i < n; i++)
                {
                    auto digit = alphabet.find(encoded[i]);
                    require(digit != std::string::npos, "bad base64");
                    acc = (acc << 6) | unsigned(digit);
                    bits += 6;
                    if (bits >= 8)
                    {
                        bits -= 8;
                        bytes.push_back(static_cast<unsigned char>(acc >> bits));
                    }
                }
                decoded = decodeMap(bytes.data(), bytes.size(), texBudget);
            }
            else
            {
                require(uri.ends_with(".png") || uri.ends_with(".jpg") || uri.ends_with(".jpeg"),
                        "expected PNG or JPEG");
                auto bytes = sibling(path, uri);
                decoded = decodeMap(reinterpret_cast<const unsigned char *>(bytes.data()), bytes.size(), texBudget);
            }
        }
        cache[im] = decoded;
        return decoded;
    };
    auto scene = data->scene ? data->scene : (data->scenes_count ? data->scenes : nullptr);
    for (size_t i = 0; i < data->nodes_count; ++i)
    {
        auto &node = data->nodes[i];
        if (!node.mesh)
            continue;
        auto root = &node;
        while (root->parent)
            root = root->parent;
        if (scene && (!scene->nodes_count || std::find(scene->nodes, scene->nodes + scene->nodes_count, root) ==
                                                 scene->nodes + scene->nodes_count))
            continue;
        require(!node.skin && !node.has_mesh_gpu_instancing, "bake skin or instancing before import");
        float m[16];
        cgltf_node_transform_world(&node, m);
        for (size_t j = 0; j < node.mesh->primitives_count; ++j)
        {
            auto &prim = node.mesh->primitives[j];
            require(prim.type == cgltf_primitive_type_triangles && !prim.has_draco_mesh_compression &&
                        !prim.targets_count,
                    "expected uncompressed static triangles");
            auto pos = cgltf_find_accessor(&prim, cgltf_attribute_type_position, 0);
            require(pos && pos->type == cgltf_type_vec3, "missing POSITION");
            Texture tex;
            const cgltf_accessor *coords = nullptr;
            if (prim.material)
            {
                auto &base = prim.material->pbr_metallic_roughness.base_color_texture;
                if (auto *t = base.texture)
                {
                    require(!base.has_transform, "bake texture transforms first");
                    coords = cgltf_find_accessor(&prim, cgltf_attribute_type_texcoord, base.texcoord);
                    require(coords && coords->type == cgltf_type_vec2 && coords->count == pos->count,
                            "missing UV accessor");
                    tex.image = image(t->image);
                    if (t->sampler)
                    {
                        tex.wrap[0] = t->sampler->wrap_s;
                        tex.wrap[1] = t->sampler->wrap_t;
                    }
                }
            }
            unsigned rgb = neutral;
            if (prim.material && prim.material->has_pbr_metallic_roughness)
            {
                rgb = 0xff000000u;
                for (int c = 0; c < 3; c++)
                {
                    float t = prim.material->pbr_metallic_roughness.base_color_factor[c];
                    require(t >= 0 && t <= 1, "invalid base color");
                    rgb |= unsigned(std::round(255 * std::pow(t, 1. / 2.2))) << (8 * c);
                }
            }
            size_t count = prim.indices ? prim.indices->count : pos->count;
            require(count % 3 == 0 && count / 3 <= 500000 - faces.size(), "bad triangle count");
            for (size_t k = 0; k < count; k += 3)
            {
                Face f{};
                f.rgb = rgb;
                f.texture = tex;
                for (int v = 0; v < 3; v++)
                {
                    float p[3];
                    size_t idx = prim.indices ? cgltf_accessor_read_index(prim.indices, k + v) : k + v;
                    require(idx < pos->count && cgltf_accessor_read_float(pos, idx, p, 3), "bad vertex");
                    if (coords)
                        require(cgltf_accessor_read_float(coords, idx, f.texture.uv[v].data(), 2), "invalid UV data");
                    V w;
                    for (int c = 0; c < 3; c++)
                        w[c] = m[c] * p[0] + m[c + 4] * p[1] + m[c + 8] * p[2] + m[c + 12];
                    f.v[v] = {w[0], -w[2], w[1]};
                }
                add(faces, f);
            }
        }
    }
}
// The candidate range already tests the three box normals. The other
// separating axes are the triangle normal and each edge crossed with XYZ.
void raster(Model &m, Face &f, size_t &budget)
{
    Point lo = m.size, hi{};
    for (auto &v : f.v)
        for (int k = 0; k < 3; k++)
        {
            int x = std::clamp(int(std::floor(v[k])), 0, m.size[k] - 1);
            lo[k] = std::min(lo[k], x);
            hi[k] = std::max(hi[k], x);
        }
    struct Plane
    {
        V axis;
        double l, h;
    };
    Plane planes[10];
    int n = 0;
    auto project = [&](V axis) {
        double r = .5000001 * (std::abs(axis[0]) + std::abs(axis[1]) + std::abs(axis[2]));
        double a = dot(axis, f.v[0]), b = dot(axis, f.v[1]), c = dot(axis, f.v[2]);
        planes[n++] = {axis, std::min({a, b, c}) - r, std::max({a, b, c}) + r};
    };
    project(cross(sub(f.v[1], f.v[0]), sub(f.v[2], f.v[0])));
    for (int i = 0; i < 3; i++)
        for (int j = 0; j < 3; j++)
        {
            V e{};
            e[j] = 1;
            project(cross(sub(f.v[i], f.v[(i + 1) % 3]), e));
        }
    for (int z = lo[2]; z <= hi[2]; ++z)
        for (int y = lo[1]; y <= hi[1]; ++y)
            for (int x = lo[0]; x <= hi[0]; ++x)
            {
                if (!budget--)
                    throw std::runtime_error("mesh too complex; lower resolution");
                bool inside = true;
                for (auto &p : planes)
                {
                    auto t = dot(p.axis, {x + .5, y + .5, z + .5});
                    if (t < p.l || t > p.h)
                    {
                        inside = false;
                        break;
                    }
                }
                if (inside)
                {
                    unsigned color = f.rgb;
                    if (f.texture.image)
                    {
                        V u = sub(f.v[1], f.v[0]), v = sub(f.v[2], f.v[0]), p = sub({x + .5, y + .5, z + .5}, f.v[0]),
                          n = cross(u, v);
                        double area = dot(n, n);
                        if (area <= 0)
                            continue;
                        color = f.texture.sample(dot(cross(p, v), n) / area, dot(cross(u, p), n) / area, color);
                    }
                    m.cells[{x, y, z}] = int(color & 0xffffffu);
                    if (m.cells.size() > 1048576)
                        throw std::runtime_error("surface exceeds VOX budget");
                }
            }
}
// Keep exact colors if they fit. Otherwise partition the final surface by
// weighted median cuts, so early triangles cannot monopolize the palette.
void palette(Model &m, int limit = 255)
{
    struct Bin
    {
        unsigned count = 0;
        unsigned sum[3]{};
        int id = 0;
    };
    std::map<int, Bin> bins;
    for (auto &[p, c] : m.cells)
    {
        bins[c];
        if (bins.size() > 255)
            break;
    }
    bool coarse = bins.size() > 255;
    if (coarse)
        bins.clear();
    auto key = [&](int c) { return coarse ? c & 0xf8f8f8 : c; };
    for (auto &[p, c] : m.cells)
    {
        auto &bin = bins[key(c)];
        ++bin.count;
        for (int k = 0; k < 3; k++)
            bin.sum[k] += (c >> (k * 8)) & 255;
    }
    using Group = std::vector<int>;
    std::vector<Group> groups(1);
    for (auto &[c, b] : bins)
        groups[0].push_back(c);
    while (groups.size() < std::min<size_t>(limit, bins.size()))
    {
        int best = 0, axis = 0;
        size_t selected = 0;
        for (size_t i = 0; i < groups.size(); i++)
            for (int k = 0; k < 24; k += 8)
            {
                int lo = 255, hi = 0;
                for (auto c : groups[i])
                {
                    lo = std::min(lo, (c >> k) & 255);
                    hi = std::max(hi, (c >> k) & 255);
                }
                if (hi - lo > best)
                {
                    best = hi - lo;
                    selected = i;
                    axis = k;
                }
            }
        auto &g = groups[selected];
        std::stable_sort(g.begin(), g.end(),
                         [axis](int a, int b) { return ((a >> axis) & 255) < ((b >> axis) & 255); });
        unsigned total = 0, partial = 0;
        for (auto c : g)
            total += bins.at(c).count;
        size_t split = 0;
        while (split + 1 < g.size() && partial * 2 < total)
            partial += bins.at(g[split++]).count;
        Group tail(g.begin() + split, g.end());
        g.resize(split);
        groups.push_back(std::move(tail));
    }
    if (m.cells.empty())
        return;
    for (size_t i = 0; i < groups.size(); i++)
    {
        unsigned sum[3]{}, n = 0;
        for (auto c : groups[i])
        {
            auto &b = bins.at(c);
            b.id = int(i + 1);
            n += b.count;
            for (int k = 0; k < 3; k++)
                sum[k] += b.sum[k];
        }
        unsigned rgb = 0xff000000u;
        for (int k = 0; k < 3; k++)
            rgb |= ((sum[k] + n / 2) / n) << (8 * k);
        m.rgba[i] = rgb;
    }
    for (auto &[p, c] : m.cells)
        c = bins.at(key(c)).id;
}
void fill(Model &m)
{
    auto [w, h, d] = m.size;
    std::vector<unsigned char> state(w * h * d);
    auto index = [&](Point p) { return p[0] + w * (p[1] + h * p[2]); };
    for (auto &[p, c] : m.cells)
        state[index(p)] = 1;
    std::vector<int> open;
    auto visit = [&](Point p) {
        auto &v = state[index(p)];
        if (!v)
        {
            v = 2;
            open.push_back(index(p));
        }
    };
    for (int i = 0; i < 3; ++i)
        for (int u = 0; u < m.size[(i + 1) % 3]; ++u)
            for (int v = 0; v < m.size[(i + 2) % 3]; ++v)
            {
                Point p{};
                p[(i + 1) % 3] = u;
                p[(i + 2) % 3] = v;
                visit(p);
                p[i] = m.size[i] - 1;
                visit(p);
            }
    for (size_t i = 0; i < open.size(); ++i)
        for (int k = 0; k < 3; k++)
            for (int delta : {-1, 1})
            {
                int q = open[i];
                Point p{q % w, (q / w) % h, q / (w * h)};
                p[k] += delta;
                if (p[k] >= 0 && p[k] < m.size[k])
                    visit(p);
            }
    require(state.size() - open.size() <= 1048576, "solid exceeds VOX budget; use surface or lower resolution");
    for (int z = 0; z < d; ++z)
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x)
                if (!state[index({x, y, z})])
                    m.cells[{x, y, z}] = 1;
}
} // namespace
void indexColors(Model &m, int limit)
{
    palette(m, limit);
}
Model voxelize(const std::filesystem::path &path, int resolution, bool solid)
{
    require(resolution >= 2 && resolution <= 256, "resolution must be 2..256");
    require(std::filesystem::file_size(path) <= 32 * 1024 * 1024, "mesh over 32 MiB");
    std::ifstream file(path, std::ios::binary);
    require(bool(file), "cannot open mesh");
    std::vector<Face> faces;
    if (path.extension() == ".obj")
        obj(path, file, faces);
    else
    {
        require(path.extension() == ".gltf" || path.extension() == ".glb", "expected obj/gltf/glb");
        gltf(path, file, faces);
    }
    require(!faces.empty(), "empty mesh");
    V lo = faces.front().v[0], hi = lo;
    for (auto &f : faces)
        for (auto &v : f.v)
            for (int i = 0; i < 3; i++)
            {
                lo[i] = std::min(lo[i], v[i]);
                hi[i] = std::max(hi[i], v[i]);
            }
    auto extent = sub(hi, lo);
    double scale = (resolution - .002) / *std::max_element(extent.begin(), extent.end());
    Model m;
    for (int i = 0; i < 3; i++)
        m.size[i] = std::max(1, int(std::ceil(extent[i] * scale)));

    size_t budget = 240000000;
    for (auto &f : faces)
    {
        for (auto &v : f.v)
            for (int i = 0; i < 3; i++)
                v[i] = (v[i] - lo[i]) * scale + .001;
        raster(m, f, budget);
    }
    palette(m);
    if (solid)
        fill(m);
    require(!m.cells.empty(), "no mesh coverage");
    return m;
}
} // namespace voxelier
