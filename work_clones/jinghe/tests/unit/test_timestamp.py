import re
import time
from datetime import datetime

import pytest

from src.utils.timestamp import (
    TS_FORMAT,
    TS_FORMAT_FILENAME,
    filename_stamp,
    from_epoch,
    now_str,
    parse_str,
)


def test_constants() -> None:
    assert TS_FORMAT == "%Y-%m-%d %H:%M:%S"
    assert TS_FORMAT_FILENAME == "%Y%m%d_%H%M%S"


def test_now_str_format() -> None:
    s = now_str()

    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s)


def test_now_str_changes_after_one_second() -> None:
    first = now_str()
    time.sleep(1.1)

    assert now_str() != first


def test_from_epoch_known() -> None:
    s = from_epoch(1715691600)

    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s)


def test_from_epoch_zero_format() -> None:
    s = from_epoch(0)

    assert re.match(r"^\d{4}-\d{2}-\d{2} \d{2}:\d{2}:\d{2}$", s)


def test_from_epoch_negative() -> None:
    with pytest.raises(ValueError, match="时间戳不能为负数"):
        from_epoch(-1)


def test_filename_stamp_format() -> None:
    s = filename_stamp()

    assert re.match(r"^\d{8}_\d{6}$", s)


def test_parse_returns_datetime() -> None:
    assert isinstance(parse_str(now_str()), datetime)


def test_roundtrip() -> None:
    s = now_str()
    dt = parse_str(s)

    assert dt.strftime(TS_FORMAT) == s


def test_parse_bad_input() -> None:
    with pytest.raises(ValueError):
        parse_str("not-a-date")
