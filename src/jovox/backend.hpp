#pragma once
#include "nlohmann/json.hpp"
#include "tensor/Graph.h"
#include "tensor/TF.h"
#include "tensor/Tensor.h"
#include <algorithm>
#include <array>
#include <bit>
#include <cblas.h>
#include <cmath>
#include <fstream>
#include <span>

namespace jovox
{
using Vec = std::vector<float>;
using namespace eve::tensor;
constexpr int width = 1536;
struct Token
{
    std::array<int, 3> xyz;
    int level;
    std::array<int, 8> slots;
};
class Weights
{
    std::string prefix;
    std::ifstream file;
    nlohmann::json header;
    std::streamoff base;
    std::streamoff payloadSize;
    std::map<std::string, Vec> cache;

  public:
    explicit Weights(const char *path, std::string prefix = "sparse_structure_flow_model.")
        : prefix(std::move(prefix)), file(path, std::ios::binary)
    {
        uint64_t n = 0;
        if (!file.read(reinterpret_cast<char *>(&n), 8) || n > 16777216)
            throw std::runtime_error("invalid safetensors header");
        std::string bytes(n, ' ');
        if (!file.read(bytes.data(), n))
            throw std::runtime_error("truncated header");
        header = nlohmann::json::parse(bytes);
        base = 8 + n;
        file.seekg(0, std::ios::end);
        payloadSize = file.tellg() - base;
    }
    const Vec &get(const std::string &name, std::initializer_list<int> shape)
    {
        const auto &t = header.at(prefix + name);
        const bool bf16 = t.at("dtype") == "BF16";
        if ((!bf16 && t.at("dtype") != "F32") || t.at("shape") != std::vector<int>(shape))
            throw std::runtime_error("wrong tensor: " + name);
        size_t count = 1;
        for (int d : shape)
            count *= d;
        const auto offsets = t.at("data_offsets").get<std::array<int64_t, 2>>();
        if (offsets[0] < 0 || offsets[1] < offsets[0] || offsets[1] > payloadSize ||
            offsets[1] - offsets[0] != int64_t(count * (bf16 ? 2 : 4)))
            throw std::runtime_error("invalid offsets: " + name);
        if (auto it = cache.find(name); it != cache.end())
            return it->second;
        file.seekg(base + offsets[0]);
        Vec w(count);
        if (bf16)
        {
            std::vector<uint16_t> raw(count);
            if (!file.read(reinterpret_cast<char *>(raw.data()), count * 2))
                throw std::runtime_error("short BF16 tensor: " + name);
            for (size_t i = 0; i < count; i++)
                w[i] = std::bit_cast<float>(uint32_t(raw[i]) << 16);
        }
        else if (!file.read(reinterpret_cast<char *>(w.data()), count * 4))
            throw std::runtime_error("short tensor: " + name);
        return cache.emplace(name, std::move(w)).first->second;
    }
    Vec linear(const Vec &x, int in, int out, const std::string &name, bool bias = true)
    {
        const auto &w = get(name + ".weight", {out, in});
        int rows = x.size() / in;
        Vec y(rows * out);
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, rows, out, in, 1, x.data(), in, w.data(), in, 0,
                    y.data(), out);
        if (bias)
        {
            const auto &b = get(name + ".bias", {out});
            for (size_t i = 0; i < y.size(); i++)
                y[i] += b[i % out];
        }
        return y;
    }
};
inline TF &runtime()
{
    return *TF::create();
}
inline Tensor matrix(const Vec &x, int cols)
{
    Tensor tensor(int(x.size() / cols), cols);
    std::copy(x.begin(), x.end(), tensor.data());
    return tensor;
}
inline Vec values(Tensor *result)
{
    std::unique_ptr<Tensor> owner(result);
    return Vec(result->data(), result->data() + result->getSize());
}
inline void activate(Vec &x, OpType type)
{
    auto t = matrix(x, x.size());
    x = values(type == OpType::Silu ? runtime().silu(&t) : runtime().gelu(&t));
}
inline Vec mlp(Weights &w, const Vec &x, int in, const std::string &name)
{
    auto h = w.linear(x, in, width, name + ".0");
    activate(h, OpType::Silu);
    return w.linear(h, width, width, name + ".2");
}
struct Condition
{
    const Vec &features;
    std::map<std::string, Vec> projections;
};
Vec forward(Weights &, const std::vector<Token> &, std::array<float, 2>, Condition *context);
Vec fixedContext();
Vec imageContext(const std::string &modelDir, const std::string &imagePath);
} // namespace jovox
