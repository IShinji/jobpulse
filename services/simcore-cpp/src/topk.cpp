#include <algorithm>
#include <cmath>

#include "simcore/simcore.hpp"

#if defined(__ARM_NEON) && !defined(SIMCORE_FORCE_SCALAR)
#include <arm_neon.h>
#define SIMCORE_HAVE_NEON 1
#endif

namespace simcore {

bool neon_available() {
#ifdef SIMCORE_HAVE_NEON
  return true;  // AArch64 上 Advanced SIMD 是必备特性，无需运行时 CPUID 探测
#else
  return false;
#endif
}

const char* backend_name(Backend b) {
  switch (b) {
    case Backend::Scalar: return "scalar";
    case Backend::Neon: return "neon";
    default: return neon_available() ? "neon" : "scalar";
  }
}

// 标量基线：严格 IEEE 下编译器不会把浮点归约自动向量化（未开 -ffast-math），这里再显式禁止一次。
static float dot_scalar(const float* a, const float* b, size_t d) {
  float s = 0.f;
#if defined(__clang__)
#pragma clang loop vectorize(disable) interleave(disable)
#endif
  for (size_t i = 0; i < d; ++i) s += a[i] * b[i];
  return s;
}

#ifdef SIMCORE_HAVE_NEON
// 4 路独立累加器 × 4 lane：每轮 16 个 float，隐藏 FMA 延迟。
static float dot_neon(const float* a, const float* b, size_t d) {
  float32x4_t s0 = vdupq_n_f32(0), s1 = s0, s2 = s0, s3 = s0;
  size_t i = 0;
  for (; i + 16 <= d; i += 16) {
    s0 = vfmaq_f32(s0, vld1q_f32(a + i), vld1q_f32(b + i));
    s1 = vfmaq_f32(s1, vld1q_f32(a + i + 4), vld1q_f32(b + i + 4));
    s2 = vfmaq_f32(s2, vld1q_f32(a + i + 8), vld1q_f32(b + i + 8));
    s3 = vfmaq_f32(s3, vld1q_f32(a + i + 12), vld1q_f32(b + i + 12));
  }
  for (; i + 4 <= d; i += 4) s0 = vfmaq_f32(s0, vld1q_f32(a + i), vld1q_f32(b + i));
  float s = vaddvq_f32(vaddq_f32(vaddq_f32(s0, s1), vaddq_f32(s2, s3)));
  for (; i < d; ++i) s += a[i] * b[i];
  return s;
}
#endif

static Backend resolve(Backend b) {
  if (b == Backend::Auto) return neon_available() ? Backend::Neon : Backend::Scalar;
  if (b == Backend::Neon && !neon_available()) return Backend::Scalar;  // 无 NEON 时回退
  return b;
}

void dot_all(const float* data, size_t n, size_t d, const float* q, float* out, Backend b) {
  b = resolve(b);
#ifdef SIMCORE_HAVE_NEON
  if (b == Backend::Neon) {
    for (size_t i = 0; i < n; ++i) out[i] = dot_neon(data + i * d, q, d);
    return;
  }
#endif
  for (size_t i = 0; i < n; ++i) out[i] = dot_scalar(data + i * d, q, d);
}

std::vector<Hit> topk(const float* data, size_t n, size_t d, const float* q, size_t k, bool cosine, Backend b) {
  k = std::min(k, n);
  if (k == 0) return {};
  std::vector<float> scores(n);
  dot_all(data, n, d, q, scores.data(), b);
  if (cosine) {
    float qn2 = 0;
    dot_all(q, 1, d, q, &qn2, b);
    float qn = std::sqrt(qn2);
    for (size_t i = 0; i < n; ++i) {
      float xn = 0;
      dot_all(data + i * d, 1, d, data + i * d, &xn, b);
      float denom = std::sqrt(xn) * qn;
      scores[i] = denom > 0 ? scores[i] / denom : 0.f;
    }
  }
  std::vector<uint32_t> idx(n);
  for (uint32_t i = 0; i < n; ++i) idx[i] = i;
  auto better = [&](uint32_t x, uint32_t y) { return scores[x] > scores[y] || (scores[x] == scores[y] && x < y); };
  std::partial_sort(idx.begin(), idx.begin() + k, idx.end(), better);
  std::vector<Hit> out(k);
  for (size_t i = 0; i < k; ++i) out[i] = {idx[i], scores[idx[i]]};
  return out;
}

}  // namespace simcore
