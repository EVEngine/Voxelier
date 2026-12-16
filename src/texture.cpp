#include "texture.hpp"
#include <algorithm>
#include <cmath>
#include <fstream>
#include <stdexcept>
#define STB_IMAGE_IMPLEMENTATION
#define STBI_ONLY_PNG
#define STBI_ONLY_JPEG
#define STBI_NO_STDIO
#define STBI_MAX_DIMENSIONS 8192
#include <stb/stb_image.h>
namespace voxelier
{
std::string sibling(const std::filesystem::path &path, const std::string &name)
{
    auto p = path.parent_path() / name;
    if (name.empty() || name.size() > 120 ||
        name.find_first_not_of("abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ0123456789-_.") !=
            std::string::npos ||
        name.find("..") != std::string::npos || !std::filesystem::is_regular_file(std::filesystem::symlink_status(p)) ||
        std::filesystem::hard_link_count(p) != 1 || std::filesystem::file_size(p) > 32 * 1024 * 1024)
        throw std::runtime_error("expected regular sibling file");
    std::ifstream in(p, std::ios::binary);
    if (!in)
        throw std::runtime_error("cannot open sibling");
    return std::string((std::istreambuf_iterator<char>(in)), {});
}
std::shared_ptr<ImageMap> decodeMap(const unsigned char *bytes, size_t length, size_t &budget)
{
    auto im = std::make_shared<ImageMap>();
    int components;
    if (!length || length > 32 * 1024 * 1024 ||
        !stbi_info_from_memory(bytes, int(length), &im->w, &im->h, &components) || im->w < 1 || im->h < 1 ||
        size_t(im->w) * im->h > budget)
        throw std::runtime_error("invalid or oversized texture");
    std::unique_ptr<unsigned char, decltype(&stbi_image_free)> pixels(
        stbi_load_from_memory(bytes, int(length), &im->w, &im->h, &components, 4), stbi_image_free);
    if (!pixels)
        throw std::runtime_error("cannot decode PNG/JPEG");
    budget -= im->w * im->h;
    im->pixels.assign(pixels.get(), pixels.get() + 4 * im->w * im->h);
    return im;
}
unsigned Texture::sample(double a, double b, unsigned tint) const
{
    a = std::clamp(a, 0., 1.);
    b = std::clamp(b, 0., 1.);
    if (a + b > 1)
    {
        double sum = a + b;
        a /= sum;
        b /= sum;
    }
    auto texel = [&](int axis, int extent) {
        double v = (1 - a - b) * uv[0][axis] + a * uv[1][axis] + b * uv[2][axis];
        if (!std::isfinite(v))
            throw std::runtime_error("invalid UV");
        if (wrap[axis] == 33071)
            v = std::clamp(v, 0., 1.);
        else if (wrap[axis] == 33648)
            v = 1 - std::abs(std::fmod(std::abs(v), 2.) - 1.);
        else
            v -= std::floor(v);
        return std::min(extent - 1, int(v * extent));
    };
    auto *p = image->pixels.data() + 4 * (texel(1, image->h) * image->w + texel(0, image->w));
    unsigned result = 0xff000000u;
    for (int i = 0; i < 3; ++i)
        result |= ((p[i] * ((tint >> (8 * i)) & 255) + 127) / 255) << (8 * i);
    return result;
}
} // namespace voxelier
