import subprocess
import sys

import pytest

from jobpulse_ml.proc import run_child
from jobpulse_ml.seeded import SeededRandom


def test_seeded_random_matches_stdlib_sequence():
    """已发布数字依赖固定种子序列：期望值取自改前 random.Random(seed) 的实际输出。"""
    xs = list(range(50))
    SeededRandom(42).shuffle(xs)
    assert xs[:10] == [25, 23, 19, 11, 4, 45, 26, 9, 29, 16]
    assert SeededRandom(7).sample(range(100), 10) == [41, 19, 50, 83, 6, 9, 68, 12, 46, 74]


def test_run_child_captures_stdout_and_raises_on_failure():
    assert run_child([sys.executable, "-c", "print('hi')"], capture=True) == "hi\n"
    assert run_child([sys.executable, "-c", "print('x')"]) == ""
    with pytest.raises(subprocess.CalledProcessError):
        run_child([sys.executable, "-c", "raise SystemExit(3)"])


def test_run_child_rejects_bad_command():
    with pytest.raises(ValueError, match="字符串列表"):
        run_child([])
    with pytest.raises(ValueError, match="字符串列表"):
        run_child([sys.executable, 1])
