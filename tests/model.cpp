#include "voxelier/model.hpp"
#include <sstream>
#include <stdexcept>
#include <string>
using namespace voxelier;
void check(bool ok)
{
    if (!ok)
        throw std::runtime_error("unexpected result");
}
template <class F> void rejects(F fn)
{
    try
    {
        fn();
    }
    catch (const std::runtime_error &)
    {
        return;
    }
    throw std::runtime_error("invalid input accepted");
}
int main()
{
    std::istringstream recipe(
        "size 256 1 1\ncolor 255 123456\ncolor 1 ff0000\nbox 254 0 0 255 0 0 1\nbox 255 0 0 255 0 0 255\n");
    auto m = compile(recipe);
    check(m.cells.size() == 2 && m.rgba[254] == 0xff563412u);
    std::ostringstream out;
    write_vox(m, out);
    auto data = out.str();
    check(data.size() == 1104 && data.substr(0, 4) == "VOX " && data.substr(44, 4) == "XYZI" &&
          data.substr(68, 4) == "RGBA");
    std::istringstream in(data);
    check(read_vox(in) == m);
    for (auto pos : {0, 4, 16, 24, 48, 56, 61, 63, 68})
    {
        auto bad = data;
        bad[pos] ^= 1;
        rejects([&] {
            std::istringstream s(bad);
            read_vox(s);
        });
    }
    rejects([&] {
        std::istringstream s(data.substr(0, data.size() - 1));
        read_vox(s);
    });
    for (auto bad : {"size 257 1 1", "size 1 1 1\nbox 0 0 0 0 0 0 1", "size 1 1 1\ncolor 1 ffffff\nbox 0 0 0 1 0 0 1"})
    {
        rejects([&] {
            std::istringstream s(bad);
            compile(s);
        });
    }
}
