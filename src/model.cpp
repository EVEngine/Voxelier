#include "voxelier/model.hpp"
#include <charconv>
#include <istream>
#include <ostream>
#include <sstream>
#include <stdexcept>
#include <string>
namespace voxelier
{
namespace
{
void require(bool ok, const char *reason)
{
    if (!ok)
        throw std::runtime_error(reason);
}
void dimensions(Point size)
{
    for (int n : size)
        require(n > 0 && n <= 256, "size must be 1..256");
}
void cell(Point p, Point size, int c)
{
    for (int i = 0; i < 3; ++i)
        require(p[i] >= 0 && p[i] < size[i], "coordinate out of bounds");
    require(c >= 1 && c <= 255, "palette index must be 1..255");
}
constexpr unsigned limit = 1048576;
void put(std::ostream &out, std::uint32_t x)
{
    for (int i = 0; i < 4; ++i)
        out.put(static_cast<char>((x >> (8 * i)) & 255));
}
std::uint32_t get(std::istream &in)
{
    std::uint32_t v = 0;
    for (int i = 0; i < 4; ++i)
    {
        int b = in.get();
        require(b >= 0, "truncated VOX");
        v |= std::uint32_t(b) << (8 * i);
    }
    return v;
}
void tag(std::istream &in, const char *name)
{
    for (int i = 0; i < 4; ++i)
        require(in.get() == name[i], "unsupported or missing VOX chunk");
}
} // namespace
Model compile(std::istream &input)
{
    Model m;
    std::string line;
    unsigned budget = 4 * limit;
    while (std::getline(input, line))
    {
        std::istringstream row(line);
        std::string op, extra;
        if (!(row >> op) || op.starts_with('#'))
            continue;
        if (op == "size")
        {
            require(!m.size[0] && bool(row >> m.size[0] >> m.size[1] >> m.size[2]), "expected one size X Y Z");
            dimensions(m.size);
        }
        else if (op == "color")
        {
            int id;
            std::string hex;
            require(bool(row >> id >> hex) && id > 0 && id < 256 && hex.size() == 6, "expected color INDEX RRGGBB");
            unsigned rgb = 0;
            auto result = std::from_chars(hex.data(), hex.data() + 6, rgb, 16);
            require(result.ec == std::errc{} && result.ptr == hex.data() + 6, "invalid RGB");
            m.rgba[id - 1] = 0xff000000u | ((rgb & 255) << 16) | (rgb & 0xff00) | (rgb >> 16);
        }
        else if (op == "box")
        {
            Point a, b;
            int c;
            require(bool(row >> a[0] >> a[1] >> a[2] >> b[0] >> b[1] >> b[2] >> c),
                    "expected box X Y Z X2 Y2 Z2 INDEX");
            cell(a, m.size, c);
            cell(b, m.size, c);
            require(m.rgba[c - 1] != 0, "undefined color");
            for (int i = 0; i < 3; i++)
                require(a[i] <= b[i], "reversed box");
            for (int z = a[2]; z <= b[2]; z++)
                for (int y = a[1]; y <= b[1]; y++)
                    for (int x = a[0]; x <= b[0]; x++)
                    {
                        require(budget > 0, "recipe work limit exceeded");
                        --budget;
                        m.cells[{x, y, z}] = c;
                        require(m.cells.size() <= limit, "voxel limit exceeded");
                    }
        }
        else
            throw std::runtime_error("unknown command");
        require(!(row >> extra), "unexpected argument");
    }
    require(input.eof() && !m.cells.empty(), "empty or unreadable recipe");
    return m;
}
void write_vox(const Model &m, std::ostream &out)
{
    dimensions(m.size);
    require(!m.cells.empty() && m.cells.size() <= limit, "invalid voxel count");
    for (auto [p, c] : m.cells)
        cell(p, m.size, c);
    auto n = static_cast<unsigned>(m.cells.size());
    out << "VOX ";
    put(out, 150);
    out << "MAIN";
    put(out, 0);
    put(out, 24 + 16 + 4 * n + 1036);
    out << "SIZE";
    put(out, 12);
    put(out, 0);
    for (int x : m.size)
        put(out, x);
    out << "XYZI";
    put(out, 4 + 4 * n);
    put(out, 0);
    put(out, n);
    for (auto [p, c] : m.cells)
    {
        for (int x : p)
            out.put(static_cast<char>(x));
        out.put(static_cast<char>(c));
    }
    out << "RGBA";
    put(out, 1024);
    put(out, 0);
    for (auto color : m.rgba)
        put(out, color);
    require(bool(out), "VOX write failed");
}
Model read_vox(std::istream &in)
{
    Model m;
    tag(in, "VOX ");
    require(get(in) == 150, "expected VOX version 150");
    tag(in, "MAIN");
    require(get(in) == 0, "unexpected MAIN content");
    auto bytes = get(in);
    tag(in, "SIZE");
    require(get(in) == 12 && get(in) == 0, "invalid SIZE");
    for (auto &x : m.size)
    {
        auto n = get(in);
        require(n <= 256, "oversized model");
        x = int(n);
    }
    dimensions(m.size);
    tag(in, "XYZI");
    auto len = get(in);
    require(get(in) == 0, "nested XYZI");
    auto n = get(in);
    require(n > 0 && n <= limit && len == 4 + 4 * n && bytes == 1076 + 4 * n, "invalid VOX length");
    for (unsigned i = 0; i < n; i++)
    {
        Point p{in.get(), in.get(), in.get()};
        int c = in.get();
        cell(p, m.size, c);
        require(m.cells.emplace(p, c).second, "duplicate voxel");
    }
    tag(in, "RGBA");
    require(get(in) == 1024 && get(in) == 0, "invalid RGBA");
    for (auto &color : m.rgba)
        color = get(in);
    require(in.peek() == std::char_traits<char>::eof(), "unexpected trailing bytes");
    return m;
}
} // namespace voxelier
