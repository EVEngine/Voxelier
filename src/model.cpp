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
} // namespace voxelier
