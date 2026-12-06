// Google Benchmark：标量 vs NEON 的内积 top-k，以及 SimHash/MinHash 吞吐。
#include <benchmark/benchmark.h>

#include <random>

#include "simcore/simcore.hpp"

using namespace simcore;

static std::vector<float> rand_vec(size_t n, uint32_t seed) {
  std::mt19937 rng(seed);
  std::normal_distribution<float> nd;
  std::vector<float> v(n);
  for (auto& x : v) x = nd(rng);
  return v;
}

static void BM_Topk(benchmark::State& st, Backend b) {
  size_t n = st.range(0), d = st.range(1);
  auto data = rand_vec(n * d, 1), q = rand_vec(d, 2);
  for (auto _ : st) benchmark::DoNotOptimize(topk(data.data(), n, d, q.data(), 10, false, b));
  st.SetItemsProcessed(int64_t(st.iterations()) * n);
  st.SetBytesProcessed(int64_t(st.iterations()) * n * d * 4);
}
#define TOPK_ARGS ->Args({10000, 384})->Args({100000, 384})->Args({10000, 768})->Unit(benchmark::kMicrosecond)
BENCHMARK_CAPTURE(BM_Topk, scalar, Backend::Scalar) TOPK_ARGS;
BENCHMARK_CAPTURE(BM_Topk, neon, Backend::Neon) TOPK_ARGS;

static std::string fake_jd(std::mt19937& rng, int words) {
  static const char* vocab[] = {"engineer", "distributed", "systems", "python", "c++", "go", "kafka", "team",
                                "build", "scale", "data", "ml", "experience", "years", "design", "storage"};
  std::string s;
  for (int i = 0; i < words; ++i) {
    s += vocab[rng() % 16];
    s += ' ';
  }
  return s;
}

static void BM_SimhashText(benchmark::State& st) {
  std::mt19937 rng(3);
  auto t = fake_jd(rng, st.range(0));
  for (auto _ : st) benchmark::DoNotOptimize(simhash_text(t));
  st.SetBytesProcessed(int64_t(st.iterations()) * t.size());
}
BENCHMARK(BM_SimhashText)->Arg(400);

static void BM_MinhashText(benchmark::State& st) {
  std::mt19937 rng(4);
  auto t = fake_jd(rng, 400);
  for (auto _ : st) benchmark::DoNotOptimize(minhash(shingle_hashes(t), st.range(0)));
  st.SetBytesProcessed(int64_t(st.iterations()) * t.size());
}
BENCHMARK(BM_MinhashText)->Arg(128);

BENCHMARK_MAIN();
