"""金额桶化模块。"""
from __future__ import annotations

import math
from typing import Tuple

# 左闭右开边界：[0,100), [100,1000), [1000,10000), [10000,100000), [100000,+∞)
_BOUNDARIES = (100.0, 1_000.0, 10_000.0, 100_000.0)


def bucket_amount(net_amount: float) -> Tuple[int, float]:
    """
    返回 (bucket_id, net_amount_log)。
    bucket_id: 0-4 共5档，按绝对值分桶。
    net_amount_log: sign(net_amount) * log1p(abs(net_amount))。
    """
    abs_val = abs(net_amount)
    bucket_id = len(_BOUNDARIES)  # 默认最高档
    for i, boundary in enumerate(_BOUNDARIES):
        if abs_val < boundary:
            bucket_id = i
            break

    if net_amount == 0.0:
        log_val = 0.0
    else:
        sign = 1.0 if net_amount > 0 else -1.0
        log_val = sign * math.log1p(abs_val)

    return bucket_id, log_val
