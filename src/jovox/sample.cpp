#include "backend.hpp"
#include "voxelier/model.hpp"
#include <filesystem>
#include <iostream>
#include <numeric>
#include <random>
#include <simplesquirrel/simplesquirrel.hpp>

namespace jovox
{
struct Cell
{
    Token token;
    std::array<int, 8> born;
    std::array<bool, 8> locked{};
    bool exists;
};
using Level = std::vector<Cell>;
Level grid(int level)
{
    int side = level ? 16 : 4;
    Level cells;
    for (int x = 0; x < side; x++)
        for (int y = 0; y < side; y++)
            for (int z = 0; z < side; z++)
            {
                Cell c{};
                c.token.xyz = {x, y, z};
                c.token.level = level;
                c.token.slots.fill(256);
                c.born.fill(-1);
                c.exists = level == 0;
                cells.push_back(c);
            }
    return cells;
}
void refresh(const Level &root, Level &fine)
{
    for (auto &c : fine)
    {
        auto [x, y, z] = c.token.xyz;
        int parent = (x / 4) * 16 + (y / 4) * 4 + z / 4;
        int slot = ((x & 2) << 1) + (y & 2) + ((z & 2) >> 1);
        int bit = ((x & 1) << 2) + ((y & 1) << 1) + (z & 1);
        int label = root[parent].token.slots[slot];
        c.exists = label != 256 && (label & (1 << bit));
        if (!c.exists)
        {
            c.token.slots.fill(256);
            c.born.fill(-1);
            c.locked.fill(false);
        }
    }
}
struct Plan
{
    double keep, reveal;
};
Plan schedule(int step, int level, int steps)
{
    constexpr int cleanup = 8;
    if (step >= steps)
        return {1, level ? 1. / (cleanup - (step - steps)) : 0};
    double end = level ? 1. : 0.8;
    auto k = [&](int index) {
        double t = std::clamp(index / (steps * end), 0., 1.);
        return t * t;
    };
    double s = k(step - 1), t = k(step), b = k(step + 1);
    return {t > 0 && (level || t < 1) ? s / t : 1, level && step == steps - 1 ? 1. / (cleanup + 1)
                                                   : s >= 1                   ? 1
                                                                              : (b - s) / (1 - s)};
}
void erase(Level &cells, double keep, int step, std::mt19937 &rng)
{
    std::vector<int> eligible;
    int known = 0;
    for (int i = 0; i < int(cells.size()); i++)
        if (cells[i].exists)
            for (int s = 0; s < 8; s++)
            {
                auto &c = cells[i];
                if (c.token.slots[s] == 256)
                    continue;
                known++;
                if (c.born[s] < step - 1 && !c.locked[s])
                    eligible.push_back(i * 8 + s);
            }
    std::shuffle(eligible.begin(), eligible.end(), rng);
    std::stable_sort(eligible.begin(), eligible.end(),
                     [&](int a, int b) { return cells[a / 8].born[a % 8] < cells[b / 8].born[b % 8]; });
    int count = std::min<int>(eligible.size(), std::nearbyint(known * (1 - keep)));
    for (int i = 0; i < count; i++)
    {
        int id = eligible[i];
        cells[id / 8].token.slots[id % 8] = 256;
        cells[id / 8].born[id % 8] = -1;
    }
}
voxelier::Model sample(Weights &weights, int steps, float guidance, const Vec &context)
{
    std::array<Level, 2> levels = {grid(0), grid(1)};
    Condition condition{context, {}};
    std::mt19937 rng(0);
    for (int step = 0; step < steps + 8; step++)
    {
        refresh(levels[0], levels[1]);
        bool pending = false;
        for (auto &level : levels)
            for (auto &c : level)
                if (c.exists)
                    pending |= std::find(c.token.slots.begin(), c.token.slots.end(), 256) != c.token.slots.end();
        if (!pending)
            break;
        std::vector<Token> tokens;
        std::vector<std::pair<Cell *, int>> reveal;
        std::array<float, 2> ratios{};
        for (int l = 0; l < 2; l++)
        {
            auto &level = levels[l];
            if (l)
                refresh(levels[0], level);
            auto plan = schedule(step, l, steps);
            erase(level, plan.keep, step, rng);
            std::vector<std::pair<Cell *, int>> masked;
            int count = 0;
            for (auto &c : level)
                if (c.exists)
                {
                    int row = tokens.size();
                    tokens.push_back(c.token);
                    count += 8;
                    for (int s = 0; s < 8; s++)
                        if (c.token.slots[s] == 256)
                            masked.emplace_back(&c, row * 8 + s);
                }
            ratios[l] = count ? 1 - float(masked.size()) / count : 0;
            std::shuffle(masked.begin(), masked.end(), rng);
            int draws = std::min<int>(masked.size(), std::max(1, int(std::ceil(masked.size() * plan.reveal))));
            reveal.insert(reveal.end(), masked.begin(), masked.begin() + draws);
        }
        std::cerr << "step " << step + 1 << " tokens " << tokens.size() << " reveal " << reveal.size()
                  << std::endl;
        auto logits = forward(weights, tokens, ratios, &condition);
        if (guidance != 1.f)
        {
            auto negative = forward(weights, tokens, ratios, nullptr);
            const char *trace = std::getenv("JOVOX_TRACE_DIR");
            if (trace && (step == 0 || step == 39 || step == 79))
            {
                auto stem = std::filesystem::path(trace) / std::to_string(step + 1);
                auto dump = [&](const char *name, const Vec &v) {
                    std::ofstream out(stem.string() + name, std::ios::binary);
                    if (!out.write(reinterpret_cast<const char *>(v.data()), v.size() * sizeof(float)))
                        throw std::runtime_error("trace write failed");
                };
                if (step == 0)
                    dump(".context.f32", context);
                dump(".pos.f32", logits);
                dump(".neg.f32", negative);
                nlohmann::json snapshot = {
                    {"ratios", ratios}, {"guidance", guidance}, {"tokens", nlohmann::json::array()}};
                for (const auto &t : tokens)
                    snapshot["tokens"].push_back({{"xyz", t.xyz}, {"level", t.level}, {"slots", t.slots}});
                std::ofstream(stem.string() + ".json") << snapshot;
            }
            for (size_t i = 0; i < logits.size(); i++)
                logits[i] = negative[i] + guidance * (logits[i] - negative[i]);
            if (trace)
            {
                int changed = 0, allChanged = 0;
                auto different = [&](int idx) {
                    auto pos = logits.data() + size_t(idx) * 256, neg = negative.data() + size_t(idx) * 256;
                    return (std::max_element(pos, pos + 256) - pos) != (std::max_element(neg, neg + 256) - neg);
                };
                for (size_t idx = 0; idx < logits.size() / 256; idx++)
                    allChanged += different(idx);
                for (auto [cell, index] : reveal)
                    changed += different(index);
                std::cerr << "argmax step " << step + 1 << " all " << allChanged << " revealed " << changed << "/"
                          << reveal.size() << std::endl;
            }
        }
        for (auto [cell, index] : reveal)
        {
            auto row = std::span(logits).subspan(size_t(index) * 256, 256);
            if (!std::all_of(row.begin(), row.end(), [](float v) { return std::isfinite(v); }))
                throw std::runtime_error("nonfinite logits");
            int s = index % 8;
            cell->token.slots[s] = std::max_element(row.begin(), row.end()) - row.begin();
            cell->born[s] = step;
            cell->locked[s] = reveal.size() == 1;
        }
    }
    refresh(levels[0], levels[1]);
    voxelier::Model model;
    model.size = {64, 64, 64};
    model.rgba[1] = 0xffcccccc;
    for (auto &level : levels)
        for (auto &c : level)
            if (c.exists)
                for (int s = 0; s < 8; s++)
                {
                    int mask = c.token.slots[s];
                    if (mask == 256)
                        throw std::runtime_error("unresolved sampler state");
                    if (!c.token.level)
                        continue;
                    for (int b = 0; b < 8; b++)
                        if (mask & (1 << b))
                        {
                            voxelier::Point pos{};
                            for (int a = 0; a < 3; a++)
                                pos[a] = 4 * c.token.xyz[a] + 2 * ((s >> (2 - a)) & 1) + ((b >> (2 - a)) & 1);
                            model.cells[pos] = 1;
                        }
                }
    return model;
}
} // namespace jovox
namespace eve::jovox_plugin
{
class JoVox : public Module
{
  public:
    Module_REG(JoVox);
    int generate(const std::string &checkpoint, const std::string &output, float guidance)
    {
        return run(checkpoint, output, guidance, jovox::fixedContext());
    }
    void exportImageFeatures(const std::string &encoder, const std::string &image, const std::string &output)
    {
        if (std::filesystem::exists(output))
            throw std::runtime_error("output exists");
        auto features = jovox::imageContext(encoder, image);
        std::ofstream out(output, std::ios::binary);
        out.write(reinterpret_cast<const char *>(features.data()), features.size() * sizeof(float));
        out.close();
        if (!out)
            throw std::runtime_error("feature output failed");
    }
    int generateImage(const std::string &checkpoint, const std::string &encoder, const std::string &image,
                      const std::string &output)
    {
        return run(checkpoint, output, 1.5f, jovox::imageContext(encoder, image));
    }

    int generateImageWithSteps(const std::string &checkpoint, const std::string &encoder, const std::string &image,
                               const std::string &output, int steps)
    {
        if (steps < 1 || steps > 256)
            throw std::runtime_error("sampling steps must be in [1, 256]");
        return run(checkpoint, output, 1.5f, jovox::imageContext(encoder, image), steps);
    }

  private:
    int run(const std::string &checkpoint, const std::string &output, float guidance, const jovox::Vec &context, int steps = 72)
    {
        if (!std::isfinite(guidance) || guidance < 1)
            throw std::runtime_error("guidance must be finite and at least 1");
        if (std::filesystem::exists(output))
            throw std::runtime_error("output exists");
        jovox::Weights weights(checkpoint.c_str());
        auto model = jovox::sample(weights, steps, guidance, context);
        if (model.cells.empty())
            throw std::runtime_error("model generated no occupied cells");
        std::ofstream out(output, std::ios::binary);
        voxelier::write_vox(model, out);
        out.close();
        if (!out)
            throw std::runtime_error("VOX write failed");
        std::ifstream in(output, std::ios::binary);
        const auto decoded = voxelier::read_vox(in);
        if (decoded.size != model.size || decoded.cells != model.cells)
            throw std::runtime_error("VOX round-trip mismatch");
        return int(model.cells.size());
    }
};
Module_IMPL(JoVox, new JoVox());
void JoVox::expose(ssq::Table &table)
{
    auto cls = table.addClass(name, JoVox::create, false);
    expose(cls);
}
void JoVox::expose(ssq::Class &cls)
{
    cls.addFunc("generate", &JoVox::generate);
    cls.addFunc("exportImageFeatures", &JoVox::exportImageFeatures);
    cls.addFunc("generateImageWithSteps", &JoVox::generateImageWithSteps);
    cls.addFunc("generateImage", &JoVox::generateImage);
}
} // namespace eve::jovox_plugin
EVE_PLUGIN_EXPORT int eve_plugin_init()
{
    return 0;
}
