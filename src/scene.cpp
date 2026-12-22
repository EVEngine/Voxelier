#include "scene.hpp"
#include <algorithm>
#include <set>
#include <sstream>
namespace voxelier
{
void require(bool condition, std::string message)
{
    if (!condition)
        throw std::runtime_error(message);
}
int integer(const Json &x, int low, int high)
{
    require(x.is_number_integer() && x.get<double>() >= low && x.get<double>() <= high,
            "expected integer " + std::to_string(low) + ".." + std::to_string(high));
    return x.get<int>();
}
namespace
{
const Json generators = Json::parse(R"({
 "house":[["halfWidth",10,10,22],["depth",14,12,40],["height",10,10,24]],
 "tree":[["radius",5,3,15]],"pine":[["radius",5,3,15]],"bench":[["width",9,4,48]],
 "table":[["width",8,4,48]],"lamp":[["height",8,3,40]],"planter":[["width",6,2,48],["seed",0,0,65535]],"custom":[], "tower":[["height",16,10,40]],"rock":[["radius",5,3,12]],"ranger":[["stride",0,-2,2]],"cart":[["width",8,6,20]],"crystal":[["height",9,5,25]],"island":[["width",40,8,64],["height",12,3,30],["seed",42,0,65535]]
})");
const std::set<std::string> ops = {"symmetry",  "stroke",   "smooth", "erode",    "texture", "terrain",
                                   "mode",      "select",   "all",    "clear",    "box",     "sphere",
                                   "ellipsoid", "cylinder", "cone",   "line",     "curve",   "rotate",
                                   "mirror",    "extrude",  "paint",  "gradient", "shade",   "outline"};
void fields(const Json &object, std::set<std::string> allowed)
{
    require(object.is_object(), "expected object");
    for (auto &[k, v] : object.items())
        require(allowed.contains(k), "unknown field: " + k);
}
void name(const std::string &s)
{
    require(!s.empty() && s.size() <= 64, "name must contain 1..64 bytes");
}
Point point(const Json &j, int low, int high)
{
    require(j.is_array() && j.size() == 3, "expected [x,y,z]");
    return {integer(j[0], low, high), integer(j[1], low, high), integer(j[2], low, high)};
}
void edit(Model &m, const Json &spec, bool palette = false)
{
    auto key = palette ? "palette" : "edits";
    if (!spec.contains(key))
        return;
    auto &list = spec.at(key);
    require(list.is_array() && list.size() <= 256, "expected <=256 commands");
    Studio studio;
    studio.model = std::move(m);
    studio.command("all", {});
    for (auto &cmd : list)
    {
        require(cmd.is_array() && !cmd.empty() && cmd.size() <= 16, "expected [command, integers...]");
        auto op = cmd.at(0).get<std::string>();
        require(palette ? (op == "ramp" || op == "dielectric" || op == "color" || op == "emit" || op == "glass" ||
                           op == "metal")
                        : ops.contains(op),
                "unsupported command: " + op);
        std::vector<int> args;
        for (size_t i = 1; i < cmd.size(); ++i)
            args.push_back(integer(
                cmd[i], -255,
                (op == "ramp" || op == "color") ? 16777215 : (op == "texture" || op == "terrain" ? 65535 : 256)));
        studio.command(op, args);
    }
    m = std::move(studio.model);
}
struct Bounds
{
    Point lo{256, 256, 256}, hi{};
    void add(Point p)
    {
        for (int i = 0; i < 3; ++i)
        {
            lo[i] = std::min(lo[i], p[i]);
            hi[i] = std::max(hi[i], p[i]);
        }
    }
    Json json() const
    {
        return Json::array({lo, hi});
    }
};
Model buildPart(const Json &part, const Model &palette)
{
    fields(part, {"generator", "args", "edits"});
    auto gen = part.at("generator").get<std::string>();
    auto &params = generators.at(gen);
    auto args = part.value("args", Json::array());
    require(args.is_array() && args.size() <= params.size(), "invalid generator args");
    auto m = palette;
    if (gen != "custom")
    {
        std::ostringstream code;
        code << "vx." << gen << "(0,0,0";
        for (size_t i = 0; i < params.size(); ++i)
        {
            auto &p = params[i];
            code << "," << integer(i < args.size() ? args[i] : p[1], p[2], p[3]);
        }
        code << ");";
        std::istringstream input(code.str());
        m = script(input, std::move(m));
    }
    edit(m, part);
    require(!m.cells.empty(), "empty part");
    return m;
}
} // namespace
void process(Model &m, const Json &program)
{
    fields(program, {"palette", "edits", "colors"});
    edit(m, program, true);
    edit(m, program);
    require(!m.cells.empty(), "empty edit");
    if (program.contains("colors"))
    {
        Studio s;
        s.model = std::move(m);
        s.command("quantize", {integer(program.at("colors"), 1, 255)});
        m = std::move(s.model);
    }
}
Json catalog()
{
    return {
        {"generators", generators},
        {"creative", artCatalog()},
        {"art", "symmetry(mask): reflect new brushes in selection, X=1 Y=2 Z=4, combine by addition, off=0. "
                "stroke(x,y,z,X,Y,Z,r,id), smooth(iterations), erode(iterations,minNeighbors), "
                "texture(first,last,scale,seed), terrain(first,last,scale,seed,height). Palette "
                "ramp(first,last,rgb24,rgb24), dielectric(id,roughness0..100,ior100..250). process program accepts "
                "palette, edits and optional colors for final quantization."},
        {"clip", "Object with scene, fps (1..60), frames (1..64 independent scene merge patches), optional tracks "
                 "mapping instance names to sorted [frame,x,y,z,turns] arrays starting at frame 0. Linear translation, "
                 "stepped rotation. PACK uses shared palette."},
        {"parameterOrder", "[name,default,min,max]; args positional, trailing defaults optional"},
        {"commands", ops},
        {"palette", "color(id,rgb24), emit(id,strength0..100,power0..4), metal/glass(id,roughness0..100). IDs 1..20: "
                    "ink,wood,honey,cream,red,orange,glowing "
                    "gold,teal,jade,leaf,lime,slate,stone,water,pink,white,bark,sand,ocean,mint."},
        {"syntax",
         "Arrays [name, integer arguments...]. box/select(x,y,z,X,Y,Z[,id only for box]), sphere(x,y,z,r,id), "
         "ellipsoid(x,y,z,rx,ry,rz,id), cone/cylinder(x,y,z,r,h,id), line/curve(2 or 4 xyz points,id), mode(0 union/1 "
         "subtract/2 intersect), all(), clear(), paint/shade/outline(id), mirror(axis,value), rotate(axis,turns), "
         "extrude(axis,distance), gradient(axis,first,last). XYZ axes 0,1,2."},
        {"coordinates", "Z up. Part canvas 64 cubed. Inclusive edits. Turns CCW around local Z then align occupied "
                        "minimum to at. Later layers overwrite; within layer last lexical instance wins."},
        {"example",
         Json::parse(
             R"({"size":[32,32,32],"palette":[["color",21,16711935]],"layers":[{"name":"props","visible":true}],"parts":{"oak":{"generator":"tree","args":[4]},"block":{"generator":"custom","edits":[["box",0,0,0,3,3,2,21]]}},"instances":{"a":{"part":"oak","layer":"props","at":[2,2,0],"turns":0,"remap":{"11":10},"edits":[["select",0,0,0,8,8,1],["paint",2]]},"b":{"part":"block","layer":"props","at":[15,15,0]}}})")}};
}
Assembly assemble(const Json &j)
{
    fields(j, {"size", "layers", "parts", "instances", "palette"});
    Assembly result;
    auto &m = result.model;
    m.size = point(j.at("size"), 1, 256);
    std::istringstream init("size(64,64,64);vx.palette();box(0,0,0,0,0,0,1);");
    auto palette = script(init);
    palette.cells.clear();
    edit(palette, j, true);
    m.rgba = palette.rgba;
    m.materials = palette.materials;
    auto &parts = j.at("parts");
    auto &layers = j.at("layers");
    auto &items = j.at("instances");
    require(parts.is_object() && parts.size() <= 64 && layers.is_array() && layers.size() <= 64 && items.is_object() &&
                items.size() <= 512,
            "expected parts object (<=64), layers array (<=64), instances object (<=512)");
    std::map<std::string, Model> cache;
    auto &info = result.info;
    info["layers"] = layers;
    size_t cost = 0;
    for (auto &[id, p] : parts.items())
    {
        name(id);
        try
        {
            auto &part = cache[id];
            part = buildPart(p, palette);
            cost += part.cells.size();
            require(cost <= 2097152, "part budget exceeded");
            info["parts"][id] = part.cells.size();
        }
        catch (const std::exception &e)
        {
            throw std::runtime_error("part " + id + ": " + e.what());
        }
    }
    std::set<std::string> seen;
    size_t overlaps = 0;
    for (auto &layer : layers)
    {
        fields(layer, {"name", "visible"});
        auto label = layer.at("name").get<std::string>();
        name(label);
        require(seen.insert(label).second, "duplicate layer " + label);
        bool visible = layer.value("visible", true);
        for (auto &[id, item] : items.items())
        {
            if (item.at("layer") != label)
                continue;
            try
            {
                name(id);
                fields(item, {"part", "layer", "at", "turns", "remap", "edits"});
                auto ref = item.at("part").get<std::string>();
                require(cache.contains(ref), "missing part " + ref);
                auto &base = cache.at(ref);
                Model copy;
                if (item.contains("edits"))
                {
                    copy = base;
                    edit(copy, item);
                }
                auto &part = item.contains("edits") ? copy : base;
                cost += part.cells.size();
                require(!part.cells.empty() && cost <= 4194304, "empty instance or scene budget exceeded");
                auto at = point(item.at("at"), 0, 255);
                int turns = integer(item.value("turns", Json(0)), 0, 3);
                auto rotate = [&](Point p) {
                    for (int i = 0; i < turns; ++i)
                        p = {-p[1], p[0], p[2]};
                    return p;
                };
                auto remap = item.value("remap", Json::object());
                require(remap.is_object(), "expected remap object");
                std::map<int, int> mapping;
                for (auto &[k, v] : remap.items())
                {
                    int from = std::stoi(k), to = integer(v, 1, 255);
                    require(std::to_string(from) == k && from >= 1 && from <= 255 && m.rgba[to - 1],
                            "bad palette remap");
                    mapping[from] = to;
                }
                Bounds local, world;
                for (auto &[p, c] : part.cells)
                    local.add(rotate(p));
                for (auto &[p, c] : part.cells)
                {
                    auto q = rotate(p);
                    for (int i = 0; i < 3; ++i)
                    {
                        q[i] += at[i] - local.lo[i];
                        require(q[i] < m.size[i], "outside scene at " + Json(q).dump());
                    }
                    world.add(q);
                    if (!visible)
                        continue;
                    if (m.cells.contains(q))
                    {
                        ++overlaps;
                        auto &count = info["collisions"][result.owners.at(q)][id];
                        count = count.is_null() ? 1 : count.get<int>() + 1;
                    }
                    m.cells[q] = mapping.contains(c) ? mapping.at(c) : c;
                    result.owners[q] = id;
                    require(m.cells.size() <= 1048576, "too many occupied voxels");
                }
                info["instances"][id] = {{"part", ref},
                                         {"layer", label},
                                         {"visible", visible},
                                         {"bounds", world.json()},
                                         {"voxels", part.cells.size()}};
            }
            catch (const std::exception &e)
            {
                throw std::runtime_error("instance " + id + ": " + e.what());
            }
        }
    }
    for (auto &[id, item] : items.items())
        require(seen.contains(item.at("layer").get<std::string>()), "unknown layer on " + id);
    require(!m.cells.empty(), "no visible voxels");
    info["overwrites"] = overlaps;
    info["voxels"] = m.cells.size();
    info["size"] = m.size;
    return result;
}
std::string sceneGraph(const Json &j)
{
    auto assembled = assemble(j);
    auto &parts = j.at("parts");
    auto &layers = j.at("layers");
    auto &items = j.at("instances");
    require(items.size() <= 256, "scene graph supports at most 256 instances");
    std::istringstream init("size(64,64,64);vx.palette();box(0,0,0,0,0,0,1);");
    auto palette = script(init);
    palette.cells.clear();
    edit(palette, j, true);
    std::map<std::string, Model> cache;
    for (auto &[id, p] : parts.items())
        cache[id] = buildPart(p, palette);
    std::vector<Model> models;
    std::vector<SceneLayer> graphLayers;
    std::vector<SceneNode> nodes;
    for (auto &layer : layers)
        graphLayers.push_back({layer.at("name").get<std::string>(), !layer.value("visible", true)});
    for (size_t layerIndex = 0; layerIndex < layers.size(); ++layerIndex)
    {
        auto label = layers[layerIndex].at("name").get<std::string>();
        for (auto &[id, item] : items.items())
        {
            if (item.at("layer") != label)
                continue;
            Model part = cache.at(item.at("part").get<std::string>());
            if (item.contains("edits"))
                edit(part, item);
            auto remap = item.value("remap", Json::object());
            std::map<int, int> mapping;
            for (auto &[k, v] : remap.items())
                mapping[std::stoi(k)] = integer(v, 1, 255);
            int turns = integer(item.value("turns", Json(0)), 0, 3);
            auto rotate = [&](Point p) {
                for (int i = 0; i < turns; ++i)
                    p = {-p[1], p[0], p[2]};
                return p;
            };
            Bounds local;
            std::map<Point, int> rotated;
            for (auto &[p, c] : part.cells)
            {
                auto q = rotate(p);
                local.add(q);
                rotated[q] = mapping.contains(c) ? mapping.at(c) : c;
            }
            Model baked;
            baked.rgba = assembled.model.rgba;
            baked.materials = assembled.model.materials;
            baked.size = {1, 1, 1};
            for (auto &[p, c] : rotated)
            {
                Point s{p[0] - local.lo[0], p[1] - local.lo[1], p[2] - local.lo[2]};
                for (int i = 0; i < 3; ++i)
                    baked.size[i] = std::max(baked.size[i], s[i] + 1);
                baked.cells[s] = c;
            }
            auto at = point(item.at("at"), 0, 255);
            SceneNode node;
            node.name = id;
            node.model = int(models.size());
            node.layer = int(layerIndex);
            for (int i = 0; i < 3; ++i)
                node.translation[i] = at[i] + baked.size[i] / 2;
            models.push_back(std::move(baked));
            nodes.push_back(std::move(node));
        }
    }
    std::ostringstream out;
    write_scene(models, graphLayers, nodes, out);
    return out.str();
}
Json analyze(Assembly &scene, int limit)
{
    auto &m = scene.model;
    std::set<Point> todo;
    for (auto &[p, c] : m.cells)
        todo.insert(p);
    size_t components = 0, floating = 0, singles = 0, removed = 0;
    Json details = Json::array();
    while (!todo.empty())
    {
        std::vector<Point> queue{*todo.begin()};
        todo.erase(todo.begin());
        Bounds b;
        std::set<std::string> owners;
        for (size_t i = 0; i < queue.size(); ++i)
        {
            auto p = queue[i];
            b.add(p);
            if (!scene.owners.empty())
                owners.insert(scene.owners.at(p));
            for (int axis = 0; axis < 3; ++axis)
                for (int d : {-1, 1})
                {
                    auto q = p;
                    q[axis] += d;
                    if (todo.erase(q))
                        queue.push_back(q);
                }
        }
        bool air = b.lo[2] > 0;
        ++components;
        floating += air;
        singles += queue.size() == 1;
        bool drop = air && queue.size() <= size_t(limit);
        if (drop)
        {
            removed += queue.size();
            for (auto &p : queue)
                m.cells.erase(p);
        }
        if (details.size() < 128)
            details.push_back({{"bounds", b.json()},
                               {"voxels", queue.size()},
                               {"floating", air},
                               {"instances", owners},
                               {"removed", drop}});
    }
    require(!m.cells.empty(), "repair would remove entire model");
    return {{"components", components},
            {"floating", floating},
            {"singletons", singles},
            {"removedVoxels", removed},
            {"voxels", m.cells.size()},
            {"details", details},
            {"truncated", components > details.size()}};
}
} // namespace voxelier
