#include <gtest/gtest.h>

#include <algorithm>
#include <cmath>
#include <random>
#include <set>

#include "simcore/simcore.hpp"

using namespace simcore;

TEST(Hash, Fnv1aKnownVectors) {
  EXPECT_EQ(fnv1a64(""), 0xcbf29ce484222325ULL);
  EXPECT_EQ(fnv1a64("a"), 0xaf63dc4c8601ec8cULL);
}

TEST(Shingle, NormalizesCaseAndPunctuation) {
  EXPECT_EQ(shingle_hashes("Hello, World foo", 2), shingle_hashes("hello world   FOO!", 2));
  EXPECT_EQ(shingle_hashes("a b c d", 3).size(), 2u);
  EXPECT_EQ(shingle_hashes("a b", 3).size(), 1u);  // 不足 n 个词时整段算一个 shingle
  EXPECT_TRUE(shingle_hashes("  ,, ", 3).empty());
}

TEST(SimHash, IdenticalAndNearAndFar) {
  std::string a = "we are hiring a senior software engineer to build distributed storage systems in c++ and go";
  std::string b = a + " remote";
  std::string c = "pastry chef wanted for a busy downtown bakery making croissants and bread every morning";
  EXPECT_EQ(simhash_text(a), simhash_text(a));
  EXPECT_LT(hamming(simhash_text(a), simhash_text(b)), hamming(simhash_text(a), simhash_text(c)));
  EXPECT_EQ(simhash({}), 0u);
}

TEST(SimHash, PairsMatchBruteForce) {
  std::mt19937_64 rng(7);
  std::vector<uint64_t> sigs;
  for (int i = 0; i < 300; ++i) {
    uint64_t base = rng();
    sigs.push_back(base);
    if (i % 3 == 0) sigs.push_back(base ^ (1ULL << (rng() % 64)) ^ (1ULL << (rng() % 64)));
  }
  for (int md : {0, 1, 2, 3}) {
    std::set<std::pair<uint32_t, uint32_t>> want;
    for (uint32_t i = 0; i < sigs.size(); ++i)
      for (uint32_t j = i + 1; j < sigs.size(); ++j)
        if (hamming(sigs[i], sigs[j]) <= md) want.insert({i, j});
    auto got = simhash_pairs(sigs, md);
    EXPECT_EQ(std::set(got.begin(), got.end()), want) << "max_dist=" << md;
    EXPECT_EQ(got.size(), want.size());
  }
}

TEST(MinHash, JaccardEstimate) {
  std::vector<uint64_t> a, b;
  for (uint64_t i = 0; i < 1000; ++i) a.push_back(splitmix64(i));
  for (uint64_t i = 500; i < 1500; ++i) b.push_back(splitmix64(i));  // 真 Jaccard = 500/1500
  double est = minhash_jaccard(minhash(a, 256), minhash(b, 256));
  EXPECT_NEAR(est, 1.0 / 3.0, 0.08);
  EXPECT_DOUBLE_EQ(minhash_jaccard(minhash(a, 64), minhash(a, 64)), 1.0);
}

TEST(MinHash, LshFindsNearDuplicates) {
  std::vector<std::vector<uint64_t>> sigs;
  for (uint64_t doc = 0; doc < 50; ++doc) {
    std::vector<uint64_t> f;
    for (uint64_t i = 0; i < 200; ++i) f.push_back(splitmix64(doc * 100000 + i));
    sigs.push_back(minhash(f, 128));
    if (doc < 10) {  // 每个前 10 篇各配一个 95% 重叠的副本
      f.resize(190);
      for (uint64_t i = 0; i < 10; ++i) f.push_back(splitmix64(999999999 + doc * 100 + i));
      sigs.push_back(minhash(f, 128));
    }
  }
  auto pairs = lsh_pairs(sigs, 32, 4, 0.7);
  EXPECT_EQ(pairs.size(), 10u);
  for (auto [i, j] : pairs) EXPECT_EQ(j, i + 1);
  EXPECT_THROW(lsh_pairs(sigs, 10, 10, 0.5), std::invalid_argument);
}

static std::vector<float> rand_vec(size_t n, uint32_t seed) {
  std::mt19937 rng(seed);
  std::normal_distribution<float> nd;
  std::vector<float> v(n);
  for (auto& x : v) x = nd(rng);
  return v;
}

class DotBackends : public ::testing::TestWithParam<Backend> {};

TEST_P(DotBackends, MatchesDoubleReference) {
  if (GetParam() == Backend::Neon && !neon_available()) GTEST_SKIP() << "no NEON";
  for (size_t d : {1, 3, 15, 16, 17, 64, 384, 1000}) {
    size_t n = 37;
    auto data = rand_vec(n * d, 1 + d), q = rand_vec(d, 2 + d);
    std::vector<float> out(n);
    dot_all(data.data(), n, d, q.data(), out.data(), GetParam());
    for (size_t i = 0; i < n; ++i) {
      double ref = 0;
      for (size_t j = 0; j < d; ++j) ref += double(data[i * d + j]) * q[j];
      EXPECT_NEAR(out[i], ref, 1e-4 * std::sqrt(double(d)) + 1e-5) << "d=" << d << " i=" << i;
    }
  }
}

TEST_P(DotBackends, TopkOrderAndCosine) {
  if (GetParam() == Backend::Neon && !neon_available()) GTEST_SKIP() << "no NEON";
  size_t n = 500, d = 384;
  auto data = rand_vec(n * d, 11), q = rand_vec(d, 12);
  for (size_t j = 0; j < d; ++j) data[42 * d + j] = 0.f;  // 零向量
  auto hits = topk(data.data(), n, d, q.data(), 10, false, GetParam());
  ASSERT_EQ(hits.size(), 10u);
  for (size_t i = 1; i < hits.size(); ++i) EXPECT_GE(hits[i - 1].score, hits[i].score);
  // 放大某一行：内积变大，但余弦不变
  for (size_t j = 0; j < d; ++j) data[7 * d + j] = q[j] * 0.5f;
  EXPECT_EQ(topk(data.data(), n, d, q.data(), 1, true, GetParam())[0].index, 7u);
  EXPECT_NEAR(topk(data.data(), n, d, q.data(), 1, true, GetParam())[0].score, 1.0f, 1e-5);
  EXPECT_EQ(topk(data.data(), n, d, q.data(), 1000, false, GetParam()).size(), n);
  EXPECT_TRUE(topk(data.data(), n, d, q.data(), 0, false, GetParam()).empty());
}

INSTANTIATE_TEST_SUITE_P(All, DotBackends, ::testing::Values(Backend::Auto, Backend::Scalar, Backend::Neon));

TEST(Backend, NeonOnArm64) {
#if defined(__aarch64__) && !defined(SIMCORE_FORCE_SCALAR)
  EXPECT_TRUE(neon_available());
#else
  EXPECT_FALSE(neon_available());
#endif
  EXPECT_STREQ(backend_name(Backend::Scalar), "scalar");
}
