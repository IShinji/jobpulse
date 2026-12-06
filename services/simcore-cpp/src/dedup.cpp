#include <algorithm>
#include <limits>
#include <stdexcept>
#include <unordered_map>

#include "simcore/simcore.hpp"

namespace simcore {

uint64_t simhash(const std::vector<uint64_t>& features) {
  if (features.empty()) return 0;
  int32_t acc[64] = {0};
  for (uint64_t f : features)
    for (int b = 0; b < 64; ++b) acc[b] += ((f >> b) & 1) ? 1 : -1;
  uint64_t out = 0;
  for (int b = 0; b < 64; ++b)
    if (acc[b] > 0) out |= (1ULL << b);
  return out;
}

uint64_t simhash_text(std::string_view text, int ngram) { return simhash(shingle_hashes(text, ngram)); }

using Pairs = std::vector<std::pair<uint32_t, uint32_t>>;

static void sort_unique(Pairs& p) {
  std::sort(p.begin(), p.end());
  p.erase(std::unique(p.begin(), p.end()), p.end());
}

Pairs simhash_pairs(const std::vector<uint64_t>& sigs, int max_dist) {
  if (max_dist < 0 || max_dist > 3) throw std::invalid_argument("max_dist must be in [0,3]");
  Pairs out;
  // 4 段 × 16 位：距离 <= 3 的两签名至少有一段完全相同。
  for (int band = 0; band < 4; ++band) {
    std::unordered_map<uint16_t, std::vector<uint32_t>> buckets;
    for (uint32_t i = 0; i < sigs.size(); ++i) buckets[uint16_t(sigs[i] >> (band * 16))].push_back(i);
    for (auto& [key, ids] : buckets)
      for (size_t a = 0; a < ids.size(); ++a)
        for (size_t b = a + 1; b < ids.size(); ++b)
          if (hamming(sigs[ids[a]], sigs[ids[b]]) <= max_dist) out.push_back({ids[a], ids[b]});
  }
  sort_unique(out);
  return out;
}

std::vector<uint64_t> minhash(const std::vector<uint64_t>& features, int num_perm) {
  if (num_perm <= 0) throw std::invalid_argument("num_perm must be > 0");
  std::vector<uint64_t> sig(num_perm, std::numeric_limits<uint64_t>::max());
  for (uint64_t f : features)
    for (int i = 0; i < num_perm; ++i) {
      uint64_t h = splitmix64(f ^ splitmix64(uint64_t(i) + 1));
      if (h < sig[i]) sig[i] = h;
    }
  return sig;
}

double minhash_jaccard(const std::vector<uint64_t>& a, const std::vector<uint64_t>& b) {
  if (a.size() != b.size() || a.empty()) throw std::invalid_argument("signature length mismatch");
  size_t eq = 0;
  for (size_t i = 0; i < a.size(); ++i) eq += a[i] == b[i];
  return double(eq) / double(a.size());
}

Pairs lsh_pairs(const std::vector<std::vector<uint64_t>>& sigs, int bands, int rows, double threshold) {
  if (bands <= 0 || rows <= 0) throw std::invalid_argument("bands/rows must be > 0");
  size_t np = size_t(bands) * size_t(rows);
  for (auto& s : sigs)
    if (s.size() != np) throw std::invalid_argument("bands*rows must equal signature length");
  Pairs cand;
  for (int b = 0; b < bands; ++b) {
    std::unordered_map<uint64_t, std::vector<uint32_t>> buckets;
    for (uint32_t i = 0; i < sigs.size(); ++i) {
      uint64_t h = 0x84222325ULL + uint64_t(b);
      for (int r = 0; r < rows; ++r) h = splitmix64(h ^ sigs[i][size_t(b) * rows + r]);
      buckets[h].push_back(i);
    }
    for (auto& [key, ids] : buckets)
      for (size_t x = 0; x < ids.size(); ++x)
        for (size_t y = x + 1; y < ids.size(); ++y) cand.push_back({ids[x], ids[y]});
  }
  sort_unique(cand);
  Pairs out;
  for (auto [i, j] : cand)
    if (minhash_jaccard(sigs[i], sigs[j]) >= threshold) out.push_back({i, j});
  return out;
}

}  // namespace simcore
