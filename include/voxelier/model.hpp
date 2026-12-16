#pragma once
#include <array>
#include <cstdint>
#include <iosfwd>
#include <map>
#include <span>
#include <string>
#include <vector>
namespace voxelier
{
using Point = std::array<int, 3>;
/// Sparse, Z-up voxel model. Index zero means empty.
struct Model
{
    Point size{};
    std::map<Point, int> cells;
    std::array<std::uint32_t, 256> rgba{};
    std::map<int, std::map<std::string, std::string>> materials;
    bool operator==(const Model &) const = default;
};
/// Read a bounded text recipe with size, color and box commands.
Model compile(std::istream &);
/// Serialize one VOX 150 model with an explicit palette.
void write_vox(const Model &, std::ostream &);
/// Local-space models. Scene and material records are counted, never silently rewritten.
struct Document
{
    unsigned version = 150, metadata_chunks = 0;
    std::vector<Model> models;
};
Document read_document(std::istream &);
void write_pack(std::span<const Model> models, std::ostream &);
/// Require a single model without side metadata for safe editing.
Model read_vox(std::istream &);
} // namespace voxelier
