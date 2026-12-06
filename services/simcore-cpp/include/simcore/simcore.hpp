// simcore：近重复检测（SimHash / MinHash+LSH）与向量 top-k 检索内核。
#pragma once
#include <cstddef>
#include <cstdint>
#include <string>
#include <string_view>
#include <utility>
#include <vector>

namespace simcore {

// ---- 文本 → 特征 ----
// 小写化 ASCII，按非字母数字切词（非 ASCII 字节视为词内字符），返回词 n-gram（shingle）的 64 位哈希。
std::vector<uint64_t> shingle_hashes(std::string_view text, int ngram = 3);
uint64_t fnv1a64(std::string_view s);
uint64_t splitmix64(uint64_t x);

// ---- SimHash（64 位）----
uint64_t simhash(const std::vector<uint64_t>& features);
uint64_t simhash_text(std::string_view text, int ngram = 3);
inline int hamming(uint64_t a, uint64_t b) { return __builtin_popcountll(a ^ b); }
// 返回所有汉明距离 <= max_dist 的 (i,j)（i<j）。按 4 段 16 位分桶（鸽巢原理，max_dist<=3 时无漏检），再精确校验。
std::vector<std::pair<uint32_t, uint32_t>> simhash_pairs(const std::vector<uint64_t>& sigs, int max_dist);

// ---- MinHash + LSH ----
std::vector<uint64_t> minhash(const std::vector<uint64_t>& features, int num_perm);
double minhash_jaccard(const std::vector<uint64_t>& a, const std::vector<uint64_t>& b);
// sigs：n 个签名，每个 num_perm 个值；bands*rows 必须等于 num_perm。返回估计 Jaccard >= threshold 的 (i,j)。
std::vector<std::pair<uint32_t, uint32_t>> lsh_pairs(const std::vector<std::vector<uint64_t>>& sigs,
                                                     int bands, int rows, double threshold);

// ---- 向量 top-k ----
enum class Backend { Auto = 0, Scalar = 1, Neon = 2 };
bool neon_available();
const char* backend_name(Backend b);
// data：n×d 行主序 float32；返回 n 个内积。
void dot_all(const float* data, size_t n, size_t d, const float* q, float* out, Backend b = Backend::Auto);
struct Hit {
  uint32_t index;
  float score;
};
// 内积 top-k（分数降序，同分按下标升序）。cosine=true 时按 ||x||·||q|| 归一化（零向量得 0）。
std::vector<Hit> topk(const float* data, size_t n, size_t d, const float* q, size_t k, bool cosine = false,
                      Backend b = Backend::Auto);

}  // namespace simcore
