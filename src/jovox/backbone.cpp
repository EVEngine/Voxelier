#include "backend.hpp"
#include <numbers>
namespace jovox
{
namespace
{
float coord(const Token &t, int axis)
{
    return (t.xyz[axis] + 0.5f) / (t.level ? 16 : 4);
}
Vec embed(Weights &w, const std::vector<Token> &tokens)
{
    int n = tokens.size();
    Vec features(n * 63), grand(n * 8 * width), child(n * width);
    auto tri = w.get("shared_tri_embed", {8, 3, width});
    auto base = w.get("base_embed", {width});
    auto levels = w.get("level_embed.weight", {2, width});
    for (int i = 0; i < n; i++)
    {
        const auto &t = tokens[i];
        for (int a = 0; a < 3; a++)
        {
            float u = coord(t, a);
            features[i * 63 + a] = u;
            for (int b = 0; b < 10; b++)
            {
                float angle = u * 2 * std::numbers::pi_v<float> * (1 << b);
                features[i * 63 + 3 + a * 10 + b] = std::sin(angle);
                features[i * 63 + 33 + a * 10 + b] = std::cos(angle);
            }
        }
        for (int j = 0; j < width; j++)
            child[i * width + j] = base[j] + levels[t.level * width + j];
        for (int s = 0; s < 8; s++)
        {
            int val = t.slots[s];
            const float *c = &tri[(s * 3 + (val == 256 ? 2 : int(val != 0))) * width];
            for (int j = 0; j < width; j++)
                child[i * width + j] += c[j];
            for (int b = 0; b < 8; b++)
            {
                auto g = &tri[(b * 3 + (val == 256 ? 2 : ((val >> b) & 1))) * width];
                auto dst = &grand[(i * 8 + s) * width];
                for (int j = 0; j < width; j++)
                    dst[j] += g[j];
            }
        }
    }
    auto x = mlp(w, features, 63, "point_embed.mlp");
    auto g = w.linear(grand, 8 * width, width, "grand_proj", false);
    for (size_t i = 0; i < x.size(); i++)
        x[i] += g[i] + child[i];
    return x;
}
Vec attention(Weights &w, Vec &h, const std::vector<Token> &tokens, const std::string &prefix)
{
    const int n = tokens.size(), dim = 128;
    auto fused = w.linear(h, width, 3 * width, prefix + "to_qkv");
    auto qscale = w.get(prefix + "q_rms_norm.gamma", {12, dim});
    auto kscale = w.get(prefix + "k_rms_norm.gamma", {12, dim});
    Vec q(n * width), k(q.size()), v(q.size()), scores(n * n), result(q.size());
    for (int i = 0; i < n; i++)
    {
        for (int j = 0; j < 3; j++)
            for (int head = 0; head < 12; head++)
            {
                float *dst = (j == 0 ? q : j == 1 ? k : v).data() + i * width + head * dim;
                const float *src = fused.data() + (i * 3 + j) * width + head * dim;
                if (j == 2)
                {
                    std::copy_n(src, dim, dst);
                    continue;
                }
                auto scale = (j == 0 ? qscale : kscale).data() + head * dim;
                float norm = 0;
                for (int d = 0; d < dim; d++)
                    norm += src[d] * src[d];
                float inv = std::sqrt(float(dim)) / std::max(std::sqrt(norm), 1e-12f);
                for (int d = 0; d < dim; d++)
                    dst[d] = src[d] * inv * scale[d];
                for (int pair = 0; pair < 63; pair++)
                {
                    float angle = 256 * coord(tokens[i], pair / 21) * std::pow(10000.f, -float(pair % 21) / 21);
                    float x = dst[2 * pair], y = dst[2 * pair + 1];
                    dst[2 * pair] = x * std::cos(angle) - y * std::sin(angle);
                    dst[2 * pair + 1] = x * std::sin(angle) + y * std::cos(angle);
                }
            }
    }

    for (int off = 0; off < width; off += dim)
    {
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, n, n, dim, 1 / std::sqrt(float(dim)), q.data() + off,
                    width, k.data() + off, width, 0, scores.data(), n);
        auto scoreTensor = matrix(scores, n);
        scores = values(runtime().softmax(&scoreTensor, 1));
        cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, n, dim, n, 1, scores.data(), n, v.data() + off,
                    width, 0, result.data() + off, width);
    }
    return w.linear(result, width, width, prefix + "to_out");
}
Vec crossAttention(Weights &w, const Vec &x, const std::string &p, Condition *context)
{
    if (!context)
    {
        // Identical zero context tokens have the same projected value for all queries.
        const auto &kv = w.get(p + "cross_attn.to_kv.bias", {2 * width});
        Vec value(kv.begin() + width, kv.end());
        auto result = w.linear(value, width, width, p + "cross_attn.to_out");
        Vec broadcast(x.size());
        for (size_t i = 0; i < x.size(); i += width)
            std::copy(result.begin(), result.end(), broadcast.begin() + i);
        return broadcast;
    }
    auto input = matrix(x, width);
    auto scale = matrix(w.get(p + "norm2.weight", {width}), width);
    auto bias = matrix(w.get(p + "norm2.bias", {width}), width);
    auto normalized = values(runtime().layernormWB(&input, &scale, &bias, 1e-6f));
    auto query = w.linear(normalized, width, width, p + "cross_attn.to_q");
    const int length = context->features.size() / 1024;
    auto &kv = context->projections[p];
    if (kv.empty())
        kv = w.linear(context->features, 1024, 2 * width, p + "cross_attn.to_kv");
    const auto &qs = w.get(p + "cross_attn.q_rms_norm.gamma", {12, 128});
    const auto &ks = w.get(p + "cross_attn.k_rms_norm.gamma", {12, 128});
    int n = x.size() / width;
    Tensor q(1, 12, n, 128), k(1, 12, length, 128), v(1, 12, length, 128);
    auto unit = [](const float *src, const float *gamma, float *dst) {
        float sum = 0;
        for (int j = 0; j < 128; j++)
            sum += src[j] * src[j];
        float inv = std::sqrt(128.f) / std::max(std::sqrt(sum), 1e-12f);
        for (int j = 0; j < 128; j++)
            dst[j] = src[j] * inv * gamma[j];
    };
    for (int head = 0; head < 12; head++)
    {
        int off = head * 128;
        for (int i = 0; i < n; i++)
            unit(query.data() + i * width + off, qs.data() + off, q.data() + (head * n + i) * 128);
        for (int i = 0; i < length; i++)
        {
            unit(kv.data() + 2 * i * width + off, ks.data() + off, k.data() + (head * length + i) * 128);
            std::copy_n(kv.data() + (2 * i + 1) * width + off, 128, v.data() + (head * length + i) * 128);
        }
    }
    Vec attended;
    if (length <= 2)
        attended = values(runtime().sdpa(&q, &k, &v, 1 / std::sqrt(128.f)));
    else
    {
        attended.resize(x.size());
        Tensor scores(n, length);
        for (int head = 0; head < 12; head++)
        {
            cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasTrans, n, length, 128, 1 / std::sqrt(128.f),
                        q.data() + head * n * 128, 128, k.data() + head * length * 128, 128, 0, scores.data(),
                        length);
            std::unique_ptr<Tensor> probabilities(runtime().softmax(&scores, 1));
            cblas_sgemm(CblasRowMajor, CblasNoTrans, CblasNoTrans, n, 128, length, 1, probabilities->data(),
                        length, v.data() + head * length * 128, 128, 0, attended.data() + head * n * 128, 128);
        }
    }
    Vec h(x.size());
    for (int i = 0; i < n; i++)
        for (int head = 0; head < 12; head++)
            std::copy_n(attended.data() + (head * n + i) * 128, 128, h.data() + i * width + head * 128);
    return w.linear(h, width, width, p + "cross_attn.to_out");
}

} // namespace
Vec fixedContext()
{
    Vec context(2 * 1024);
    for (int j = 0; j < 1024; j++)
    {
        context[j] = 0.001f * std::sin((j + 1) * 0.03125f);
        context[1024 + j] = 0.001f * std::cos((j + 1) * 0.0625f);
    }
    return context;
}
Vec forward(Weights &w, const std::vector<Token> &tokens, std::array<float, 2> ratios, Condition *context)
{
    auto x = embed(w, tokens);
    Vec time(width);
    for (int l = 0; l < 2; l++)
    {
        Vec f(256);
        for (int j = 0; j < 128; j++)
        {
            float a = 1000 * ratios[l] * std::pow(10000.f, -float(j) / 128);
            f[j] = std::cos(a);
            f[128 + j] = std::sin(a);
        }
        auto t = mlp(w, f, 256, "t_embedder.r" + std::to_string(l) + ".mlp");
        for (int j = 0; j < width; j++)
            time[j] += t[j];
    }
    activate(time, OpType::Silu);
    for (int block = 0; block < 30; block++)
    {
        std::string p = "blocks." + std::to_string(block) + ".";
        auto mod = w.linear(time, width, 6 * width, p + "adaLN_modulation.1");
        Vec h(x.size());
        auto normalize = [&](int offset) {
            auto input = matrix(x, width);
            h = values(runtime().layernorm(&input, 1e-6f));
            for (size_t i = 0; i < h.size(); i++)
            {
                int j = i % width;
                h[i] = h[i] * (1 + mod[offset + width + j]) + mod[offset + j];
            }
        };
        normalize(0);
        h = attention(w, h, tokens, p + "self_attn.");
        for (size_t i = 0; i < x.size(); i++)
            x[i] += h[i] * mod[2 * width + i % width];
        auto cross = crossAttention(w, x, p, context);
        for (size_t i = 0; i < x.size(); i++)
            x[i] += cross[i];
        normalize(3 * width);
        auto inner = w.linear(h, width, 4 * width, p + "mlp.mlp.0");
        activate(inner, OpType::Gelu);
        h = w.linear(inner, 4 * width, width, p + "mlp.mlp.2");
        for (size_t i = 0; i < x.size(); i++)
            x[i] += h[i] * mod[5 * width + i % width];
    }
    auto input = matrix(x, width);
    auto norm = values(runtime().layernorm(&input, 1e-5f));
    return w.linear(norm, width, 2048, "out_layer");
}
} // namespace jovox
