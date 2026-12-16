#include "stdlib.hpp"
#include "voxelier/studio.hpp"
#include <istream>
#include <iterator>
#include <limits>
#include <memory>
#include <squirrel.h>
#include <stdexcept>
namespace voxelier
{
namespace
{
struct State
{
    Studio studio;
    std::string error;
};
State &state(HSQUIRRELVM vm)
{
    return *static_cast<State *>(sq_getsharedforeignptr(vm));
}
void compile_error(HSQUIRRELVM vm, const SQChar *msg, const SQChar *, SQInteger line, SQInteger col)
{
    state(vm).error = "line " + std::to_string(line) + ":" + std::to_string(col) + " " + msg;
}
SQInteger invoke(HSQUIRRELVM vm)
{
    const SQChar *name = nullptr;
    if (SQ_FAILED(sq_getstring(vm, -1, &name)))
        return sq_throwerror(vm, "missing command");
    try
    {
        std::vector<int> args;
        for (SQInteger i = 2; i < sq_gettop(vm); i++)
        {
            SQInteger v = 0;
            if (sq_gettype(vm, i) != OT_INTEGER || SQ_FAILED(sq_getinteger(vm, i, &v)) ||
                v < std::numeric_limits<int>::min() || v > std::numeric_limits<int>::max())
                throw std::runtime_error("expected 32-bit integer");
            args.push_back(int(v));
        }
        state(vm).studio.command(name, args);
        return 0;
    }
    catch (const std::exception &e)
    {
        std::string msg = std::string(name) + ": " + e.what();
        SQStackInfos where{};
        if (SQ_SUCCEEDED(sq_stackinfos(vm, 1, &where)))
            msg = "line " + std::to_string(where.line) + " " + msg;
        return sq_throwerror(vm, msg.c_str());
    }
}
} // namespace
Model script(std::istream &input, Model initial)
{
    std::string source(1048577, '\0');
    input.read(source.data(), source.size());
    source.resize(size_t(input.gcount()));
    if (source.size() > 1048576)
        throw std::runtime_error("script exceeds 1 MiB");
    if (source.starts_with("\xef\xbb\xbf"))
        source.erase(0, 3);
    if (input.bad() || source.size() > 1048576 || source.find('\0') != std::string::npos)
        throw std::runtime_error("invalid script or over 1 MiB");
    State s;
    s.studio.model = std::move(initial);
    if (s.studio.model.size[0])
        s.studio.command("all", {});
    auto vm = sq_open(1024);
    if (!vm)
        throw std::runtime_error("VM allocation failed");
    std::unique_ptr<SQVM, decltype(&sq_close)> owner(vm, sq_close);
    sq_setsharedforeignptr(vm, &s);
    sq_setcompilererrorhandler(vm, compile_error);
    sq_pushroottable(vm);
    for (auto name : {"symmetry",  "stroke",   "smooth", "erode",   "texture",  "terrain", "ramp",   "dielectric",
                      "size",      "color",    "mode",   "select",  "all",      "clear",   "box",    "sphere",
                      "ellipsoid", "cylinder", "cone",   "line",    "curve",    "rotate",  "mirror", "extrude",
                      "paint",     "gradient", "shade",  "outline", "quantize", "emit",    "metal",  "glass"})
    {
        sq_pushstring(vm, name, -1);
        sq_pushstring(vm, name, -1);
        sq_newclosure(vm, invoke, 1);
        sq_newslot(vm, -3, SQFalse);
    }
    int i = 0;
    for (auto name : {"X", "Y", "Z", "UNION", "SUBTRACT", "INTERSECT"})
    {
        sq_pushstring(vm, name, -1);
        sq_pushinteger(vm, i++ % 3);
        sq_newslot(vm, -3, SQFalse);
    }
    if (SQ_FAILED(sq_compilebuffer(vm, librarySource, sizeof(librarySource) - 1, "voxelier.nut", SQTrue)))
        throw std::runtime_error(s.error);
    sq_pushroottable(vm);
    if (SQ_FAILED(sq_call(vm, 1, SQFalse, SQTrue)))
        throw std::runtime_error("cannot load stdlib");
    if (SQ_FAILED(sq_compilebuffer(vm, source.c_str(), SQInteger(source.size()), "recipe", SQTrue)))
        throw std::runtime_error(s.error.empty() ? "invalid script" : s.error);
    sq_pushroottable(vm);
    if (SQ_FAILED(sq_call(vm, 1, SQFalse, SQTrue)))
    {
        sq_getlasterror(vm);
        const SQChar *text = nullptr;
        if (SQ_SUCCEEDED(sq_getstring(vm, -1, &text)))
            throw std::runtime_error(text);
        throw std::runtime_error("script execution failed");
    }
    if (sq_getvmstate(vm) == SQ_VMSTATE_SUSPENDED)
        throw std::runtime_error("script suspended");
    if (s.studio.model.cells.empty())
        throw std::runtime_error("script returned an empty model");
    return std::move(s.studio.model);
}
} // namespace voxelier
