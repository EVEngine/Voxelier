#pragma once
#include <array>
#include <cstdint>
#include <iosfwd>
#include <map>
namespace voxelier
{
using Point = std::array<int, 3>;
/// Sparse, Z-up voxel model. Index zero means empty.
struct Model
{
    Point size{};
    std::map<Point, int> cells;
    std::array<std::uint32_t, 256> rgba{};
    bool operator==(const Model &) const = default;
};
/// Read a bounded text recipe with size, color and box commands.
Model compile(std::istream &);
/// Serialize one VOX 150 model with an explicit palette.
void write_vox(const Model &, std::ostream &);
/// Read the strict single-model subset. Unsupported chunks fail explicitly.
Model read_vox(std::istream &);
} // namespace voxelier
