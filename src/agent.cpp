#include "scene.hpp"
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
    require((suffix == ".vox" || suffix == ".json") && (ext.empty() || ext == suffix),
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
#ifdef VOXELIER_SURFACE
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
#endif
struct Tool
{
    std::string description;
    std::vector<std::string> keys;
};
const std::map<std::string, Tool> tools = {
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
    {"voxelier_analyze",
     {"Find face-connected islands and singletons. Floating means disconnected from Z=0. Returns up to 128 bounds and "
      "owners.",
      {"source"}}},
    {"voxelier_repair",
     {"Remove floating components of at most max_size voxels. Saves a new flattened .vox. Review intentional suspended "
      "details first.",
      {"source", "max_size", "output"}}},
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
Json call(const fs::path &root, const std::string &id, const Json &a, std::string &image)
{
    require(tools.contains(id), "unknown tool");
    auto &keys = tools.at(id).keys;
    require(a.is_object() && a.size() == keys.size(), "wrong arguments, see tools/list");
    for (auto &k : keys)
        require(a.contains(k), "missing " + k);
    if (id == "voxelier_catalog")
        return catalog();
    if (id == "voxelier_create" || id == "voxelier_patch")
    {
        auto out = leaf(root, a.at("output"), ".json");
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
    auto path = leaf(root, a.at("source"));
    auto scene = load(path);
    if (id == "voxelier_inspect")
    {
        if (path.extension() == ".json")
            scene.info["scene"] = read(path);
        return scene.info;
    }
    if (id == "voxelier_analyze")
        return analyze(scene);
#ifdef VOXELIER_SURFACE
    if (id == "voxelier_preview")
    {
        image = base64(preview(scene.model, a.at("view")));
        return {{"view", a.at("view")}, {"size", 320}};
    }
#endif
    auto out = leaf(root, a.at("output"), ".vox");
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
            response["result"] = {{"protocolVersion", version},
                                  {"capabilities", {{"tools", Json::object()}}},
                                  {"serverInfo", {{"name", "voxelier"}, {"version", "1.0.0"}}}};
            ready = true;
        }
        else if (method == "ping")
            response["result"] = Json::object();
        else if (!ready)
            throw std::runtime_error("initialize first");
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
                response["result"] = {{"isError", true},
                                      {"content", Json::array({{{"type", "text"}, {"text", e.what()}}})}};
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
    if (cmd == "scene" && argc == 4)
    {
        auto scene = assemble(read(argv[2]));
        exportVox(scene.model, argv[3]);
        std::cout << scene.info.dump() << "\n";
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
