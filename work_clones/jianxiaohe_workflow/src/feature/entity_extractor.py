"""基于 pyahocorasick 的实体抽取模块。"""
from __future__ import annotations

import logging
import sqlite3
from typing import List

import ahocorasick

logger = logging.getLogger(__name__)


class EntityExtractor:
    """基于 pyahocorasick 的实体抽取器。"""

    def __init__(self, conn: sqlite3.Connection) -> None:
        """从 samples 表构建 Aho-Corasick 自动机；无样本时自动机为空。"""
        self._automaton: ahocorasick.Automaton = ahocorasick.Automaton()
        self._load(conn)

    def _load(self, conn: sqlite3.Connection) -> None:
        """从数据库加载词典并构建自动机。"""
        rows = conn.execute(
            "SELECT label_type, label_info FROM samples "
            "WHERE label_info IS NOT NULL AND label_info != ''"
        ).fetchall()
        for label_type, label_info in rows:
            key = label_info.strip()
            if key and key not in self._automaton:
                self._automaton.add_word(key, (label_type, key))
        if len(self._automaton) > 0:
            self._automaton.make_automaton()
        logger.debug("EntityExtractor 加载词条数：%d", len(self._automaton))

    def rebuild(self, conn: sqlite3.Connection) -> None:
        """重新加载词典（样本更新后调用）。"""
        self._automaton = ahocorasick.Automaton()
        self._load(conn)

    def extract(self, text: str) -> List[str]:
        """返回 text 中命中的实体标签列表；词典为空时返回 []。"""
        if len(self._automaton) == 0:
            return []
        return [val[1] for _, val in self._automaton.iter(text)]
