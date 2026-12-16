#pragma once
#include "voxelier/model.hpp"
namespace voxelier
{
/// Emit exposed quads using EVEngine chunk decoding, in VOX coordinates.
void write_surface(const Model &, std::ostream &);
} // namespace voxelier
