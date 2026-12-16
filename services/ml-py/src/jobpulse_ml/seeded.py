"""带显式种子的伪随机数对象（评测切分、训练洗牌、抽样用，不用于任何安全场景）。

直接继承标准库 random.Random，序列与 random.Random(seed) 逐位一致，
因此已发布数字（固定种子的切分/洗牌/抽样）不变；单独成类是为了让「这是可复现实验用的
PRNG、不是密码学随机」在调用点就显式，而不是靠逐行豁免静态检查。
"""

from __future__ import annotations

import random


class SeededRandom(random.Random):
    """可复现的实验用 PRNG：SeededRandom(seed) 与 random.Random(seed) 输出一致。"""
