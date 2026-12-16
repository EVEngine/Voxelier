#include "voxelier/studio.hpp"
#include <iostream>
#include <sstream>
#include <stdexcept>
#include <string>
using namespace voxelier;
namespace
{
void check(bool value, int line)
{
    if (!value)
        throw std::runtime_error("check failed at " + std::to_string(line));
}
#define CHECK(...) check((__VA_ARGS__), __LINE__)
template <class Fn> void reject(Fn f)
{
    try
    {
        f();
    }
    catch (const std::runtime_error &)
    {
        return;
    }
    throw std::runtime_error("expected rejection");
}
Model run(std::string body)
{
    std::istringstream src("size(9,9,9);color(1,0xff0000);color(2,0x00ff00);color(3,0x0000ff);" + body);
    return script(src);
}
std::string encode(const Model &m)
{
    std::ostringstream out;
    write_vox(m, out);
    return out.str();
}
Document decode(std::string bytes)
{
    std::istringstream in(bytes);
    return read_document(in);
}
void set32(std::string &data, int offset, unsigned n)
{
    for (int i = 0; i < 4; i++)
        data[offset + i] = char(n >> (i * 8));
}
} // namespace
int main()
{
    CHECK(run("sphere(4,4,4,1,1);").cells.size() == 7);
    CHECK(run("ellipsoid(4,4,4,2,1,1,1);").cells.size() == 9);
    CHECK(run("cylinder(4,4,0,1,3,1);").cells.size() == 15);
    CHECK(run("cone(4,4,0,1,2,1);").cells.size() == 6);
    CHECK(run("line(0,0,0,8,7,6,1);").cells.size() == 9);
    auto curve = run("curve(0,0,0,0,8,0,8,8,0,8,0,0,1);");
    CHECK(curve.cells.contains({0, 0, 0}) && curve.cells.contains({4, 6, 0}) && curve.cells.contains({8, 0, 0}));
    auto m = run("box(0,0,0,2,2,2,1);mode(SUBTRACT);box(0,0,0,0,2,2,2);mode(INTERSECT);box(0,0,0,1,2,2,3);");
    CHECK(m.cells.size() == 9 && m.cells.at({1, 1, 1}) == 1);
    CHECK(run("box(0,0,0,0,0,0,1);mirror(X,1);").cells.size() == 2);
    CHECK(run("box(0,0,0,0,0,0,1);mirror(Y,0);").cells.contains({0, 8, 0}));
    CHECK(run("box(1,2,3,1,2,3,1);rotate(Z,1);").cells.contains({6, 1, 3}));
    CHECK(run("box(1,2,3,1,2,3,1);rotate(X,-1);").cells.contains({1, 3, 6}));
    CHECK(run("box(1,2,3,1,2,3,1);extrude(Z,-3);").cells.size() == 4);
    CHECK(run("box(0,0,0,8,0,0,1);select(2,0,0,4,0,0);clear();").cells.size() == 6);
    CHECK(run("box(0,0,0,8,0,0,1);select(2,0,0,4,0,0);paint(2);all();").cells.at({2, 0, 0}) == 2);
    CHECK(run("box(4,4,4,4,4,4,1);outline(2);").cells.size() == 7);
    auto lit = run("box(0,0,0,0,0,2,1);shade(2);");
    CHECK(lit.cells.at({0, 0, 2}) == 2 && lit.cells.at({0, 0, 1}) == 1);
    auto ramp = run("box(0,0,0,8,0,0,1);gradient(X,1,3);");
    CHECK(ramp.cells.at({4, 0, 0}) == 2 && ramp.cells.at({8, 0, 0}) == 3);
    auto reduced = run("box(0,0,0,2,0,0,1);box(3,0,0,3,0,0,3);quantize(1);");
    CHECK(reduced.rgba[0] == 0xff4000bfu && reduced.cells.at({3, 0, 0}) == 1);
    auto pair = run("box(0,0,0,8,0,0,1);gradient(X,1,3);quantize(2);");
    CHECK(pair.rgba[0] && pair.rgba[1] && !pair.rgba[2]);
    for (auto cmd : {"sphere(0,0,0,3,1);", "box(0,0,0,1,1,1,4);", "size(1,1,1);", "box(0,0,0,1,1,1,1);quantize(0);",
                     "box(0,0,0,1,1,1,1);extrude(X,-1);", "local x=;",
                     "box(0,0,0,0,0,0,1);select(0,0,0,4,3,0);rotate(Z,1);", "color(1,1.2);"})
        reject([&] { run(cmd); });
    auto glow = run("box(0,0,0,1,1,1,1);box(2,2,2,2,2,2,2);emit(2,70,1);quantize(2);");
    auto glowDoc = decode(encode(glow));
    CHECK(glowDoc.models[0] == glow);
    auto &mat = glow.materials.at(glow.cells.at({2, 2, 2}));
    CHECK(mat.at("_type") == "_emit" && mat.at("_emit") == "0.70" && mat.at("_flux") == "1");
    CHECK(!glow.materials.contains(glow.cells.at({0, 0, 0})));
    reject([] { run("box(0,0,0,1,1,1,1);box(2,2,2,2,2,2,2);emit(2,70,1);quantize(1);"); });
    reject([] { run("box(0,0,0,1,1,1,1);emit(1,101,1);"); });
    auto broken = encode(glow);
    set32(broken, int(broken.rfind("MATL")) + 20, 50000);
    reject([&] { decode(broken); });
    auto bytes = encode(m);
    auto shortPalette = bytes.substr(0, bytes.size() - 4);
    set32(shortPalette, 16, unsigned(shortPalette.size() - 20));
    set32(shortPalette, int(shortPalette.size()) - 1028, 1020);
    CHECK(decode(shortPalette).models.at(0) == m);
    auto noPalette = bytes.substr(0, bytes.size() - 1036);
    set32(noPalette, 16, unsigned(noPalette.size() - 20));
    auto plain = decode(noPalette).models.at(0);
    CHECK(plain.rgba[0] == 0xffffffffu && plain.rgba[214] == 0xff330000u && plain.rgba[254] == 0xff111111u);
    std::ostringstream packed;
    write_pack(std::array<Model, 2>{m, curve}, packed);
    auto doc = decode(packed.str());
    CHECK(doc.models.size() == 2 && doc.models[0] == m && doc.models[1] == curve);
    auto scene = packed.str();
    set32(scene, 4, 200);
    scene.append("LAYR", 4);
    scene.append(20, '\0');
    set32(scene, int(scene.size()) - 20, 12);
    set32(scene, 16, unsigned(scene.size() - 20));
    auto sc = decode(scene);
    CHECK(sc.version == 200 && sc.metadata_chunks == 1 && sc.models[1] == curve);
    reject([&] {
        std::istringstream input(scene);
        read_vox(input);
    });
    set32(scene, 32, 3);
    reject([&] { decode(scene); });
    reject([&] {
        std::ostringstream out;
        write_pack(std::array<Model, 2>{m, reduced}, out);
    });
    std::cout << "geometry, CSG, selection, palette, script and VOX checks passed\n";
}
