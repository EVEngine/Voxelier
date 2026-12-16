#include "scene.hpp"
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
void obj(std::istream &file, std::vector<Face> &faces)
{
    std::vector<V> points;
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
        else if (key == "f")
        {
            std::vector<V> poly;
            std::string token;
            while (in >> token && !token.starts_with("#"))
            {
                auto prefix = token.substr(0, token.find('/'));
                size_t end = 0;
                long long i = std::stoll(prefix, &end);
                require(end == prefix.size() && i && std::abs(double(i)) <= points.size(), "bad OBJ index");
                poly.push_back(points[i > 0 ? i - 1 : static_cast<long long>(points.size()) + i]);
                require(poly.size() <= 4096, "too many polygon vertices");
            }
            require(poly.size() >= 3, "bad OBJ polygon");
            for (size_t i = 2; i < poly.size(); i++)
                add(faces, {{poly[0], poly[i - 1], poly[i]}, neutral});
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
                for (int v = 0; v < 3; v++)
                {
                    float p[3];
                    size_t idx = prim.indices ? cgltf_accessor_read_index(prim.indices, k + v) : k + v;
                    require(idx < pos->count && cgltf_accessor_read_float(pos, idx, p, 3), "bad vertex");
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
void raster(Model &m, Face &f, int id, size_t &budget)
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
                    m.cells[{x, y, z}] = id;
            }
}
void fill(Model &m)
{
    auto [w, h, d] = m.size;
    std::vector<unsigned char> state(w * h * d);
    auto index = [&](Point p) { return p[0] + w * (p[1] + h * p[2]); };
    for (auto &[p, c] : m.cells)
        state[index(p)] = 1;
    std::vector<Point> open;
    auto visit = [&](Point p) {
        auto &v = state[index(p)];
        if (!v)
        {
            v = 2;
            open.push_back(p);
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
                auto p = open[i];
                p[k] += delta;
                if (p[k] >= 0 && p[k] < m.size[k])
                    visit(p);
            }
    for (int z = 0; z < d; ++z)
        for (int y = 0; y < h; ++y)
            for (int x = 0; x < w; ++x)
                if (!state[index({x, y, z})])
                    m.cells[{x, y, z}] = 1;
}
} // namespace
Model voxelize(const std::filesystem::path &path, int resolution, bool solid)
{
    require(resolution >= 2 && resolution <= 100, "resolution must be 2..100");
    require(std::filesystem::file_size(path) <= 32 * 1024 * 1024, "mesh over 32 MiB");
    std::ifstream file(path, std::ios::binary);
    require(bool(file), "cannot open mesh");
    std::vector<Face> faces;
    if (path.extension() == ".obj")
        obj(file, faces);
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
    std::map<unsigned, int> colors;
    size_t budget = 80000000;
    for (auto &f : faces)
    {
        auto &id = colors[f.rgb];
        require(colors.size() <= 255, "more than 255 base colors");
        if (!id)
        {
            id = int(colors.size());
            m.rgba[id - 1] = f.rgb;
        }
        for (auto &v : f.v)
            for (int i = 0; i < 3; i++)
                v[i] = (v[i] - lo[i]) * scale + .001;
        raster(m, f, id, budget);
    }
    if (solid)
        fill(m);
    require(!m.cells.empty(), "no mesh coverage");
    return m;
}
} // namespace voxelier
