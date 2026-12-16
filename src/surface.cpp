#include "voxelier/surface.hpp"
#include "voxel/VoxelRectDecode.h"
#include <ostream>
#include <stdexcept>
namespace voxelier
{
// Keep VOX axes. EVEngine packs chunk-local coordinates in five bits.
// Geometry only: the 7-bit texture field cannot store all VOX indices.
void write_surface(const Model &model, std::ostream &out)
{
    using namespace eve::voxel;
    constexpr int edge = kChunkSize;
    int base = 1;
    for (const auto &entry : model.cells)
    {
        auto p = entry.first;
        auto [x, y, z] = p;
        auto rect = PackedRect::pack(x % edge, y % edge, z % edge, 1, 1, 0);
        for (int face = 0; face < faceDirCount(); ++face)
        {
            auto next = p;
            next[face / 2] += face % 2 ? -1 : 1;
            if (model.cells.contains(next))
                continue;
            auto q = decodePackedRect(rect, static_cast<FaceDir>(face), float(x - x % edge), float(y - y % edge),
                                      float(z - z % edge));
            for (auto &corner : q.corners)
                out << "v " << corner[0] << " " << corner[1] << " " << corner[2] << '\n';
            out << "f " << base << " " << base + 3 << " " << base + 2 << " " << base + 1 << '\n';
            base += 4;
        }
    }
    if (!out)
        throw std::runtime_error("OBJ write failed");
}
} // namespace voxelier
