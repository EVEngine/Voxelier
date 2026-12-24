// Material masks for the 64-cubed AI rowing boat in this example.
#include "voxelier/model.hpp"
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#include "stb/stb_image.h"
#include <algorithm>
#include <filesystem>
#include <fstream>
#include <iostream>
#include <memory>
#include <stdexcept>

namespace
{
using voxelier::Point;
using Color = std::array<int, 3>;

// Coordinates in the original 1254-square AI painting. Use opaque pixels only.
Color swatch(const unsigned char *pixels, int width, int height, int x, int y)
{
    std::array<std::vector<int>, 3> channels;
    int cx = x * width / 1254, cy = y * height / 1254;
    for (int j = std::max(0, cy - 3); j <= std::min(height - 1, cy + 3); j++)
        for (int i = std::max(0, cx - 3); i <= std::min(width - 1, cx + 3); i++)
        {
            const auto *p = pixels + 4 * (j * width + i);
            if (p[3] < 240)
                continue;
            for (int k = 0; k < 3; k++)
                channels[k].push_back(p[k]);
        }
    Color color;
    for (int k = 0; k < 3; k++)
    {
        auto &values = channels[k];
        if (values.empty())
            throw std::runtime_error("material swatch is transparent");
        std::sort(values.begin(), values.end());
        color[k] = values[values.size() / 2];
    }
    return color;
}
uint32_t pack(Color c)
{
    return uint32_t(c[0]) | (uint32_t(c[1]) << 8) | (uint32_t(c[2]) << 16) | 0xff000000u;
}
int slot(Point p, const std::array<int, 4096> &height)
{
    auto [x, y, z] = p;
    if (y >= 20 && y <= 28 && (x < 17 || x > 44))
        return (x < 9 || x > 53) ? 9 : 8; // broad blades and narrower shafts
    if (y >= 23 && y <= 28 && z >= 37 && ((x >= 17 && x <= 21) || (x >= 41 && x <= 44)))
        return z >= 41 ? 11 : 10; // iron collars above the gunwales
    if (y >= 25 && y <= 30 && x >= 21 && x <= 40 && z >= 34 && z <= 36)
        return z == 36 ? 6 : 7; // transverse seat
    if (z >= 38)
        return 5; // upper face and tops of the stern corners
    int towardCentre = x < 31 ? 1 : -1;
    bool openAbove = height[x + 64 * y] == z ||
                     (x + towardCentre >= 0 && x + towardCentre < 64 && height[x + towardCentre + 64 * y] < z);
    if (z >= 26 && z <= 35 && openAbove && x >= 20 && x <= 41 && y >= 9 && y <= 55)
        return (y / 5) % 2 ? 3 : 4;    // warm, recessed inner planks
    return ((z - 21) / 4) % 2 ? 2 : 1; // outer wooden strakes
}
} // namespace
int main(int argc, char **argv)
{
    try
    {
        if (argc != 4)
            throw std::runtime_error("usage: paint-boat boat.vox concept.png colored.vox");
        if (std::filesystem::exists(argv[3]))
            throw std::runtime_error("output already exists");
        std::ifstream in(argv[1], std::ios::binary);
        auto model = voxelier::read_vox(in);
        if (model.size != Point{64, 64, 64})
            throw std::runtime_error("expected the original 64-cubed boat");
        int w, h, channels;
        std::unique_ptr<unsigned char, decltype(&stbi_image_free)> pixels(stbi_load(argv[2], &w, &h, &channels, 4),
                                                                          stbi_image_free);
        if (!pixels || w != h)
            throw std::runtime_error("expected square concept PNG");
        const std::array<std::array<int, 2>, 11> samples = {{{642, 858},
                                                             {660, 920},
                                                             {481, 421},
                                                             {390, 486},
                                                             {525, 244},
                                                             {583, 557},
                                                             {524, 640},
                                                             {345, 610},
                                                             {143, 922},
                                                             {404, 643},
                                                             {806, 387}}};
        for (size_t i = 0; i < samples.size(); i++)
            model.rgba[i] = pack(swatch(pixels.get(), w, h, samples[i][0], samples[i][1]));
        std::array<int, 4096> top;
        top.fill(-1);
        for (auto &[p, id] : model.cells)
            top[p[0] + 64 * p[1]] = std::max(top[p[0] + 64 * p[1]], p[2]);
        std::array<int, 12> counts{};
        for (auto &[p, id] : model.cells)
        {
            id = slot(p, top);
            counts[id]++;
        }
        std::ofstream out(argv[3], std::ios::binary);
        voxelier::write_vox(model, out);
        out.close();
        std::ifstream check(argv[3], std::ios::binary);
        if (!out || voxelier::read_vox(check) != model)
            throw std::runtime_error("VOX palette round trip failed");
        for (size_t i = 1; i < counts.size(); i++)
            std::cout << i << " " << counts[i] << " " << std::hex << model.rgba[i - 1] << std::dec << "\n";
    }
    catch (const std::exception &e)
    {
        std::cerr << e.what() << "\n";
        return 1;
    }
}
