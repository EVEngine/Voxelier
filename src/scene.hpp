#pragma once
#include "voxelier/studio.hpp"
#include <nlohmann/json.hpp>
namespace voxelier
{
using Json = nlohmann::json;
struct Assembly
{
    Model model;
    std::map<Point, std::string> owners;
    Json info;
};
Json catalog();
Assembly assemble(const Json &);
Json analyze(Assembly &, int removeLimit = 0);
void require(bool condition, std::string message);
int integer(const Json &, int low, int high);
#ifdef VOXELIER_SURFACE
std::string preview(const Model &, const std::string &);
#endif
} // namespace voxelier
