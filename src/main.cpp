#include "voxelier/model.hpp"
#include "voxelier/surface.hpp"
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string_view>
int main(int argc, char **argv)
{
    using namespace voxelier;
    bool build = argc == 4 && std::string_view(argv[1]) == "build";
#ifdef VOXELIER_SURFACE
    bool surface = argc == 4 && std::string_view(argv[1]) == "surface";
#else
    bool surface = false;
#endif
    if (!build && !surface && !(argc == 3 && std::string_view(argv[1]) == "inspect"))
    {
        std::cerr << "usage: voxelier build recipe.txt output.vox | voxelier inspect input.vox\n";
#ifdef VOXELIER_SURFACE
        std::cerr << "       voxelier surface input.vox output.obj\n";
#endif
        return 2;
    }
    try
    {
        std::ifstream in(argv[2], std::ios::binary);
        if (!in)
            throw std::runtime_error("cannot open input");
        auto model = build ? compile(in) : read_vox(in);
        if (build || surface)
        {
            if (std::filesystem::exists(argv[3]))
                throw std::runtime_error("output already exists");
            std::ofstream out(argv[3], std::ios::binary);
#ifdef VOXELIER_SURFACE
            if (surface)
                write_surface(model, out);
            else
#endif
                write_vox(model, out);
            out.close();
            if (!out)
                throw std::runtime_error("output close failed");
        }
        std::set<int> colors;
        for (auto &entry : model.cells)
            colors.insert(entry.second);
        auto [x, y, z] = model.size;
        std::cout << "{\"size\":[" << x << "," << y << "," << z << "],\"voxels\":" << model.cells.size()
                  << ",\"colors\":" << colors.size() << "}\n";
        return 0;
    }
    catch (const std::exception &e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
