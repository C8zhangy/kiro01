"""本方姓名提取与户类判定模块。"""
from __future__ import annotations

import logging
import os
import re
from enum import Enum
from typing import Optional

logger = logging.getLogger(__name__)

# 对公关键词（银行不在此列，银行是机构非客户）
_CORPORATE_PATTERN = re.compile(
    r"公司|有限|集团|企业|工厂|商行|合伙|事务所|协会|基金|中心|学校|医院|机构|银行"
)
# 2-4 个汉字的个人姓名
_PERSONAL_PATTERN = re.compile(r"^[\u4e00-\u9fff]{2,4}$")


class SubjectKind(Enum):
    PERSONAL = "personal"
    CORPORATE = "corporate"
    UNKNOWN = "unknown"


def extract_subject_name(
    name_cell: Optional[str],
    filename: Optional[str],
) -> Optional[str]:
    """从姓名列或文件名提取本方姓名。优先级：name_cell > filename前缀。

    Args:
        name_cell: 姓名列单元格值，优先使用。
        filename: 文件路径或文件名，格式 "姓名_银行.xlsx"，次优先。

    Returns:
        提取到的姓名字符串，或 None。
    """
    if name_cell and name_cell.strip():
        return name_cell.strip()
    if filename:
        base = os.path.basename(filename)
        stem = os.path.splitext(base)[0]
        parts = re.split(r"[_\-\s]", stem)
        candidate = parts[0].strip() if parts else ""
        # 必须含中文才视为有效姓名
        if candidate and re.search(r"[\u4e00-\u9fff]", candidate):
            return candidate
    return None


def detect_subject_kind(name: Optional[str]) -> SubjectKind:
    """判定户类。2-4字中文→personal；含公司/有限/集团等→corporate；否则unknown。

    Args:
        name: 本方姓名字符串。

    Returns:
        SubjectKind 枚举值。
    """
    if not name or not name.strip():
        logger.debug("detect_subject_kind: 空名称，返回 UNKNOWN")
        return SubjectKind.UNKNOWN
    name = name.strip()
    if _CORPORATE_PATTERN.search(name):
        return SubjectKind.CORPORATE
    if _PERSONAL_PATTERN.match(name):
        return SubjectKind.PERSONAL
    logger.debug("detect_subject_kind: 无法判定户类，name=%s", name)
    return SubjectKind.UNKNOWN
