#include "backend.hpp"
#include <filesystem>
#include <numbers>
#define STB_IMAGE_IMPLEMENTATION
#define STB_IMAGE_STATIC
#define STBI_ONLY_PNG
#include "stb/stb_image.h"

namespace jovox
{
namespace
{
constexpr int channels = 1024, headDim = 64, heads = 16, side = 512, patch = 16, grid = side / patch;

// Robust crops around alpha > 0.8. Sample RGB and alpha separately, then
// premultiply, as in crop_to_alpha_square and ImageEncoder._build_cond.
// Input here is a prepared 512-square RGBA image.
Vec patches(const std::string &path)
{
    int w, h, n;
    if (!stbi_info(path.c_str(), &w, &h, &n) || w != side || h != side || n != 4)
        throw std::runtime_error("DINO input must be a prepared 512x512 RGBA PNG");
    std::unique_ptr<stbi_uc, decltype(&stbi_image_free)> pixels(stbi_load(path.c_str(), &w, &h, &n, 4),
                                                                stbi_image_free);
    if (!pixels)
        throw std::runtime_error("PNG decode failed");
    int xmin = w, ymin = h, xmax = -1, ymax = -1;
    for (int y = 0; y < h; y++)
        for (int x = 0; x < w; x++)
            if (pixels.get()[(y * w + x) * 4 + 3] > 204)
            {
                xmin = std::min(xmin, x);
                xmax = std::max(xmax, x);
                ymin = std::min(ymin, y);
                ymax = std::max(ymax, y);
            }
    if (xmax < 0)
        throw std::runtime_error("empty alpha crop");
    int edge = std::max(xmax - xmin, ymax - ymin) + 1;
    constexpr float mean[] = {.485f, .456f, .406f}, sd[] = {.229f, .224f, .225f};
    Vec out(grid * grid * 3 * patch * patch);
    for (int y = 0; y < side; y++)
        for (int x = 0; x < side; x++)
        {
            float sx = (xmin + xmax - edge) / 2.f + (x + .5f) * edge / side;
            float sy = (ymin + ymax - edge) / 2.f + (y + .5f) * edge / side;
            int ix = std::floor(sx), iy = std::floor(sy);
            float fx = sx - ix, fy = sy - iy, rgba[4] = {};
            for (int dy = 0; dy < 2; dy++)
                for (int dx = 0; dx < 2; dx++)
                {
                    int px = ix + dx, py = iy + dy;
                    if (px < 0 || px >= w || py < 0 || py >= h)
                        continue;
                    float weight = (dx ? fx : 1 - fx) * (dy ? fy : 1 - fy) / 255.f;
                    for (int c = 0; c < 4; c++)
                        rgba[c] += weight * pixels.get()[(py * w + px) * 4 + c];
                }
            int token = (y / patch) * grid + x / patch;
            for (int c = 0; c < 3; c++)
                out[((token * 3 + c) * patch + y % patch) * patch + x % patch] =
                    (rgba[c] * rgba[3] - mean[c]) / sd[c];
        }
    return out;
}
Vec norm(Weights &weights, const Vec &x, const std::string &name, float eps)
{
    auto in = matrix(x, channels), scale = matrix(weights.get(name + ".weight", {channels}), channels),
         bias = matrix(weights.get(name + ".bias", {channels}), channels);
    return values(runtime().layernormWB(&in, &scale, &bias, eps));
}
void rotate(Vec &x, int prefix, float theta)
{
    for (int i = 0; i < grid * grid; i++)
        for (int d = 0; d < headDim / 2; d++)
        {
            int axis = d / (headDim / 4), cell = axis == 0 ? i / grid : i % grid;
            float coord = 2 * (cell + .5f) / grid - 1;
            float angle =
                2 * std::numbers::pi_v<float> * coord * std::pow(theta, -float(d % (headDim / 4)) / (headDim / 4));
            float cs = std::cos(angle), sn = std::sin(angle);
            for (int h = 0; h < heads; h++)
            {
                float *pair = x.data() + (prefix + i) * channels + h * headDim + d;
                float a = pair[0], b = pair[headDim / 2];
                pair[0] = a * cs - b * sn;
                pair[headDim / 2] = a * sn + b * cs;
            }
        }
}
Vec attention(Vec q, Vec k, const Vec &v, int prefix, float theta)
{
    rotate(q, prefix, theta);
    rotate(k, prefix, theta);
    int n = prefix + grid * grid;
    Vec scores(n * n), out(n * channels);
    for (int off = 0; off < channels; off += headDim)
    {
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, n, n, headDim, 1 / std::sqrt(float(headDim)),
                    q.data() + off, channels, k.data() + off, channels, 0, scores.data(), n);
        auto s = matrix(scores, n);
        auto probs = values(runtime().softmax(&s, 1));
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, n, headDim, n, 1, probs.data(), n, v.data() + off,
                    channels, 0, out.data() + off, channels);
    }
    return out;
}
} // namespace
Vec imageContext(const std::string &modelDir, const std::string &imagePath)
{
    const std::filesystem::path dir(modelDir);
    std::ifstream in(dir / "config.json");
    if (!in)
        throw std::runtime_error("missing DINOv3 config.json");
    auto cfg = nlohmann::json::parse(in);
    if (cfg.at("model_type") != "dinov3_vit" || cfg.at("hidden_size") != channels ||
        cfg.at("num_hidden_layers") != 24 || cfg.at("num_attention_heads") != heads ||
        cfg.at("patch_size") != patch || cfg.value("use_gated_mlp", false) ||
        cfg.value("hidden_act", std::string("gelu")) != "gelu")
        throw std::runtime_error("expected DINOv3 ViT-L/16 GELU encoder");
    int regs = cfg.at("num_register_tokens"), intermediate = cfg.at("intermediate_size");
    if (regs != 4 || intermediate != 4096)
        throw std::runtime_error("unexpected DINOv3-L register or MLP dimensions");
    float eps = cfg.value("layer_norm_eps", 1e-5f), theta = cfg.value("rope_theta", 100.f);
    auto weightsPath = (dir / "model.safetensors").string();
    Weights weights(weightsPath.c_str(), "");
    auto image = patches(imagePath);
    int prefix = 1 + regs;
    Vec x((prefix + grid * grid) * channels);
    const auto &cls = weights.get("embeddings.cls_token", {1, 1, channels});
    const auto &reg = weights.get("embeddings.register_tokens", {1, regs, channels});
    std::copy(cls.begin(), cls.end(), x.begin());
    std::copy(reg.begin(), reg.end(), x.begin() + channels);
    const auto &conv = weights.get("embeddings.patch_embeddings.weight", {channels, 3, patch, patch});
    const auto &bias = weights.get("embeddings.patch_embeddings.bias", {channels});
    cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, grid * grid, channels, 3 * patch * patch, 1, image.data(),
                3 * patch * patch, conv.data(), 3 * patch * patch, 0, x.data() + prefix * channels, channels);
    for (size_t i = prefix * channels; i < x.size(); i++)
        x[i] += bias[i % channels];
    for (int block = 0; block < 24; block++)
    {
        auto p = "layer." + std::to_string(block) + ".";
        auto h = norm(weights, x, p + "norm1", eps);
        auto proj = [&](const char *name, const char *flag, bool fallback) {
            return weights.linear(h, channels, channels, p + "attention." + name, cfg.value(flag, fallback));
        };
        auto a = attention(proj("q_proj", "query_bias", true), proj("k_proj", "key_bias", false),
                           proj("v_proj", "value_bias", true), prefix, theta);
        auto y = weights.linear(a, channels, channels, p + "attention.o_proj", cfg.value("proj_bias", true));
        const auto &scale1 = weights.get(p + "layer_scale1.lambda1", {channels});
        for (size_t i = 0; i < x.size(); i++)
            x[i] += y[i] * scale1[i % channels];
        auto mlp = weights.linear(norm(weights, x, p + "norm2", eps), channels, intermediate, p + "mlp.up_proj",
                                  cfg.value("mlp_bias", true));
        for (float &f : mlp)
            f = .5f * f * (1 + std::erf(f / std::sqrt(2.f)));
        y = weights.linear(mlp, intermediate, channels, p + "mlp.down_proj", cfg.value("mlp_bias", true));
        const auto &scale2 = weights.get(p + "layer_scale2.lambda1", {channels});
        for (size_t i = 0; i < x.size(); i++)
            x[i] += y[i] * scale2[i % channels];
    }
    auto preNorm = matrix(x, channels);
    return values(runtime().layernorm(&preNorm, 1e-5f));
}
} // namespace jovox
