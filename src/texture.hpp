#pragma once
#include <array>
#include <filesystem>
#include <memory>
#include <vector>
namespace voxelier
{
struct ImageMap
{
    int w, h;
    std::vector<unsigned char> pixels;
};
struct Texture
{
    std::shared_ptr<ImageMap> image;
    std::array<float, 2> uv[3]{};
    int wrap[2]{10497, 10497};
    unsigned sample(double a, double b, unsigned tint) const;
};
std::shared_ptr<ImageMap> decodeMap(const unsigned char *, size_t, size_t &);
std::string sibling(const std::filesystem::path &, const std::string &);
} // namespace voxelier
