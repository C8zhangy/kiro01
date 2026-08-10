"""单元格类型推断模块。"""
from __future__ import annotations

import re
from enum import Enum
from typing import Any


class CellType(Enum):
    AMOUNT = "amount"
    DATE = "date"
    CARD_NO = "card_no"
    ACCOUNT_NO = "account_no"
    SERIAL_NO = "serial_no"
    NAME_PERSON = "name_person"
    NAME_ORG = "name_org"
    FREETEXT = "freetext"
    SEQUENCE = "sequence"
    EMPTY = "empty"


_RE_DATE_DASH_SLASH = re.compile(r"^\d{4}[-/]\d{1,2}[-/]\d{1,2}$")
_RE_DATE_COMPACT = re.compile(r"^\d{8}$")
_RE_CARD_NO = re.compile(r"^\d{19}$")
_RE_ACCOUNT_NO_DASH = re.compile(r"^\d[\d\-]{8,28}\d$")
_RE_ACCOUNT_NO_PLAIN = re.compile(r"^\d{10,18}$")
_RE_SEQUENCE = re.compile(r"^\d{1,6}$")
_RE_AMOUNT = re.compile(r"^-?[\d,]+(\.\d+)?$")
_RE_SERIAL_NO = re.compile(r"^[A-Za-z0-9]{8,30}$")
_ORG_KEYWORDS = ("公司", "集团", "有限", "银行", "基金", "中心", "机构", "协会", "学校", "医院")
_RE_NAME_PERSON = re.compile(r"^[\u4e00-\u9fa5]{2,4}$")


def probe_cell_type(value: Any) -> CellType:
    """推断单个单元格值的类型。None/空白→EMPTY。"""
    if value is None:
        return CellType.EMPTY
    text = str(value).strip()
    if not text:
        return CellType.EMPTY

    # 日期（优先于纯数字判断）
    if _RE_DATE_DASH_SLASH.match(text) or _RE_DATE_COMPACT.match(text):
        return CellType.DATE

    # 19位纯数字 → 银行卡号（优先于 AMOUNT）
    if _RE_CARD_NO.match(text):
        return CellType.CARD_NO

    # 含横线的数字串 → 账号
    if _RE_ACCOUNT_NO_DASH.match(text) and "-" in text:
        return CellType.ACCOUNT_NO

    # 10-18位纯数字 → 账号（优先于 AMOUNT）
    if _RE_ACCOUNT_NO_PLAIN.match(text):
        return CellType.ACCOUNT_NO

    # 序号（1-6位短纯数字，优先于 AMOUNT）
    if _RE_SEQUENCE.match(text):
        return CellType.SEQUENCE

    # 金额：含千分符或小数的数字串
    if _RE_AMOUNT.match(text):
        return CellType.AMOUNT

    # 纯英数混合短串 → 流水号
    if _RE_SERIAL_NO.match(text):
        return CellType.SERIAL_NO

    # 机构名
    if any(kw in text for kw in _ORG_KEYWORDS):
        return CellType.NAME_ORG

    # 2-4字中文 → 人名
    if _RE_NAME_PERSON.match(text):
        return CellType.NAME_PERSON

    return CellType.FREETEXT
