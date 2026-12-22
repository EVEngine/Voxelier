#include "voxelier/studio.hpp"
#include "voxelier/surface.hpp"
#ifdef VOXELIER_SURFACE
#include "render.hpp"
#endif
#include <charconv>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <set>
#include <stdexcept>
#include <string_view>
namespace
{
using namespace voxelier;
std::ifstream input(const char *name)
{
    std::ifstream file(name, std::ios::binary);
    if (!file)
        throw std::runtime_error("cannot open input");
    return file;
}
template <class F> void output(const char *name, F fn)
{
    if (std::filesystem::exists(std::filesystem::symlink_status(name)))
        throw std::runtime_error("output already exists");
    std::ofstream out(name, std::ios::binary);
    if (!out)
        throw std::runtime_error("cannot open output");
    fn(out);
    out.close();
    if (!out)
        throw std::runtime_error("output write failed");
}
void report(const Model &model)
{
    std::set<int> colors;
    for (auto &entry : model.cells)
        colors.insert(entry.second);
    auto [x, y, z] = model.size;
    std::cout << "{\"size\":[" << x << "," << y << "," << z << "],\"voxels\":" << model.cells.size()
              << ",\"colors\":" << colors.size();
    std::size_t luminous = 0;
    for (auto &[p, id] : model.cells)
    {
        auto it = model.materials.find(id);
        if (it != model.materials.end() && it->second.contains("_type") && it->second.at("_type") == "_emit")
            ++luminous;
    }
    if (!model.materials.empty())
        std::cout << ",\"emissive_voxels\":" << luminous;
    std::cout << "}";
}
void usage()
{
    std::cerr
        << "voxelier doctor | tools [name] | --version | --help\n"
        << "voxelier iterate sheet.png out.vox category edge steps\n"
        << "voxelier author sheet.png out.vox category edge | part source out.vox category label\n"
           "         project source out.png view color|depth | cutout image out.png tolerance\n"
           "         reconstruct plan.json out.vox | compare source plan.json | correct source plan.json out.vox\n"
           "         reference image out.vox size depth mode colors | style source out.vox preset | score source\n"
           "         autorig source rig.json | refine source out.vox view steps\n"
           "         game source output.glb [lod [rig.json]]\n"
           "         voxelize mesh out.vox resolution solid|surface | animate clip.json frames.vox | sheet "
           "clip.json out.png view size columns\n"
           "         mcp --root DIR | call TOOL args.json [--root DIR] | scene project.json output.vox | graph "
           "project.json output.vox | analyze input.vox\n"
           "         build recipe.nut output.vox | edit input.vox edit.nut output.vox\n"
           "         inspect input.vox | extract scene.vox index output.vox | pack output.vox a.vox b.vox ...\n";
#ifdef VOXELIER_SURFACE
    std::cerr << "         sprite source output.png view size\n"
                 "         render input.vox --output view.png [--renderer preview|pathtrace] [--device auto|cpu|gpu]\n"
                 "             [--views iso,front,top] [--size 512] [--samples 64] [--sun 1.35] [--sky 0.56] [--fog 0] "
                 "[--warmth 0] [--azimuth 0] "
                 "[--exposure 1] [--denoise on|off] [--bloom 0.085]\n";
    std::cerr << "         surface input.vox output.obj\n";
#endif
}
} // namespace
int agent(int argc, char **argv);
int main(int argc, char **argv)
{
    try
    {
        std::string_view cmd = argc > 1 ? argv[1] : "";
        if (cmd == "--version")
        {
            std::cout << "Voxelier " << VOXELIER_VERSION << "\n";
            return 0;
        }
#ifdef VOXELIER_SURFACE
        if (cmd == "render")
            return render(argc, argv);
#endif
        if (cmd == "doctor" || cmd == "tools" || cmd == "project" || cmd == "cutout" || cmd == "reconstruct" ||
            cmd == "compare" || cmd == "correct" || cmd == "iterate" || cmd == "author" || cmd == "part" ||
            cmd == "call" || cmd == "mcp" || cmd == "scene" || cmd == "graph" || cmd == "analyze" || cmd == "reference" ||
            cmd == "score" || cmd == "style" || cmd == "autorig" || cmd == "refine" || cmd == "game" ||
            cmd == "voxelize" || cmd == "animate" || cmd == "sheet" || cmd == "sprite")
            return agent(argc, argv);
        Model m;
        if (cmd == "build" && argc == 4)
        {
            auto file = input(argv[2]);
            m = std::filesystem::path(argv[2]).extension() == ".nut" ? script(file) : compile(file);
        }
        else if (cmd == "edit" && argc == 5)
        {
            auto source = input(argv[2]), code = input(argv[3]);
            m = script(code, read_vox(source));
        }
        else if (cmd == "inspect" && argc == 3)
        {
            auto file = input(argv[2]);
            auto doc = read_document(file);
            if (doc.models.size() == 1 && !doc.metadata_chunks)
                report(doc.models[0]);
            else
            {
                std::cout << "{\"version\":" << doc.version << ",\"metadata_chunks\":" << doc.metadata_chunks
                          << ",\"models\":[";
                for (size_t i = 0; i < doc.models.size(); i++)
                {
                    if (i)
                        std::cout << ',';
                    report(doc.models[i]);
                }
                std::cout << "]}";
            }
            std::cout << '\n';
            return 0;
        }
        else if (cmd == "extract" && argc == 5)
        {
            auto file = input(argv[2]);
            auto doc = read_document(file);
            std::string_view text = argv[3];
            unsigned index{};
            auto res = std::from_chars(text.data(), text.data() + text.size(), index);
            if (res.ec != std::errc{} || res.ptr != text.data() + text.size() || index >= doc.models.size())
                throw std::runtime_error("invalid model index");
            m = std::move(doc.models[index]);
        }
        else if (cmd == "pack" && argc >= 5)
        {
            std::vector<Model> models;
            size_t total = 0;
            for (int i = 3; i < argc; i++)
            {
                auto file = input(argv[i]);
                models.push_back(read_vox(file));
                total += models.back().cells.size();
                if (models.size() > 256 || total > 1048576 || models.front().rgba != models.back().rgba ||
                    models.front().materials != models.back().materials)
                    throw std::runtime_error("PACK requires <=256 models, <=1048576 voxels and identical palettes");
            }
            output(argv[2], [&](auto &out) { write_pack(models, out); });
            std::cout << "{\"models\":" << models.size() << "}\n";
            return 0;
#ifdef VOXELIER_SURFACE
        }
        else if (cmd == "surface" && argc == 4)
        {
            auto file = input(argv[2]);
            m = read_vox(file);
            output(argv[3], [&](auto &out) { write_surface(m, out); });
            report(m);
            std::cout << '\n';
            return 0;
#endif
        }
        else
        {
            usage();
            return (cmd == "--help" || cmd == "-h" || cmd == "help") ? 0 : 2;
        }
        output(argv[argc - 1], [&](auto &out) { write_vox(m, out); });
        report(m);
        std::cout << '\n';
        return 0;
    }
    catch (const std::exception &e)
    {
        std::cerr << e.what() << '\n';
        return 1;
    }
}
