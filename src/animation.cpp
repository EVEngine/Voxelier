#include "scene.hpp"
#include <cmath>
namespace voxelier
{
// Sample absolute keys before applying the frame-specific drawing override.
// Never accumulate rounded deltas, so seeking has no dependency on previous frames.
std::vector<Model> animate(const Json &clip)
{
    require(clip.is_object(), "expected clip object");
    for (auto &[k, v] : clip.items())
        require(k == "scene" || k == "frames" || k == "tracks" || k == "fps", "unknown clip field " + k);
    auto &scene = clip.at("scene");
    auto &frames = clip.at("frames");
    integer(clip.at("fps"), 1, 60);
    require(frames.is_array() && !frames.empty() && frames.size() <= 64, "expected 1..64 frame patches");
    auto tracks = clip.value("tracks", Json::object());
    require(tracks.is_object(), "expected tracks object");
    std::vector<Model> models;
    size_t total = 0;
    for (int t = 0; t < int(frames.size()); ++t)
    {
        try
        {
            Json doc = scene;
            for (auto &[id, keys] : tracks.items())
            {
                auto &item = doc.at("instances").at(id);
                require(keys.is_array() && keys.size() && keys.size() <= frames.size(), "expected keyframes");
                int prev = -1;
                Point last{};
                for (auto &key : keys)
                {
                    require(key.is_array() && key.size() == 5, "expected [frame,x,y,z,turns]");
                    int frame = integer(key[0], prev + 1, int(frames.size()) - 1);
                    Point p;
                    for (int k = 0; k < 3; k++)
                        p[k] = integer(key[k + 1], 0, 255);
                    int turns = integer(key[4], 0, 3);
                    require(prev != -1 || frame == 0, "track must start at zero");
                    if (frame <= t)
                    {
                        item["at"] = p;
                        item["turns"] = turns;
                    }
                    else if (prev <= t)
                    {
                        Point pos;
                        for (int k = 0; k < 3; k++)
                            pos[k] = int(std::round(last[k] + double(t - prev) * (p[k] - last[k]) / (frame - prev)));
                        item["at"] = pos;
                    }
                    last = p;
                    prev = frame;
                }
            }
            require(frames[t].is_object(), "expected frame merge patch");
            doc.merge_patch(frames[t]);
            auto a = assemble(doc);
            auto &m = a.model;
            total += m.cells.size();
            require(total <= 1048576, "clip exceeds PACK limit");
            if (t)
                require(m.size == models[0].size && m.rgba == models[0].rgba && m.materials == models[0].materials,
                        "frames require shared canvas and palette");
            models.push_back(std::move(m));
        }
        catch (const std::exception &e)
        {
            throw std::runtime_error("frame " + std::to_string(t) + ": " + e.what());
        }
    }
    return models;
}
} // namespace voxelier
