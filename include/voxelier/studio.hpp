#pragma once
#include "voxelier/model.hpp"
#include <string>
#include <vector>
namespace voxelier
{
/// Squirrel commands share this state. Coordinates and selection ends are inclusive.
class Studio
{
  public:
    Model model;
    void command(const std::string &name, const std::vector<int> &args);

  private:
    Point lo{}, hi{255, 255, 255};
    int op = 0, symmetry = 0;
    bool selected(Point p) const;
    void check(Point p) const;
    void combine(const std::map<Point, int> &brush);
    void transform(const std::string &, const std::vector<int> &);
    void art(const std::string &, const std::vector<int> &);
    void style(const std::string &, const std::vector<int> &);
};
/// Execute trusted Squirrel source in a fresh VM without file or process bindings.
Model script(std::istream &source, Model initial = {});
} // namespace voxelier
