#pragma once
#include "voxelier/studio.hpp"
#include <filesystem>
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
std::string sceneGraph(const Json &);
Json analyze(Assembly &, int removeLimit = 0);
void require(bool condition, std::string message);
int integer(const Json &, int low, int high);
std::string gameAsset(const Model &, int, const Json &, Json &);
void indexColors(Model &, int);
Model reference(const std::filesystem::path &, int, int, const std::string &, int);
Json restyle(Model &, const std::string &, const Model *);
Json autoRig(const Model &);
Json quality(Assembly &);
Json artCatalog();
Json author(const std::filesystem::path &, const std::string &, int, Model &, int steps = 0);
Json extractPart(Model &, const std::string &, const std::string &);
std::string cutout(const std::filesystem::path &, int);
std::string projection(const Model &, const std::string &, bool);
Json multiView(const std::filesystem::path &, const Json &, Model &, const std::string &);
#ifdef VOXELIER_SURFACE
Json refine(Model &, const std::string &, int);
#endif
Model voxelize(const std::filesystem::path &, int, bool);
std::vector<Model> animate(const Json &);
void process(Model &, const Json &);
#ifdef VOXELIER_SURFACE
std::string sprites(const std::vector<Model> &, const std::string &, int, int);
std::string preview(const Model &, const std::string &, const std::map<std::string, float> &);
#endif
} // namespace voxelier
