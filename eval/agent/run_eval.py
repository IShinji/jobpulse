"""跑 Agent eval 并生成 eval/AGENT_EVAL.md。

用法（在 services/agent-py 下）：
  JOBPULSE_PG_DSN=... uv run python ../../eval/agent/run_eval.py [--update-baseline]
"""

import json
import os
import sys

import psycopg

from jobpulse_agent import evaluation as E


def main() -> int:
    with psycopg.connect(os.environ["JOBPULSE_PG_DSN"], autocommit=True) as conn:
        results, summary = E.run_all(conn)
    base_path = E.EVAL_DIR / "baseline.json"
    if "--update-baseline" in sys.argv:
        keep = {k: v for k, v in summary.items() if k != "avg_latency_ms"}
        base_path.write_text(json.dumps(keep, indent=2) + "\n")
    baseline = json.loads(base_path.read_text())
    (E.EVAL_DIR.parent / "AGENT_EVAL.md").write_text(E.report_markdown(results, summary, baseline))
    print(json.dumps(summary, ensure_ascii=False, indent=2))
    reg = E.regressions(summary, baseline)
    if reg:
        print("回归：", reg)
    return 1 if reg or not all(r.success for r in results) else 0


if __name__ == "__main__":
    raise SystemExit(main())
