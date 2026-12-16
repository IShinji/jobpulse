import importlib.util

# 没装 compare 依赖组（langgraph）时整个目录不收集，避免默认 uv run pytest 因导入失败而红。
collect_ignore_glob = [] if importlib.util.find_spec("langgraph") else ["test_*.py"]
