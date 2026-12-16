#include "voxelier/studio.hpp"
#include <algorithm>
#include <stdexcept>
namespace voxelier
{
namespace
{
void require(bool ok, const char *reason)
{
    if (!ok)
        throw std::runtime_error(reason);
}
int channel(std::uint32_t c, int axis)
{
    return int(c >> (8 * axis)) & 255;
}
void quantize(Model &m, int target)
{
    require(target >= 1 && target <= 255, "palette size must be 1..255");
    std::array<int, 256> freq{};
    for (auto &[p, c] : m.cells)
        ++freq[c];
    using Group = std::vector<int>;
    std::vector<Group> groups(1), reserved;
    for (int i = 1; i <= 255; i++)
        if (freq[i])
        {
            if (m.materials.contains(i))
                reserved.push_back({i});
            else
                groups[0].push_back(i);
        }
    target -= int(reserved.size());
    require(target >= int(!groups[0].empty()), "palette too small to preserve material slots");
    if (groups[0].empty())
        return;
    // Weighted median cut. Ties follow group order, then RGB channel, then original ID.
    while (int(groups.size()) < target)
    {
        int best = 0, axis = 0, index = 0;
        for (int i = 0; i < int(groups.size()); i++)
            for (int k = 0; k < 3; k++)
            {
                int low = 255, high = 0;
                for (int c : groups[i])
                {
                    int value = channel(m.rgba[c - 1], k);
                    low = std::min(value, low);
                    high = std::max(value, high);
                }
                if (high - low > best)
                {
                    best = high - low;
                    axis = k;
                    index = i;
                }
            }
        if (!best)
            break;
        auto &group = groups[index];
        std::sort(group.begin(), group.end(), [&](int a, int b) {
            int x = channel(m.rgba[a - 1], axis), y = channel(m.rgba[b - 1], axis);
            return x == y ? a < b : x < y;
        });
        int total = 0;
        for (int c : group)
            total += freq[c];
        size_t split = 0;
        int sum = 0;
        do
        {
            sum += freq[group[split++]];
        } while (2 * sum < total && split + 1 < group.size());
        Group next(group.begin() + split, group.end());
        group.resize(split);
        groups.push_back(std::move(next));
    }
    std::array<int, 256> map{};
    decltype(m.rgba) palette{};
    decltype(m.materials) materials;
    groups.insert(groups.end(), reserved.begin(), reserved.end());
    int id = 0;
    for (auto &group : groups)
    {
        ++id;
        if (m.materials.contains(group.front()))
            materials[id] = m.materials.at(group.front());
        unsigned total = 0;
        std::array<unsigned, 4> sum{};
        for (int c : group)
        {
            map[c] = id;
            total += freq[c];
            for (int k = 0; k < 4; k++)
                sum[k] += channel(m.rgba[c - 1], k) * freq[c];
        }
        for (int k = 0; k < 4; k++)
            palette[id - 1] |= ((sum[k] + total / 2) / total) << (8 * k);
    }
    m.materials = std::move(materials);
    m.rgba = palette;
    for (auto &[p, c] : m.cells)
        c = map[c];
}
} // namespace
void Studio::style(const std::string &name, const std::vector<int> &a)
{
    if (name == "quantize")
    {
        require(a.size() == 1, "quantize expects colour count");
        quantize(model, a[0]);
        return;
    }
    auto valid = [&](int id) { require(id > 0 && id < 256 && model.rgba[id - 1], "undefined palette index"); };
    if (name == "gradient")
    {
        require(a.size() == 3 && a[0] >= 0 && a[0] <= 2, "gradient expects axis, first, last");
        int axis = a[0], span = hi[axis] - lo[axis];
        valid(a[1]);
        valid(a[2]);
        for (int i = std::min(a[1], a[2]); i <= std::max(a[1], a[2]); i++)
            valid(i);
        for (auto &[p, c] : model.cells)
            if (selected(p))
                c = span ? ((hi[axis] - p[axis]) * a[1] + (p[axis] - lo[axis]) * a[2] + span / 2) / span : a[1];
        return;
    }
    require(a.size() == 1, "expected one colour argument");
    valid(a[0]);
    if (name == "outline")
    {
        auto copy = model.cells;
        for (auto &[p, c] : model.cells)
            if (selected(p))
                for (int i = 0; i < 3; i++)
                    for (int delta : {-1, 1})
                    {
                        auto q = p;
                        q[i] += delta;
                        if (selected(q))
                            copy.try_emplace(q, a[0]);
                        require(copy.size() <= 1048576, "outline too large");
                    }
        model.cells.swap(copy);
        return;
    }
    for (auto &[p, c] : model.cells)
        if (selected(p))
        {
            auto above = p;
            above[2]++;
            if (name == "paint" || !model.cells.contains(above))
                c = a[0];
        }
}
} // namespace voxelier
