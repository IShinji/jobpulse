#!/usr/bin/env python3
"""dev-baseline: 吞异常守卫（棘轮）。

事故：增量重算出任何问题都「回退到慢路径」，except 里没有任何输出，线上连续失败、页面照常显示，
几天后才靠监控发现（Issue「发送者汇总增量失败被静默吞掉」）。静默回退 = 看不见的故障。

规则：`except`（裸 except / Exception / BaseException）的处理块里必须出现以下之一，否则算「静默吞」：
  - raise；
  - 对日志的调用：名字（函数名或属性名）在 LOG_NAMES 里（print、logging 的 exception/error/warning/…、traceback.print_exc 等）；
  - except 行（或其上一行）带注释 `silent-ok: <理由>`（理由必填，评审看得到）。
只抓宽泛捕获；`except OSError: pass` 这类窄捕获不算。

棘轮：存量写进基线 JSON（每个文件的静默吞个数），只准减不准增；某文件超过基线、或基线里没有的新文件出现静默吞，退出 1。
个数低于基线时退出 0 并提示调低（--update 重写基线）。

用法：silent-except-guard.py [--root DIR] [--baseline FILE] [--update] [--exclude GLOB]... <目录或文件>...
退出码：0 通过，1 有新增静默吞，2 用法/解析错误（语法错的文件算 2，不静默跳过）。
"""

import argparse
import ast
import fnmatch
import json
import sys
from pathlib import Path

LOG_NAMES = {
    "print",
    "exception",
    "error",
    "warning",
    "warn",
    "critical",
    "fatal",
    "log",
    "info",
    "debug",
    "print_exc",
    "print_exception",
    "format_exc",
    "say",
    "emit",
    "report",
    "capture_exception",
}
BROAD = {"Exception", "BaseException"}


def _broad(h):
    t = h.type
    if t is None:
        return True
    names = t.elts if isinstance(t, ast.Tuple) else [t]
    return any(
        (isinstance(n, ast.Name) and n.id in BROAD)
        or (isinstance(n, ast.Attribute) and n.attr in BROAD)
        for n in names
    )


def _call_name(c):
    f = c.func
    return f.id if isinstance(f, ast.Name) else f.attr if isinstance(f, ast.Attribute) else None


def _loud(h):
    for n in ast.walk(ast.Module(body=h.body, type_ignores=[])):
        if isinstance(n, ast.Raise):
            return True
        if isinstance(n, ast.Call) and _call_name(n) in LOG_NAMES:
            return True
    return False


def _marked(lines, h):
    for ln in (h.lineno, h.lineno - 1):
        if 1 <= ln <= len(lines):
            s = lines[ln - 1]
            if "silent-ok:" in s and s.split("silent-ok:", 1)[1].strip():
                return True
    return False


def scan_file(p):
    src = p.read_text(encoding="utf-8")
    tree = ast.parse(src, filename=str(p))
    lines = src.splitlines()
    return [
        h.lineno
        for n in ast.walk(tree)
        if isinstance(n, ast.Try)
        for h in n.handlers
        if _broad(h) and not _loud(h) and not _marked(lines, h)
    ]


def files(targets, root, excludes):
    out = []
    for t in targets:
        p = (root / t) if not Path(t).is_absolute() else Path(t)
        for f in [p] if p.is_file() else sorted(p.rglob("*.py")):
            rel = f.relative_to(root).as_posix()
            if not any(fnmatch.fnmatch(rel, e) for e in excludes):
                out.append((rel, f))
    return out


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("targets", nargs="+")
    ap.add_argument("--root", default=".")
    ap.add_argument("--baseline", default="scripts/guards/silent-except-baseline.json")
    ap.add_argument("--update", action="store_true")
    ap.add_argument("--exclude", action="append", default=[])
    a = ap.parse_args(argv)
    root = Path(a.root).resolve()
    cur = {}
    try:
        for rel, f in files(a.targets, root, a.exclude):
            hits = scan_file(f)
            if hits:
                cur[rel] = hits
    except (SyntaxError, OSError, UnicodeDecodeError) as e:
        print(f"解析失败（不静默跳过）：{e}", file=sys.stderr)
        return 2
    bp = root / a.baseline
    if a.update:
        bp.parent.mkdir(parents=True, exist_ok=True)
        bp.write_text(
            json.dumps(
                {k: len(v) for k, v in sorted(cur.items())},
                ensure_ascii=False,
                indent=1,
            )
            + "\n",
            encoding="utf-8",
        )
        print(f"基线已写入 {bp}：{sum(len(v) for v in cur.values())} 处，{len(cur)} 个文件")
        return 0
    base = json.loads(bp.read_text(encoding="utf-8")) if bp.exists() else {}
    bad = 0
    for rel, hits in sorted(cur.items()):
        if len(hits) > base.get(rel, 0):
            bad += 1
            print(
                f"{rel}: 静默吞异常 {len(hits)} 处 > 基线 {base.get(rel, 0)}（行 {', '.join(map(str, hits))}）。"
                "except 里要 raise 或打日志/堆栈；确属正常可忽略的，在 except 行写注释 `silent-ok: 理由`。"
            )
    lower = [rel for rel, n in base.items() if len(cur.get(rel, [])) < n]
    if lower and not bad:
        print(
            f"提示：{len(lower)} 个文件的静默吞已减少，用 --update 调低基线（棘轮只准减）：{', '.join(lower[:5])}"
        )
    return 1 if bad else 0


if __name__ == "__main__":
    sys.exit(main())
