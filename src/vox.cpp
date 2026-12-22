#include "voxelier/model.hpp"
#include <algorithm>
#include <sstream>
#include <stdexcept>
#include <string_view>
namespace voxelier
{
namespace
{
void require(bool ok, const char *reason)
{
    if (!ok)
        throw std::runtime_error(reason);
}
constexpr unsigned limit = 1048576;
constexpr unsigned documentLimit = 4 * limit;
void dimensions(Point size)
{
    for (auto x : size)
        require(x >= 1 && x <= 256, "invalid VOX dimensions");
}
void cell(Point p, Point size, int c)
{
    for (int i = 0; i < 3; i++)
        require(p[i] >= 0 && p[i] < size[i], "invalid VOX coordinate");
    require(c >= 1 && c <= 255, "invalid VOX colour");
}
void put(std::ostream &out, std::uint32_t v)
{
    for (int i = 0; i < 4; i++)
        out.put(char((v >> (8 * i)) & 255));
}
unsigned get(std::istream &in)
{
    unsigned v = 0;
    for (int i = 0; i < 4; i++)
    {
        int b = in.get();
        require(b >= 0, "truncated VOX");
        v |= unsigned(b) << (8 * i);
    }
    return v;
}
std::string tag(std::istream &in)
{
    std::string s(4, ' ');
    require(bool(in.read(s.data(), 4)), "missing VOX tag");
    return s;
}
auto defaults()
{
    std::array<std::uint32_t, 256> palette{};
    int i = 0;
    for (int r = 255; r >= 0; r -= 51)
        for (int g = 255; g >= 0; g -= 51)
            for (int b = 255; b >= 0; b -= 51)
                if (r + g + b)
                    palette[i++] = 0xff000000u | (b << 16) | (g << 8) | r;
    for (unsigned step : {1u, 256u, 65536u, 65793u})
        for (unsigned v : {238, 221, 187, 170, 136, 119, 85, 68, 34, 17})
            palette[i++] = 0xff000000u | v * step;
    return palette;
}
} // namespace
void write_pack(std::span<const Model> models, std::ostream &out)
{
    require(!models.empty() && models.size() <= 256, "expected 1..256 models");
    auto &colors = models.front().rgba;
    std::ostringstream records;
    auto &materials = models.front().materials;
    for (auto &[id, dict] : materials)
    {
        require(id >= 1 && id <= 256 && dict.size() <= 64, "invalid MATL");
        std::ostringstream data;
        put(data, id);
        put(data, unsigned(dict.size()));
        for (auto &[key, value] : dict)
            for (auto str : {&key, &value})
            {
                require(str->size() <= 4096, "oversized MATL property");
                put(data, unsigned(str->size()));
                data << *str;
            }
        auto payload = data.str();
        require(payload.size() <= 16384, "oversized MATL");
        records << "MATL";
        put(records, unsigned(payload.size()));
        put(records, 0);
        records << payload;
    }
    auto extra = records.str();
    unsigned total = 0;
    for (auto &m : models)
    {
        dimensions(m.size);
        require(!m.cells.empty() && m.cells.size() <= limit && m.cells.size() <= documentLimit - total,
                "invalid voxel count");
        total += unsigned(m.cells.size());
        require(colors == m.rgba && materials == m.materials, "PACK requires identical palettes");
        for (auto &[p, c] : m.cells)
            cell(p, m.size, c);
    }
    unsigned count = unsigned(models.size());
    out << "VOX ";
    put(out, 150);
    out << "MAIN";
    put(out, 0);
    put(out, unsigned(extra.size()) + 40 * count + 4 * total + 1036 + (count > 1 ? 16 : 0));
    if (count > 1)
    {
        out << "PACK";
        put(out, 4);
        put(out, 0);
        put(out, count);
    }
    for (auto &m : models)
    {
        out << "SIZE";
        put(out, 12);
        put(out, 0);
        for (int x : m.size)
            put(out, x);
        auto n = unsigned(m.cells.size());
        out << "XYZI";
        put(out, 4 + 4 * n);
        put(out, 0);
        put(out, n);
        for (auto &[p, c] : m.cells)
        {
            for (int x : p)
                out.put(char(x));
            out.put(char(c));
        }
    }
    out << "RGBA";
    put(out, 1024);
    put(out, 0);
    for (auto c : colors)
        put(out, c);
    out << extra;
    require(bool(out), "VOX write failed");
}
void write_vox(const Model &m, std::ostream &out)
{
    write_pack({&m, 1}, out);
}
void write_scene(std::span<const Model> models, std::span<const SceneLayer> layers, std::span<const SceneNode> nodes,
                 std::ostream &out)
{
    require(!models.empty() && models.size() <= 256, "expected 1..256 models");
    require(!nodes.empty() && nodes.size() <= 256 && !layers.empty() && layers.size() <= 64, "invalid scene graph");
    auto &colors = models.front().rgba;
    auto &materials = models.front().materials;
    auto dict = [&](std::ostream &bytes, std::initializer_list<std::pair<std::string, std::string>> items) {
        put(bytes, unsigned(items.size()));
        for (auto &[key, value] : items)
            for (auto str : {&key, &value})
            {
                put(bytes, unsigned(str->size()));
                bytes << *str;
            }
    };
    auto chunk = [&](std::ostream &bytes, std::string_view id, const std::string &payload) {
        bytes << id;
        put(bytes, unsigned(payload.size()));
        put(bytes, 0);
        bytes << payload;
    };
    std::ostringstream records;
    unsigned total = 0;
    for (auto &m : models)
    {
        dimensions(m.size);
        require(!m.cells.empty() && m.cells.size() <= limit && m.cells.size() <= documentLimit - total,
                "invalid voxel count");
        total += unsigned(m.cells.size());
        require(colors == m.rgba && materials == m.materials, "scene requires identical palettes");
        for (auto &[p, c] : m.cells)
            cell(p, m.size, c);
        std::ostringstream size, xyzi;
        for (int x : m.size)
            put(size, unsigned(x));
        put(xyzi, unsigned(m.cells.size()));
        for (auto &[p, c] : m.cells)
        {
            for (int x : p)
                xyzi.put(char(x));
            xyzi.put(char(c));
        }
        chunk(records, "SIZE", size.str());
        chunk(records, "XYZI", xyzi.str());
    }
    std::ostringstream body;
    if (models.size() > 1)
    {
        std::ostringstream pack;
        put(pack, unsigned(models.size()));
        chunk(body, "PACK", pack.str());
    }
    body << records.str();
    records.str({});
    records << body.str();
    std::ostringstream root, group;
    put(root, 0);
    dict(root, {});
    put(root, 1);
    put(root, unsigned(-1));
    put(root, unsigned(-1));
    put(root, 1);
    dict(root, {});
    chunk(records, "nTRN", root.str());
    put(group, 1);
    dict(group, {});
    put(group, unsigned(nodes.size()));
    for (size_t i = 0; i < nodes.size(); ++i)
        put(group, unsigned(2 + 2 * i));
    chunk(records, "nGRP", group.str());
    for (size_t i = 0; i < layers.size(); ++i)
    {
        require(!layers[i].name.empty() && layers[i].name.size() <= 64, "invalid layer name");
        std::ostringstream layer;
        put(layer, unsigned(i));
        if (layers[i].hidden)
            dict(layer, {{"_name", layers[i].name}, {"_hidden", "1"}});
        else
            dict(layer, {{"_name", layers[i].name}});
        put(layer, unsigned(-1));
        chunk(records, "LAYR", layer.str());
    }
    for (size_t i = 0; i < nodes.size(); ++i)
    {
        auto &node = nodes[i];
        require(!node.name.empty() && node.name.size() <= 64, "invalid node name");
        require(node.model >= 0 && size_t(node.model) < models.size(), "invalid node model");
        require(node.layer >= 0 && size_t(node.layer) < layers.size(), "invalid node layer");
        std::ostringstream trn, shp;
        auto id = unsigned(2 + 2 * i);
        put(trn, id);
        dict(trn, {{"_name", node.name}});
        put(trn, id + 1);
        put(trn, unsigned(-1));
        put(trn, unsigned(node.layer));
        put(trn, 1);
        auto translation = std::to_string(node.translation[0]) + " " + std::to_string(node.translation[1]) + " " +
                           std::to_string(node.translation[2]);
        dict(trn, {{"_t", translation}, {"_r", "4"}});
        chunk(records, "nTRN", trn.str());
        put(shp, id + 1);
        dict(shp, {});
        put(shp, 1);
        put(shp, unsigned(node.model));
        dict(shp, {});
        chunk(records, "nSHP", shp.str());
    }
    std::ostringstream rgba;
    for (auto c : colors)
        put(rgba, c);
    chunk(records, "RGBA", rgba.str());
    for (auto &[id, fields] : materials)
    {
        require(id >= 1 && id <= 256 && fields.size() <= 64, "invalid MATL");
        std::ostringstream data;
        put(data, unsigned(id));
        put(data, unsigned(fields.size()));
        for (auto &[key, value] : fields)
            for (auto str : {&key, &value})
            {
                require(str->size() <= 4096, "oversized MATL property");
                put(data, unsigned(str->size()));
                data << *str;
            }
        auto payload = data.str();
        require(payload.size() <= 16384, "oversized MATL");
        chunk(records, "MATL", payload);
    }
    auto payload = records.str();
    out << "VOX ";
    put(out, 200);
    out << "MAIN";
    put(out, 0);
    put(out, unsigned(payload.size()));
    out << payload;
    require(bool(out), "VOX write failed");
}
Document read_document(std::istream &in)
{
    Document doc;
    require(tag(in) == "VOX ", "invalid VOX magic");
    doc.version = get(in);
    require(doc.version == 150 || doc.version == 200, "expected VOX 150 or 200");
    require(tag(in) == "MAIN" && get(in) == 0, "invalid MAIN");
    unsigned remaining = get(in);
    require(remaining <= 64 * 1024 * 1024, "VOX exceeds 64 MiB");
    unsigned count = 0, total = 0;
    bool pending = false, rgba = false;
    decltype(Model::materials) materials;
    auto palette = defaults();
    while (remaining)
    {
        require(remaining >= 12, "truncated chunk header");
        auto id = tag(in);
        auto length = get(in);
        auto children = get(in);
        require(children == 0 && length <= remaining - 12, "invalid chunk extent");
        remaining -= 12 + length;
        if (id == "PACK")
        {
            require(length == 4 && !count && doc.models.empty(), "invalid PACK");
            count = get(in);
            require(count >= 1 && count <= 256, "invalid PACK count");
        }
        else if (id == "SIZE")
        {
            require(length == 12 && !pending && doc.models.size() < 256, "unexpected SIZE");
            auto &m = doc.models.emplace_back();
            for (auto &x : m.size)
            {
                auto n = get(in);
                require(n >= 1 && n <= 256, "invalid SIZE");
                x = int(n);
            }
            pending = true;
        }
        else if (id == "XYZI")
        {
            require(pending && length >= 4, "missing SIZE");
            auto n = get(in);
            require(n && n <= limit && n <= documentLimit - total && length == 4 + 4 * n, "invalid XYZI");
            auto &m = doc.models.back();
            for (unsigned i = 0; i < n; i++)
            {
                Point p{in.get(), in.get(), in.get()};
                int c = in.get();
                cell(p, m.size, c);
                require(m.cells.emplace(p, c).second, "duplicate voxel");
            }
            pending = false;
            total += n;
        }
        else if (id == "MATL")
        {
            require(length >= 8 && length <= 16384, "invalid MATL size");
            auto index = get(in), fields = get(in);
            require(index >= 1 && index <= 256 && !materials.contains(index) && fields <= 64,
                    "invalid material ID or count");
            unsigned left = length - 8;
            auto str = [&]() {
                require(left >= 4, "missing MATL property");
                auto n = get(in);
                left -= 4;
                require(n <= 4096 && n <= left, "invalid MATL string");
                left -= n;
                std::string text(n, ' ');
                require(bool(in.read(text.data(), n)), "truncated MATL");
                return text;
            };
            auto &dict = materials[int(index)];
            for (unsigned i = 0; i < fields; i++)
            {
                auto key = str();
                require(dict.emplace(key, str()).second, "duplicate MATL key");
            }
            require(left == 0, "trailing MATL data");
        }
        else if (id == "RGBA")
        {
            // Some writers omit the unused 256th entry (e.g. py-vox-io 0.1).
            require((length == 1024 || length == 1020) && !rgba, "invalid RGBA");
            for (unsigned i = 0; i < length / 4; i++)
                palette[i] = get(in);
            rgba = true;
        }
        else
        {
            constexpr std::string_view known[] = {"nTRN", "nGRP", "nSHP", "LAYR", "IMAP",
                                                  "MATT", "rOBJ", "rCAM", "NOTE", "META"};
            require(std::find(std::begin(known), std::end(known), id) != std::end(known), "unsupported VOX chunk");
            in.ignore(length);
            require(in.gcount() == length, "truncated metadata");
            ++doc.metadata_chunks;
        }
    }
    require(!pending && !doc.models.empty() && (!count || count == doc.models.size()), "incomplete VOX document");
    require(in.peek() == std::char_traits<char>::eof(), "trailing VOX data");
    for (auto &m : doc.models)
    {
        m.rgba = palette;
        m.materials = materials;
    }
    return doc;
}
Model read_vox(std::istream &in)
{
    auto doc = read_document(in);
    require(doc.models.size() == 1 && !doc.metadata_chunks, "use extract for scenes or metadata");
    return std::move(doc.models.front());
}
} // namespace voxelier
