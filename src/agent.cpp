#include "scene.hpp"
#include <algorithm>
#include <cctype>
#include <cstdio>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <sstream>
namespace
{
using namespace voxelier;
namespace fs = std::filesystem;
constexpr size_t maxJson = 1048576;
Json parse(const std::string &bytes)
{
    require(bytes.size() <= maxJson, "JSON over 1 MiB");
    return Json::parse(bytes, [](int depth, Json::parse_event_t, const Json &) {
        require(depth <= 40, "JSON too deep");
        return true;
    });
}
Json read(const fs::path &path)
{
    std::ifstream f(path, std::ios::binary);
    require(bool(f), "cannot open JSON");
    std::string bytes(maxJson + 1, '\0');
    f.read(bytes.data(), bytes.size());
    bytes.resize(f.gcount());
    return parse(bytes);
}
fs::path leaf(const fs::path &root, const std::string &s, std::string ext = "")
{
    auto dot = s.find('.');
    require(dot != 0 && dot <= 96 &&
                s.find_first_not_of("ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789_-.", 0) ==
                    std::string::npos,
            "use a simple filename under root");
    auto suffix = s.substr(dot);
    require((ext == "image"  ? (suffix == ".png" || suffix == ".jpg" || suffix == ".jpeg")
             : ext == "mesh" ? (suffix == ".obj" || suffix == ".gltf" || suffix == ".glb")
             : ext.empty()   ? (suffix == ".vox" || suffix == ".json")
                             : ext == suffix),
            "expected " + (ext.empty() ? std::string(".vox or .json") : ext));
    auto stem = s.substr(0, dot);
    for (auto &c : stem)
        c = char(std::toupper(static_cast<unsigned char>(c)));
    require(stem != "CON" && stem != "AUX" && stem != "PRN" && stem != "NUL" &&
                !(stem.size() == 4 && (stem.starts_with("COM") || stem.starts_with("LPT")) && std::isdigit(stem[3])),
            "reserved filename");
    auto p = root / s;
    auto status = fs::symlink_status(p);
    require(!fs::exists(status) || (fs::is_regular_file(status) && fs::hard_link_count(p) == 1),
            "links and special files forbidden");
    return p;
}
void save(const fs::path &path, const std::string &bytes)
{
#ifdef _WIN32
    auto f = _wfopen(path.c_str(), L"wbx");
#else
    auto f = std::fopen(path.c_str(), "wbx");
#endif
    require(f != nullptr, "cannot create output; choose a new filename");
    bool ok = std::fwrite(bytes.data(), 1, bytes.size(), f) == bytes.size();
    if (std::fclose(f) != 0 || !ok)
    {
        fs::remove(path);
        throw std::runtime_error("write failed");
    }
}
void exportVox(const Model &m, const fs::path &p)
{
    std::ostringstream stream;
    write_vox(m, stream);
    save(p, stream.str());
}
void exportVoxBytes(const fs::path &p, const std::string &bytes)
{
    save(p, bytes);
}
Assembly load(const fs::path &path)
{
    if (path.extension() == ".json")
        return assemble(read(path));
    require(path.extension() == ".vox", "expected .json or .vox");
    std::ifstream f(path, std::ios::binary);
    require(bool(f), "cannot open VOX");
    Assembly a;
    a.model = read_vox(f);
    a.info = {{"size", a.model.size}, {"voxels", a.model.cells.size()}};
    return a;
}
std::string base64(const std::string &bytes)
{
    const char *alphabet = "ABCDEFGHIJKLMNOPQRSTUVWXYZabcdefghijklmnopqrstuvwxyz0123456789+/";
    std::string out;
    unsigned buffer = 0;
    int bits = 0;
    for (unsigned char c : bytes)
    {
        buffer = (buffer << 8) | c;
        bits += 8;
        while (bits >= 6)
        {
            bits -= 6;
            out += alphabet[(buffer >> bits) & 63];
        }
    }
    if (bits)
        out += alphabet[(buffer << (6 - bits)) & 63];
    while (out.size() % 4)
        out += '=';
    return out;
}
struct Tool
{
    std::string description;
    std::vector<std::string> keys;
};
const std::map<std::string, Tool> tools = {
    {"voxelier_doctor", {"Check build features, limits and suggested tool sequences.", {}}},
    {"voxelier_files", {"List up to 256 supported filenames in the workspace without reading contents.", {}}},
    {"voxelier_models", {"List local models in a VOX or PACK, including zero-based indices and sizes.", {"source"}}},
    {"voxelier_extract",
     {"Extract a local model by zero-based index. Drops scene transforms.", {"source", "index", "output"}}},
    {"voxelier_pack",
     {"Pack 2..256 single-model VOX files in order with identical palettes and materials.", {"sources", "output"}}},
    {"voxelier_catalog",
     {"Start here. Get a complete example, generator ranges, palette and local edit commands.", {}}},
    {"voxelier_create", {"Validate and create a new editable .json scene. See voxelier_catalog.", {"scene", "output"}}},
    {"voxelier_inspect",
     {"Return visible counts, named part sizes, instance bounds, overlaps and editable scene source for JSON.",
      {"source"}}},
    {"voxelier_patch",
     {"Apply JSON Merge Patch to a .json scene. Objects merge, arrays replace, null deletes. Always choose a fresh "
      ".json output.",
      {"source", "patch", "output"}}},
    {"voxelier_export", {"Flatten visible layers into a new MagicaVoxel .vox file.", {"source", "output"}}},
    {"voxelier_graph",
     {"Write a MagicaVoxel scene graph with instances, layers and baked rotations. Hidden layers stay in the file.",
      {"source", "output"}}},
    {"voxelier_analyze",
     {"Find face-connected islands and singletons. Floating means disconnected from Z=0. Returns up to 128 bounds and "
      "owners.",
      {"source"}}},
    {"voxelier_repair",
     {"Remove floating components of at most max_size voxels. Saves a new flattened .vox. Review intentional suspended "
      "details first.",
      {"source", "max_size", "output"}}},
#ifdef VOXELIER_SURFACE
    {"voxelier_render",
     {"Save and return a CPU path-traced PNG. Optional light fields fog and warmth 0..1, azimuth -360..360 degrees, "
      "sun and sky 0..16.",
      {"source", "view", "light", "output"}}},
    {"voxelier_sheet",
     {"Render an inline clip to a new transparent PNG atlas, row major, stable camera. See catalog.",
      {"clip", "view", "size", "columns", "output"}}},
#endif
    {"voxelier_iterate",
     {"Reconstruct a front/right/back/left sheet and optimize visible depth and colors against four unlit renders. "
      "Returns accepted and rejected trials. Steps 1..6.",
      {"source", "category", "edge", "steps", "output"}}},
    {"voxelier_author",
     {"Build VOX from 2x2 front/right/back/left sheet with flat background. Returns alignment, view IoU, inferred "
      "materials and named part counts. Category guides heuristics.",
      {"source", "category", "edge", "output"}}},
    {"voxelier_part",
     {"Extract one heuristic label returned by author on the original canvas. Use all to list and copy all parts.",
      {"source", "category", "label", "output"}}},
    {"voxelier_project",
     {"Export a full-canvas orthographic color or depth PNG for reconstruction. Returns the image.",
      {"source", "output", "axis", "channel"}}},
    {"voxelier_cutout",
     {"Remove border-connected background using corner color and RGB tolerance. Output a transparent PNG.",
      {"source", "output", "tolerance"}}},
    {"voxelier_reconstruct",
     {"Intersect registered silhouettes and optional depth maps into a new VOX. See catalog for plan example.",
      {"plan", "output"}}},
    {"voxelier_compare",
     {"Measure per-view silhouette IoU, error pixel bounds and depth mismatches. Read only.", {"source", "plan"}}},
    {"voxelier_correct",
     {"Carve contradicted cells and add missing ray support. Write new VOX and report agreement before and after.",
      {"source", "plan", "output"}}},
    {"voxelier_reference",
     {"Convert PNG/JPEG to a VOX extrusion, luminance relief or rounded silhouette. Alpha below 128 is empty. Size is "
      "longest image edge.",
      {"source", "resolution", "depth", "mode", "colors", "output"}}},
    {"voxelier_style",
     {"Recolor diffuse palette by brightness. Use auto, ember, lagoon, forest, frost, orchid or a local PNG/JPEG "
      "filename.",
      {"source", "style", "output"}}},
    {"voxelier_autorig",
     {"Estimate an editable six-bone walk rig for a front-facing upright biped. Save JSON, inspect before game export.",
      {"source", "output"}}},
    {"voxelier_score",
     {"Check grounding, floating components, singletons and palette contrast. Returns heuristic score, symmetry and "
      "suggestions.",
      {"source"}}},
#ifdef VOXELIER_SURFACE
    {"voxelier_refine",
     {"Render and compare palette adjustments in one view. Save the best diffuse palette as VOX with per-trial "
      "metrics. No geometry changes.",
      {"source", "view", "steps", "output"}}},
#endif
    {"voxelier_game",
     {"Export greedy Y-up GLB from JSON/VOX. LOD 0..4. Use rig [] for static or ordered bones "
      "{name,parent,pivot,box,keys}. Inclusive XYZ boxes, keys [seconds,qx,qy,qz,qw].",
      {"source", "output", "lod", "rig"}}},
    {"voxelier_voxelize",
     {"Convert a local OBJ, glTF or GLB mesh to a new VOX. Resolution is longest axis.",
      {"source", "resolution", "fill", "output"}}},
    {"voxelier_process",
     {"Apply program {palette,edits,colors} to flattened JSON or VOX. Outputs new VOX. See catalog for sculpt, "
      "texture, terrain and quantization.",
      {"source", "program", "output"}}},
    {"voxelier_animate",
     {"Compile an inline clip to VOX PACK frames. Save returned fps separately. See catalog.", {"clip", "output"}}},
#ifdef VOXELIER_SURFACE
    {"voxelier_preview",
     {"Render a 320px PNG from iso, front, back, left, right, top or three-quarter view.", {"source", "view"}}},
#endif
};
Json list()
{
    Json result = Json::array();
    for (auto &[id, t] : tools)
    {
        Json props = Json::object();
        bool write = false;
        for (auto &k : t.keys)
        {
            write |= k == "output";
            props[k] = {{"type", k == "scene" || k == "patch" ? "object" : k == "max_size" ? "integer" : "string"}};
            if (k == "source" || k == "output")
                props[k]["description"] = "Simple filename under server root (.json or .vox), no directories.";
            if (k == "clip" || k == "program")
                props[k] = {{"type", "object"}};
            if (k == "size" || k == "columns" || k == "resolution")
                props[k] = {{"type", "integer"},
                            {"minimum", k == "columns" ? 1
                                        : k == "size"  ? 16
                                                       : 2},
                            {"maximum", k == "columns" ? 64
                                        : k == "size"  ? 512
                                                       : 256}};
            if (k == "lod")
                props[k] = {{"type", "integer"}, {"minimum", 0}, {"maximum", 4}};
            if (k == "rig")
                props[k] = {{"type", "array"}, {"items", {{"type", "object"}}}, {"maxItems", 128}};
            if (k == "output")
                props[k]["description"] =
                    (id == "voxelier_create" || id == "voxelier_patch" || id == "voxelier_autorig")
                        ? "New .json filename under root"
                        : "New .vox filename under root";
            if (k == "output" && id == "voxelier_game")
                props[k]["description"] = "New .glb filename under root";
            if (k == "steps" || k == "depth" || k == "colors")
                props[k] = {{"type", "integer"},
                            {"minimum", 1},
                            {"maximum", k == "steps"   ? 6
                                        : k == "depth" ? 256
                                                       : 255}};
            if (k == "category")
                props[k]["enum"] = {"character", "building", "plant", "prop"};
            if (k == "edge")
                props[k] = {{"type", "integer"}, {"minimum", 16}, {"maximum", 96}};
            if (k == "source" && (id == "voxelier_author" || id == "voxelier_iterate"))
                props[k]["description"] = "Local PNG or JPEG turnaround sheet";
            if (k == "axis")
                props[k]["enum"] = {"front", "back", "left", "right", "top", "bottom"};
            if (k == "channel")
                props[k]["enum"] = {"color", "depth"};
            if (k == "tolerance")
                props[k] = {{"type", "integer"}, {"minimum", 0}, {"maximum", 255}};
            if (k == "plan")
                props[k] = Json::parse(
                    R"({"type":"object","required":["size","views"],"properties":{"size":{"type":"array","minItems":3,"maxItems":3,"items":{"type":"integer","minimum":1,"maximum":256}},"colors":{"type":"integer","minimum":1,"maximum":255},"views":{"type":"object","minProperties":2,"maxProperties":6,"additionalProperties":{"type":"object","required":["image"],"properties":{"image":{"type":"string"},"depth":{"type":"string"},"tolerance":{"type":"integer"}}}}}})");
            if (k == "mode")
                props[k]["enum"] = {"flat", "relief", "round"};
            if (k == "source" && (id == "voxelier_reference" || id == "voxelier_cutout"))
                props[k]["description"] = "Local PNG or JPEG filename";
            if (k == "fill")
                props[k]["enum"] = {"surface", "solid"};
            if (k == "source" && id == "voxelier_voxelize")
                props[k]["description"] = "Simple .obj, .gltf or .glb filename under root";
            if (k == "light")
                props[k] = {{"type", "object"}};
            if (k == "output" && (id == "voxelier_sheet" || id == "voxelier_render" || id == "voxelier_project" ||
                                  id == "voxelier_cutout"))
                props[k]["description"] = "New .png filename under root";
            if (k == "view")
                props[k]["enum"] = {"iso", "front", "back", "left", "right", "top", "bottom", "three-quarter"};
            if (k == "scene")
                props[k] = Json::parse(R"({
                  "type":"object","additionalProperties":false,
                  "required":["size","layers","parts","instances"],
                  "properties":{
                    "size":{"type":"array","minItems":3,"maxItems":3,"items":{"type":"integer","minimum":1,"maximum":256}},
                    "layers":{"type":"array","minItems":1,"maxItems":64,"items":{"type":"object","required":["name"],"properties":{"name":{"type":"string"},"visible":{"type":"boolean"}}}},
                    "parts":{"type":"object","maxProperties":64,"additionalProperties":{"type":"object","required":["generator"],"properties":{"generator":{"type":"string"},"args":{"type":"array","items":{"type":"integer"}},"edits":{"type":"array"}}}},
                    "instances":{"type":"object","maxProperties":512,"additionalProperties":{"type":"object","required":["part","layer","at"],"properties":{"part":{"type":"string"},"layer":{"type":"string"},"at":{"type":"array","minItems":3,"maxItems":3,"items":{"type":"integer"}},"turns":{"type":"integer","minimum":0,"maximum":3},"remap":{"type":"object"},"edits":{"type":"array"}}}},
                    "palette":{"type":"array"}
                  }
                })");
            if (k == "index")
                props[k] = {{"type", "integer"}, {"minimum", 0}, {"maximum", 255}};
            if (k == "sources")
                props[k] = {{"type", "array"},
                            {"minItems", 2},
                            {"maxItems", 256},
                            {"items", {{"type", "string"}, {"pattern", "^[A-Za-z0-9_-]{1,96}[.]vox$"}}}};
            if ((id == "voxelier_extract" || id == "voxelier_models" || id == "voxelier_pack") &&
                (k == "source" || k == "output"))
                props[k]["description"] = k == "source" ? "Workspace VOX filename" : "New workspace VOX filename";
            if (k == "max_size")
            {
                props[k]["minimum"] = 1;
                props[k]["maximum"] = 1048576;
            }
        }
        result.push_back(
            {{"name", id},
             {"description", t.description},
             {"inputSchema",
              {{"type", "object"}, {"properties", props}, {"required", t.keys}, {"additionalProperties", false}}},
             {"annotations",
              {{"readOnlyHint", !write},
               {"destructiveHint", false},
               {"openWorldHint", false},
               {"idempotentHint", !write}}}});
    }
    return result;
}
Json meshFile(const fs::path &in, const fs::path &out, int resolution, std::string fill)
{
    require(fill == "solid" || fill == "surface", "expected solid or surface");
    auto m = voxelize(in, resolution, fill == "solid");
    exportVox(m, out);
    return {{"size", m.size}, {"voxels", m.cells.size()}};
}
Json clipFile(const Json &clip, const fs::path &out, bool sheet, std::string view = "", int size = 0, int columns = 0)
{
    auto frames = animate(clip);
    Json info = {{"fps", clip.at("fps")}, {"frames", frames.size()}};
    if (sheet)
    {
#ifdef VOXELIER_SURFACE
        require(columns >= 1 && columns <= int(frames.size()) && size >= 16 && size <= 512,
                "invalid sheet columns or size");
        save(out, sprites(frames, view, size, columns));
        info["columns"] = columns;
        info["tile"] = size;
#else
        throw std::runtime_error("sheet requires engine build");
#endif
    }
    else
    {
        std::ostringstream bytes;
        write_pack(frames, bytes);
        save(out, bytes.str());
    }
    return info;
}
Json call(const fs::path &root, const std::string &id, const Json &a, std::string &image, bool local = false)
{
    auto resolve = [&](const std::string &filename, std::string ext = "") -> fs::path {
        if (!local)
            return leaf(root, filename, ext);
        fs::path p = filename;
        auto suffix = p.extension().string();
        require(ext == "image" ? (suffix == ".png" || suffix == ".jpg" || suffix == ".jpeg")
                : ext.empty()  ? (suffix == ".json" || suffix == ".vox")
                               : suffix == ext,
                "wrong file extension");
        return p;
    };
    require(tools.contains(id), "unknown tool");
    auto &keys = tools.at(id).keys;
    require(a.is_object(), "expected arguments object");
    for (auto &[key, v] : a.items())
        require(std::find(keys.begin(), keys.end(), key) != keys.end(), "unexpected argument " + key);
    for (auto &k : keys)
        require(a.contains(k), "missing " + k);
    if (id == "voxelier_doctor")
    {
        Json result = {{"version", VOXELIER_VERSION},
                       {"toolCount", tools.size()},
                       {"maxRequestBytes", maxJson},
                       {"newOutputsOnly", true},
                       {"renderer", tools.contains("voxelier_render")},
                       {"vision", false},
                       {"start", {"voxelier_files", "voxelier_catalog", "voxelier_inspect"}},
                       {"sheetWorkflow", {"voxelier_iterate", "voxelier_analyze", "voxelier_game"}}};
#ifdef VOXELIER_VULKAN
        result["vulkanCompiled"] = true;
#else
        result["vulkanCompiled"] = false;
#endif
        return result;
    }
    if (id == "voxelier_files")
    {
        std::set<std::string> files;
        size_t count = 0;
        for (auto &entry : fs::directory_iterator(root))
        {
            auto name = entry.path().filename().u8string();
            std::string s(name.begin(), name.end());
            auto pos = s.find('.');
            if (pos == s.npos)
                continue;
            auto ext = s.substr(pos);
            static const std::set<std::string> allowed = {".vox",  ".json", ".png",  ".jpg",
                                                          ".jpeg", ".glb",  ".gltf", ".obj"};
            if (!allowed.contains(ext))
                continue;
            try
            {
                if (!fs::is_regular_file(leaf(root, s, ext)))
                    continue;
            }
            catch (const std::exception &)
            {
                continue;
            }
            ++count;
            files.insert(s);
            if (files.size() > 256)
                files.erase(std::prev(files.end()));
        }
        return {{"files", files}, {"total", count}, {"truncated", count > files.size()}};
    }
    if (id == "voxelier_models" || id == "voxelier_extract")
    {
        std::ifstream input(resolve(a.at("source"), ".vox"), std::ios::binary);
        require(bool(input), "cannot open VOX");
        auto doc = read_document(input);
        if (id == "voxelier_extract")
        {
            int index = integer(a.at("index"), 0, 255);
            require(size_t(index) < doc.models.size(), "invalid index; list models with voxelier_models");
            auto &m = doc.models[index];
            exportVox(m, resolve(a.at("output"), ".vox"));
            return {{"output", a.at("output")}, {"voxels", m.cells.size()}, {"size", m.size}};
        }
        Json models = Json::array();
        for (auto &m : doc.models)
            models.push_back({{"index", models.size()}, {"size", m.size}, {"voxels", m.cells.size()}});
        return {{"models", models}, {"metadataChunks", doc.metadata_chunks}};
    }
    if (id == "voxelier_pack")
    {
        auto &inputs = a.at("sources");
        require(inputs.is_array() && inputs.size() >= 2 && inputs.size() <= 256, "expected 2..256 source VOX files");
        std::vector<Model> models;
        size_t total = 0;
        for (auto &item : inputs)
        {
            models.push_back(load(resolve(item, ".vox")).model);
            total += models.back().cells.size();
            require(total <= 1048576, "PACK voxel limit exceeded");
        }
        std::ostringstream bytes;
        write_pack(models, bytes);
        save(resolve(a.at("output"), ".vox"), bytes.str());
        return {{"output", a.at("output")}, {"models", models.size()}, {"voxels", total}};
    }
    if (id == "voxelier_catalog")
        return catalog();
    if (id == "voxelier_author" || id == "voxelier_iterate" || id == "voxelier_part")
    {
        Model m;
        Json stats;
        if (id == "voxelier_author" || id == "voxelier_iterate")
            stats = author(resolve(a.at("source"), "image"), a.at("category"), integer(a.at("edge"), 16, 96), m,
                           id == "voxelier_iterate" ? integer(a.at("steps"), 1, 6) : 0);
        else
        {
            m = load(resolve(a.at("source"))).model;
            stats = extractPart(m, a.at("category"), a.at("label"));
        }
        exportVox(m, resolve(a.at("output"), ".vox"));
        stats["output"] = a.at("output");
        return stats;
    }
    if (id == "voxelier_create" || id == "voxelier_patch")
    {
        auto out = resolve(a.at("output"), ".json");
        Json doc;
        if (id == "voxelier_create")
            doc = a.at("scene");
        else
        {
            require(a.at("patch").is_object(), "expected patch object");
            doc = read(leaf(root, a.at("source"), ".json"));
            doc.merge_patch(a.at("patch"));
        }
        auto bytes = doc.dump();
        require(bytes.size() <= maxJson, "scene too large");
        auto info = assemble(doc).info;
        save(out, bytes);
        info["output"] = a.at("output");
        return info;
    }
    if (id == "voxelier_voxelize")
        return meshFile(leaf(root, a.at("source"), "mesh"), resolve(a.at("output"), ".vox"),
                        integer(a.at("resolution"), 2, 256), a.at("fill"));
    if (id == "voxelier_animate")
        return clipFile(a.at("clip"), resolve(a.at("output"), ".vox"), false);
    if (id == "voxelier_sheet")
        return clipFile(a.at("clip"), leaf(root, a.at("output"), ".png"), true, a.at("view"),
                        integer(a.at("size"), 16, 512), integer(a.at("columns"), 1, 64));
    if (id == "voxelier_cutout" || id == "voxelier_project")
    {
        auto output = resolve(a.at("output"), ".png");
        std::string bytes;
        if (id == "voxelier_cutout")
            bytes = cutout(resolve(a.at("source"), "image"), integer(a.at("tolerance"), 0, 255));
        else
        {
            auto channel = a.at("channel").get<std::string>();
            require(channel == "color" || channel == "depth", "expected color or depth");
            bytes = projection(load(resolve(a.at("source"))).model, a.at("axis"), channel == "depth");
        }
        save(output, bytes);
        if (!local && bytes.size() <= 524288)
            image = base64(bytes);
        return {{"output", a.at("output")}, {"bytes", bytes.size()}};
    }
    if (id == "voxelier_reconstruct" || id == "voxelier_compare" || id == "voxelier_correct")
    {
        Model model;
        if (id != "voxelier_reconstruct")
            model = load(resolve(a.at("source"))).model;
        auto stats = multiView(root, a.at("plan"), model, id.substr(9));
        if (id != "voxelier_compare")
        {
            exportVox(model, resolve(a.at("output"), ".vox"));
            stats["output"] = a.at("output");
        }
        return stats;
    }
    if (id == "voxelier_reference")
    {
        auto m = reference(resolve(a.at("source"), "image"), integer(a.at("resolution"), 2, 256),
                           integer(a.at("depth"), 1, 256), a.at("mode"), integer(a.at("colors"), 1, 255));
        exportVox(m, resolve(a.at("output"), ".vox"));
        return {{"size", m.size}, {"voxels", m.cells.size()}, {"output", a.at("output")}};
    }
    if (id == "voxelier_graph")
    {
        auto bytes = sceneGraph(read(leaf(root, a.at("source"), ".json")));
        save(leaf(root, a.at("output"), ".vox"), bytes);
        std::istringstream stream(bytes);
        auto doc = read_document(stream);
        return Json{{"output", a.at("output")},
                    {"models", doc.models.size()},
                    {"metadataChunks", doc.metadata_chunks},
                    {"version", doc.version}};
    }
    auto path = resolve(a.at("source"));
    auto scene = load(path);
    if (id == "voxelier_score")
        return quality(scene);
    if (id == "voxelier_autorig")
    {
        auto rig = autoRig(scene.model);
        save(resolve(a.at("output"), ".json"), rig.dump(2));
        return {{"rig", rig}, {"output", a.at("output")}};
    }
    if (id == "voxelier_style")
    {
        std::string name = a.at("style");
        Model sample;
        bool file = name.find('.') != std::string::npos;
        if (file)
            sample = reference(resolve(name, "image"), 128, 1, "flat", 12);
        auto report = restyle(scene.model, name, file ? &sample : nullptr);
        exportVox(scene.model, resolve(a.at("output"), ".vox"));
        report["output"] = a.at("output");
        return report;
    }
#ifdef VOXELIER_SURFACE
    if (id == "voxelier_refine")
    {
        auto report = refine(scene.model, a.at("view"), integer(a.at("steps"), 1, 6));
        image = base64(preview(scene.model, a.at("view"), {}));
        exportVox(scene.model, resolve(a.at("output"), ".vox"));
        report["output"] = a.at("output");
        return report;
    }
#endif
    if (id == "voxelier_game")
    {
        Json report;
        auto bytes = gameAsset(scene.model, integer(a.at("lod"), 0, 4), a.at("rig"), report);
        save(leaf(root, a.at("output"), ".glb"), bytes);
        report["output"] = a.at("output");
        return report;
    }
    if (id == "voxelier_process")
    {
        process(scene.model, a.at("program"));
        exportVox(scene.model, resolve(a.at("output"), ".vox"));
        return {{"output", a.at("output")}, {"voxels", scene.model.cells.size()}};
    }
    if (id == "voxelier_inspect")
    {
        if (path.extension() == ".json")
            scene.info["scene"] = read(path);
        return scene.info;
    }
    if (id == "voxelier_analyze")
        return analyze(scene);
#ifdef VOXELIER_SURFACE
    if (id == "voxelier_render")
    {
        auto pathOut = leaf(root, a.at("output"), ".png");
        auto &light = a.at("light");
        require(light.is_object(), "expected light object");
        std::map<std::string, float> params = {
            {"fog", 0.f}, {"warmth", 0.f}, {"azimuth", 0.f}, {"sun", 1.35f}, {"sky", .56f}};
        for (auto &[k, v] : light.items())
        {
            require(params.contains(k) && v.is_number(), "invalid light " + k);
            auto value = v.get<float>();
            float maximum = k == "azimuth" ? 360 : k == "sun" || k == "sky" ? 16 : 1;
            require(value >= (k == "azimuth" ? -360 : 0) && value <= maximum, "invalid light range " + k);
            params[k] = value;
        }
        auto bytes = preview(scene.model, a.at("view"), params);
        save(pathOut, bytes);
        image = base64(bytes);
        return {{"output", a.at("output")}, {"size", 320}, {"light", params}};
    }
    if (id == "voxelier_preview")
    {
        image = base64(preview(scene.model, a.at("view"), {}));
        return {{"view", a.at("view")}, {"size", 320}};
    }
#endif
    auto out = resolve(a.at("output"), ".vox");
    auto report = id == "voxelier_repair" ? analyze(scene, integer(a.at("max_size"), 1, 1048576)) : scene.info;
    exportVox(scene.model, out);
    report["output"] = a.at("output");
    return report;
}
Json rpc(const fs::path &root, const std::string &line, bool &ready)
{
    Json response = {{"jsonrpc", "2.0"}, {"id", nullptr}};
    int code = -32700;
    try
    {
        auto r = parse(line);
        code = -32600;
        require(r.is_object() && r.value("jsonrpc", "") == "2.0" && r.contains("method") && r.at("method").is_string(),
                "invalid request");
        std::string method = r.at("method");
        if (!r.contains("id"))
            return nullptr;
        require(r.at("id").is_number_integer() || r.at("id").is_string(), "bad id");
        response["id"] = r.at("id");
        code = -32602;
        auto params = r.value("params", Json::object());
        if (method == "initialize")
        {
            std::string version = params.at("protocolVersion");
            static const std::set<std::string> versions = {"2024-11-05", "2025-03-26", "2025-06-18", "2025-11-25"};
            if (!versions.contains(version))
                version = "2025-11-25";
            response["result"] = {
                {"protocolVersion", version},
                {"capabilities",
                 {{"tools", Json::object()}, {"resources", Json::object()}, {"prompts", Json::object()}}},
                {"instructions", "Start with voxelier_doctor and voxelier_files. Use simple filenames and fresh "
                                 "outputs. For multi-model VOX call voxelier_models then voxelier_extract."},
                {"serverInfo", {{"name", "voxelier"}, {"version", VOXELIER_VERSION}}}};
            ready = true;
        }
        else if (method == "ping")
            response["result"] = Json::object();
        else if (!ready)
            throw std::runtime_error("initialize first");
        else if (method == "resources/list")
            response["result"] = {{"resources", Json::array({{{"uri", "voxelier://guide/catalog"},
                                                              {"name", "Generators, edits and example scene"},
                                                              {"mimeType", "application/json"}},
                                                             {{"uri", "voxelier://guide/workflows"},
                                                              {"name", "Available workflows and limits"},
                                                              {"mimeType", "application/json"}}})}};
        else if (method == "resources/templates/list")
            response["result"] = {{"resourceTemplates", Json::array()}};
        else if (method == "resources/read")
        {
            std::string uri = params.at("uri");
            if (uri != "voxelier://guide/catalog" && uri != "voxelier://guide/workflows")
            {
                code = -32002;
                throw std::runtime_error("Unknown resource; see resources/list");
            }
            std::string image;
            auto data =
                call(root, uri.ends_with("/catalog") ? "voxelier_catalog" : "voxelier_doctor", Json::object(), image);
            response["result"] = {
                {"contents", Json::array({{{"uri", uri}, {"mimeType", "application/json"}, {"text", data.dump()}}})}};
        }
        else if (method == "prompts/list")
            response["result"] = {
                {"prompts",
                 Json::array(
                     {{{"name", "review_voxel"},
                       {"description", "Inspect geometry, connectivity and export readiness without changing files."},
                       {"arguments", Json::array({{{"name", "source"},
                                                   {"description", "Workspace VOX or scene JSON filename"},
                                                   {"required", true}}})}}})}};
        else if (method == "prompts/get")
        {
            require(params.at("name") == "review_voxel", "Unknown prompt");
            std::string source = params.at("arguments").at("source");
            leaf(root, source);
            std::string text = "Review " + source +
                               " without writing files. Check voxelier_files. For VOX call voxelier_models first and "
                               "report multiple models separately. For a single local asset call voxelier_inspect, "
                               "voxelier_analyze and voxelier_score. ";
            if (tools.contains("voxelier_preview"))
                text += "Inspect voxelier_preview in front and three-quarter views. ";
            text += "Report concrete defects, uncertainties and recommended fixes before export.";
            response["result"] = {
                {"messages", Json::array({{{"role", "user"}, {"content", {{"type", "text"}, {"text", text}}}}})}};
        }
        else if (method == "tools/list")
            response["result"] = {{"tools", list()}};
        else if (method == "tools/call")
        {
            std::string id = params.at("name");
            require(tools.contains(id), "unknown tool");
            try
            {
                std::string image;
                auto data = call(root, id, params.value("arguments", Json::object()), image);
                Json content = Json::array({{{"type", "text"}, {"text", data.dump()}}});
                if (!image.empty())
                    content.push_back({{"type", "image"}, {"mimeType", "image/png"}, {"data", image}});
                response["result"] = {{"content", content}, {"structuredContent", data}, {"isError", false}};
            }
            catch (const std::exception &e)
            {
                std::string message = e.what();
                std::string hint = "Check tools/list for required arguments and ranges.";
                if (message.find("cannot create") != message.npos)
                    hint = "Choose an unused output name and check workspace permissions.";
                else if (message.find("cannot open") != message.npos)
                    hint = "Check voxelier_files and the source extension.";
                Json error = {{"tool", id}, {"error", message}, {"hint", hint}, {"required", tools.at(id).keys}};
                response["result"] = {{"isError", true},
                                      {"structuredContent", error},
                                      {"content", Json::array({{{"type", "text"}, {"text", error.dump()}}})}};
            }
        }
        else
        {
            code = -32601;
            throw std::runtime_error("unknown method");
        }
    }
    catch (const std::exception &e)
    {
        response["error"] = {{"code", code}, {"message", e.what()}};
    }
    return response;
}
} // namespace
int agent(int argc, char **argv)
{
    std::string cmd = argv[1];
    if (cmd == "doctor" && argc == 2)
    {
        std::string image;
        std::cout << call(".", "voxelier_doctor", Json::object(), image).dump() << "\n";
        return 0;
    }
    if (cmd == "tools" && (argc == 2 || argc == 3))
    {
        auto entries = list();
        if (argc == 2)
        {
            std::cout << entries.dump() << "\n";
            return 0;
        }
        std::string id = argv[2];
        if (!id.starts_with("voxelier_"))
            id = "voxelier_" + id;
        for (auto &entry : entries)
            if (entry["name"] == id)
            {
                std::cout << entry.dump(2) << "\n";
                return 0;
            }
        throw std::runtime_error("unknown tool; run voxelier tools");
    }
    if (cmd == "author" || cmd == "iterate" || cmd == "part")
    {
        require(argc == (cmd == "iterate" ? 7 : 6),
                "expected iterate sheet.png out.vox category edge steps, author sheet.png out.vox category edge or "
                "part source out.vox category label");
        Json a = {{"source", argv[2]}, {"output", argv[3]}, {"category", argv[4]}};
        if (cmd == "iterate")
            a["steps"] = parse(argv[6]);
        if (cmd == "author" || cmd == "iterate")
            a["edge"] = parse(argv[5]);
        else
            a["label"] = argv[5];
        std::string image;
        std::cout << call(".", "voxelier_" + cmd, a, image, true).dump() << "\n";
        return 0;
    }
    if (cmd == "cutout" || cmd == "project" || cmd == "compare" || cmd == "reconstruct" || cmd == "correct")
    {
        int expected = cmd == "project" ? 6 : (cmd == "cutout" || cmd == "correct" ? 5 : 4);
        require(argc == expected,
                "expected project source out.png view color|depth, cutout image out.png tolerance, compare source "
                "plan.json, reconstruct plan.json out.vox or correct source plan.json out.vox");
        Json args = Json::object();
        fs::path root = ".";
        if (cmd != "reconstruct")
            args["source"] = argv[2];
        if (cmd != "compare")
            args["output"] = argv[cmd == "correct" ? 4 : 3];
        if (cmd == "cutout")
            args["tolerance"] = parse(argv[4]);
        else if (cmd == "project")
        {
            args["axis"] = argv[4];
            args["channel"] = argv[5];
        }
        else
        {
            auto plan = fs::absolute(argv[cmd == "reconstruct" ? 2 : 3]);
            args["plan"] = read(plan);
            root = plan.parent_path();
        }
        std::string image;
        std::cout << call(root, "voxelier_" + cmd, args, image, true).dump() << "\n";
        return 0;
    }
#ifdef VOXELIER_SURFACE
    if (cmd == "sprite" && argc == 6)
    {
        auto m = load(argv[2]);
        int size = integer(parse(argv[5]), 16, 512);
        save(argv[3], sprites({m.model}, argv[4], size, 1));
        std::cout << Json({{"size", size}, {"view", argv[4]}}).dump() << "\n";
        return 0;
    }
#endif
    if (cmd == "reference" || cmd == "style" || cmd == "score" || cmd == "autorig" || cmd == "refine")
    {
        int n = cmd == "reference" ? 8 : cmd == "refine" ? 6 : cmd == "style" ? 5 : cmd == "score" ? 3 : 4;
        require(argc == n, "expected reference image out.vox size depth mode colors | style source out.vox preset | "
                           "score source | autorig source rig.json | refine source out.vox view steps");
        auto path = fs::absolute(argv[2]);
        Json a = {{"source", path.string()}};
        if (cmd != "score")
        {
            auto dest = fs::absolute(argv[3]);

            a["output"] = dest.string();
        }
        if (cmd == "reference")
        {
            a["resolution"] = parse(argv[4]);
            a["depth"] = parse(argv[5]);
            a["mode"] = argv[6];
            a["colors"] = parse(argv[7]);
        }
        if (cmd == "style")
            a["style"] = argv[4];
        if (cmd == "refine")
        {
            a["view"] = argv[4];
            a["steps"] = parse(argv[5]);
        }
        std::string image;
        std::cout << call(path.parent_path(), "voxelier_" + cmd, a, image, true).dump() << "\n";
        return 0;
    }
    if (cmd == "game" && argc >= 4 && argc <= 6)
    {
        Json report;
        auto scene = load(argv[2]);
        auto bytes = gameAsset(scene.model, argc >= 5 ? integer(parse(argv[4]), 0, 4) : 0,
                               argc == 6 ? read(argv[5]) : Json::array(), report);
        save(argv[3], bytes);
        std::cout << report.dump() << "\n";
        return 0;
    }
    if (cmd == "voxelize" && argc == 6)
    {
        std::cout << meshFile(argv[2], argv[3], integer(parse(argv[4]), 2, 256), argv[5]).dump() << "\n";
        return 0;
    }
    if (cmd == "animate" && argc == 4)
    {
        std::cout << clipFile(read(argv[2]), argv[3], false).dump() << "\n";
        return 0;
    }
    if (cmd == "sheet" && argc == 7)
    {
        std::cout << clipFile(read(argv[2]), argv[3], true, argv[4], integer(parse(argv[5]), 16, 512),
                              integer(parse(argv[6]), 1, 64))
                         .dump()
                  << "\n";
        return 0;
    }
    if (cmd == "scene" && argc == 4)
    {
        auto scene = assemble(read(argv[2]));
        exportVox(scene.model, argv[3]);
        std::cout << scene.info.dump() << "\n";
        return 0;
    }
    if (cmd == "graph" && argc == 4)
    {
        auto bytes = sceneGraph(read(argv[2]));
        exportVoxBytes(argv[3], bytes);
        std::istringstream stream(bytes);
        auto doc = read_document(stream);
        std::cout << Json{{"models", doc.models.size()},
                          {"metadataChunks", doc.metadata_chunks},
                          {"version", doc.version}}
                         .dump()
                  << "\n";
        return 0;
    }
    if (cmd == "analyze" && argc == 3)
    {
        auto scene = load(argv[2]);
        std::cout << analyze(scene).dump() << "\n";
        return 0;
    }
    if (cmd == "call" && (argc == 4 || (argc == 6 && std::string(argv[4]) == "--root")))
    {
        std::string image;
        auto data = call(argc == 6 ? argv[5] : ".", argv[2], read(argv[3]), image);
        if (!image.empty())
            data["pngBase64"] = image;
        std::cout << data.dump() << "\n";
        return 0;
    }
    require(cmd == "mcp" && argc == 4 && std::string(argv[2]) == "--root" && fs::is_directory(argv[3]),
            "expected mcp --root DIR, call TOOL args.json [--root DIR], scene file.json out.vox or analyze file");
    std::cin.tie(nullptr);
    auto root = fs::canonical(argv[3]);
    bool ready = false;
    std::string line;
    char ch;
    while (std::cin.get(ch))
    {
        if (ch != '\n')
        {
            if (line.size() <= maxJson)
                line += ch;
            continue;
        }
        auto response = rpc(root, line, ready);
        line.clear();
        if (!response.is_null())
            std::cout << response.dump(-1, ' ', false, Json::error_handler_t::replace) << std::endl;
    }
    return 0;
}
