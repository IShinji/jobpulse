#include <pybind11/numpy.h>
#include <pybind11/pybind11.h>
#include <pybind11/stl.h>

#include "simcore/simcore.hpp"

namespace py = pybind11;
using namespace simcore;
using F32 = py::array_t<float, py::array::c_style | py::array::forcecast>;
using U64 = py::array_t<uint64_t, py::array::c_style | py::array::forcecast>;

static Backend parse_backend(const std::string& s) {
  if (s == "auto") return Backend::Auto;
  if (s == "scalar") return Backend::Scalar;
  if (s == "neon") return Backend::Neon;
  throw std::invalid_argument("backend must be auto|scalar|neon");
}

PYBIND11_MODULE(_simcore, m) {
  m.doc() = "simcore: SimHash/MinHash 近重复检测与 SIMD top-k 检索";
  m.def("fnv1a64", &fnv1a64);
  m.def("shingle_hashes", &shingle_hashes, py::arg("text"), py::arg("ngram") = 3);
  m.def("simhash", [](const std::vector<uint64_t>& f) { return simhash(f); });
  m.def("simhash_text", &simhash_text, py::arg("text"), py::arg("ngram") = 3);
  m.def("simhash_texts", [](const std::vector<std::string>& texts, int ngram) {
    std::vector<uint64_t> out;
    {
      py::gil_scoped_release nogil;
      out.reserve(texts.size());
      for (auto& t : texts) out.push_back(simhash_text(t, ngram));
    }
    return out;
  }, py::arg("texts"), py::arg("ngram") = 3);
  m.def("hamming", &hamming);
  m.def("simhash_pairs", &simhash_pairs, py::arg("sigs"), py::arg("max_dist"),
        py::call_guard<py::gil_scoped_release>());
  m.def("minhash", &minhash, py::arg("features"), py::arg("num_perm") = 128);
  m.def("minhash_texts", [](const std::vector<std::string>& texts, int num_perm, int ngram) {
    py::gil_scoped_release nogil;
    std::vector<std::vector<uint64_t>> out;
    out.reserve(texts.size());
    for (auto& t : texts) out.push_back(minhash(shingle_hashes(t, ngram), num_perm));
    return out;
  }, py::arg("texts"), py::arg("num_perm") = 128, py::arg("ngram") = 3);
  m.def("minhash_jaccard", &minhash_jaccard);
  m.def("lsh_pairs", &lsh_pairs, py::arg("sigs"), py::arg("bands"), py::arg("rows"), py::arg("threshold"),
        py::call_guard<py::gil_scoped_release>());
  m.def("neon_available", &neon_available);
  m.def("dot_all", [](F32 data, F32 q, const std::string& backend) {
    if (data.ndim() != 2 || q.ndim() != 1 || q.shape(0) != data.shape(1))
      throw std::invalid_argument("data must be (n,d), q must be (d,)");
    size_t n = data.shape(0), d = data.shape(1);
    py::array_t<float> out(n);
    Backend b = parse_backend(backend);
    {
      py::gil_scoped_release nogil;
      dot_all(data.data(), n, d, q.data(), out.mutable_data(), b);
    }
    return out;
  }, py::arg("data"), py::arg("q"), py::arg("backend") = "auto");
  m.def("topk", [](F32 data, F32 q, size_t k, bool cosine, const std::string& backend) {
    if (data.ndim() != 2 || q.ndim() != 1 || q.shape(0) != data.shape(1))
      throw std::invalid_argument("data must be (n,d), q must be (d,)");
    size_t n = data.shape(0), d = data.shape(1);
    Backend b = parse_backend(backend);
    std::vector<Hit> hits;
    {
      py::gil_scoped_release nogil;
      hits = topk(data.data(), n, d, q.data(), k, cosine, b);
    }
    py::array_t<int64_t> idx(hits.size());
    py::array_t<float> sc(hits.size());
    for (size_t i = 0; i < hits.size(); ++i) {
      idx.mutable_at(i) = hits[i].index;
      sc.mutable_at(i) = hits[i].score;
    }
    return py::make_tuple(idx, sc);
  }, py::arg("data"), py::arg("q"), py::arg("k"), py::arg("cosine") = false, py::arg("backend") = "auto");
}
