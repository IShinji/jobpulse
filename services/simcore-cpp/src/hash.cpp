#include <cctype>

#include "simcore/simcore.hpp"

namespace simcore {

uint64_t fnv1a64(std::string_view s) {
  uint64_t h = 0xcbf29ce484222325ULL;
  for (unsigned char c : s) {
    h ^= c;
    h *= 0x100000001b3ULL;
  }
  return h;
}

uint64_t splitmix64(uint64_t x) {
  x += 0x9e3779b97f4a7c15ULL;
  x = (x ^ (x >> 30)) * 0xbf58476d1ce4e5b9ULL;
  x = (x ^ (x >> 27)) * 0x94d049bb133111ebULL;
  return x ^ (x >> 31);
}

std::vector<uint64_t> shingle_hashes(std::string_view text, int ngram) {
  std::vector<std::string> words;
  std::string cur;
  for (unsigned char c : text) {
    if (c >= 0x80 || std::isalnum(c)) {
      cur.push_back(static_cast<char>(c < 0x80 ? std::tolower(c) : c));
    } else if (!cur.empty()) {
      words.push_back(std::move(cur));
      cur.clear();
    }
  }
  if (!cur.empty()) words.push_back(std::move(cur));
  std::vector<uint64_t> out;
  if (words.empty()) return out;
  size_t n = ngram < 1 ? 1 : static_cast<size_t>(ngram);
  size_t count = words.size() >= n ? words.size() - n + 1 : 1;
  out.reserve(count);
  std::string buf;
  for (size_t i = 0; i < count; ++i) {
    buf.clear();
    for (size_t j = i; j < i + n && j < words.size(); ++j) {
      if (j > i) buf.push_back(' ');
      buf += words[j];
    }
    out.push_back(fnv1a64(buf));
  }
  return out;
}

}  // namespace simcore
