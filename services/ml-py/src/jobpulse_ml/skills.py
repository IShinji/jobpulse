"""技能标签抽取：同义词词典 + 词边界规则（基线）。"""

from __future__ import annotations

import re

# 规范名 -> 别名（小写）。别名含非字母字符时按原样匹配，否则按词边界匹配。
SKILLS: dict[str, list[str]] = {
    "go": ["golang"],
    "python": ["python"],
    "java": ["java"],
    "javascript": ["javascript", "js"],
    "typescript": ["typescript", "ts"],
    "c++": ["c++", "cpp"],
    "rust": ["rust"],
    "kotlin": ["kotlin"],
    "swift": ["swift"],
    "objective-c": ["objective-c", "objc"],
    "scala": ["scala"],
    "c#": ["c#"],
    "react": ["react", "react.js", "reactjs"],
    "vue": ["vue", "vue.js"],
    "node.js": ["node.js", "nodejs", "node"],
    "kubernetes": ["kubernetes", "k8s"],
    "docker": ["docker"],
    "terraform": ["terraform"],
    "aws": ["aws"],
    "gcp": ["gcp"],
    "linux": ["linux"],
    "postgresql": ["postgresql", "postgres"],
    "mysql": ["mysql"],
    "redis": ["redis"],
    "kafka": ["kafka"],
    "spark": ["spark"],
    "flink": ["flink"],
    "hive": ["hive"],
    "sql": ["sql"],
    "pytorch": ["pytorch"],
    "tensorflow": ["tensorflow"],
    "llm": ["llm", "llms", "large language model"],
    "grpc": ["grpc"],
    "graphql": ["graphql"],
    "android": ["android"],
    "ios": ["ios"],
    "flutter": ["flutter"],
}

_PATS = {
    canon: re.compile(
        "|".join(rf"(?<![a-z0-9+#.]){re.escape(a)}(?![a-z0-9+#]|\.[a-z])" for a in aliases),
        re.IGNORECASE,
    )
    for canon, aliases in SKILLS.items()
}


# "go" 是常见英文词：只认大小写为 "Go" 的写法，且排除 go-to-market / go to market。
_GO = re.compile(r"(?<![A-Za-z0-9])Go(?![A-Za-z0-9+#]|[- ]to\b)")


def extract_skills(text: str) -> list[str]:
    found = {c for c, rx in _PATS.items() if rx.search(text)}
    if _GO.search(text):
        found.add("go")
    return sorted(found)
