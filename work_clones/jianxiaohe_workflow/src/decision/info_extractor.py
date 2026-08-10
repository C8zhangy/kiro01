"""src/decision/info_extractor.py — 交易信息提炼（三级 fallback）"""
from __future__ import annotations

import logging
import re

logger = logging.getLogger(__name__)

# 匹配中文姓名（2-4 汉字）
_NAME_RE = re.compile(r"[\u4e00-\u9fa5]{2,4}")


def extract_info(
    top1_neighbor: object | None,
    current_counterparty_name: str | None,
    current_freetext: str,
    current_entity_hits: list[str],
) -> str | None:
    """
    根据 Top-1 邻居的 label_info 推断当前行应提取的交易信息。

    绝不照抄邻居值（FR-INFO-02）。邻居信息为空时返回 None。
    三级 fallback：
      1. 当前行 counterparty_name（非空时优先）
      2. 当前行 entity_hits 中第一个命中实体
      3. 从 current_freetext 中提取第一个中文姓名片段

    Args:
        top1_neighbor: CandidateSample 或 None。
        current_counterparty_name: 当前行对方名称。
        current_freetext: 当前行自由文本拼接。
        current_entity_hits: 当前行实体命中列表。

    Returns:
        提取到的交易信息字符串，或 None。
    """
    if top1_neighbor is None:
        return None

    neighbor_info: str | None = getattr(top1_neighbor, "label_info", None)
    if not neighbor_info:
        return None

    # 级别1：当前行 counterparty_name
    if current_counterparty_name and current_counterparty_name.strip():
        result = current_counterparty_name.strip()
        logger.debug("info_extractor fallback-1: counterparty_name=%s", result)
        return result

    # 级别2：entity_hits 第一个命中
    if current_entity_hits:
        result = current_entity_hits[0]
        logger.debug("info_extractor fallback-2: entity_hit=%s", result)
        return result

    # 级别3：从 freetext 提取第一个中文姓名片段
    match = _NAME_RE.search(current_freetext)
    if match:
        result = match.group()
        logger.debug("info_extractor fallback-3: freetext_name=%s", result)
        return result

    logger.debug("info_extractor: 无法从当前行提取信息，返回 None")
    return None
