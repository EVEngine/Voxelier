#pragma once
#include <cstdint>
#include <glm/glm.hpp>
#include <string>
#include <vector>
namespace voxelier
{
struct Params
{
    glm::ivec4 dims;      // xyz grid size, image edge
    glm::ivec4 pass;      // first sample, batch size, path depth, emission face count
    glm::vec4 center;     // w: view width
    glm::vec4 toward;     // camera direction, w: sun intensity
    glm::vec4 right;      // w: sky intensity
    glm::vec4 atmosphere; // fog density, warmth, azimuth (radians), sprite flag
    glm::vec4 up;         // w: limit for AO rays in preview
};
static_assert(sizeof(Params) == 112);
struct Scene
{
    Params p{};
    std::vector<uint32_t> grid;
    std::vector<glm::vec4> data;
};
using Pixels = std::vector<glm::vec4>;
std::string gpuRender(Scene const &, Pixels &, int samples);
int render(int argc, char **argv);
} // namespace voxelier
