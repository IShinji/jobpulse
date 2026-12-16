"""编码器配置：JOBPULSE_EMBED_MODEL 切换基座 / 微调目录，JOBPULSE_SEARCH_MODE 切换检索模式。

不加载真实权重：loader 注入假的构造函数，只断言传进去的参数。
"""

import pytest

from jobpulse_agent import mcp_server, retrieval


def _loader(calls):
    def make(model, name=None):
        calls.append((model, name))
        return {"model": model, "name": name}

    return make


def test_default_is_base_e5():
    calls = []
    retrieval.embedder_from_env({}, loader=_loader(calls))
    assert calls == [(retrieval.DEFAULT_MODEL, None)]


def test_hf_id_passes_through():
    calls = []
    retrieval.embedder_from_env({"JOBPULSE_EMBED_MODEL": "org/other"}, loader=_loader(calls))
    assert calls == [("org/other", None)]


def test_local_finetuned_dir(tmp_path):
    d = tmp_path / "e5-ft-seed0"
    d.mkdir()
    (d / "config.json").write_text("{}")
    calls = []
    retrieval.embedder_from_env({"JOBPULSE_EMBED_MODEL": str(d)}, loader=_loader(calls))
    # 入库的 model 名不带本机绝对路径
    assert calls == [(str(d.resolve()), "local:e5-ft-seed0")]


def test_missing_dir_errors_clearly(tmp_path):
    with pytest.raises(FileNotFoundError, match="JOBPULSE_EMBED_MODEL"):
        retrieval.embedder_from_env(
            {"JOBPULSE_EMBED_MODEL": str(tmp_path / "nope")}, loader=_loader([])
        )


def test_dir_without_config_errors(tmp_path):
    with pytest.raises(FileNotFoundError, match=r"config\.json"):
        retrieval.embedder_from_env({"JOBPULSE_EMBED_MODEL": str(tmp_path)}, loader=_loader([]))


def test_search_mode_default_keyword_needs_no_embedder():
    calls = []
    assert mcp_server.search_config({}, loader=_loader(calls)) == ("keyword", None)
    assert calls == []


def test_search_mode_vector_builds_embedder():
    calls = []
    mode, emb = mcp_server.search_config({"JOBPULSE_SEARCH_MODE": "hybrid"}, loader=_loader(calls))
    assert mode == "hybrid" and emb["model"] == retrieval.DEFAULT_MODEL


def test_search_mode_invalid():
    with pytest.raises(ValueError, match="JOBPULSE_SEARCH_MODE"):
        mcp_server.search_config({"JOBPULSE_SEARCH_MODE": "magic"}, loader=_loader([]))
