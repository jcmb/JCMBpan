"""Tests for query parameter string parsing."""

from __future__ import annotations

import pytest
from fastapi import HTTPException

from JCMBpan.web.query_params import optional_str, parse_bool, parse_int


def test_parse_bool_true_false():
    assert parse_bool("true") is True
    assert parse_bool("false") is False


def test_parse_int_range():
    assert parse_int("5", "poll_hz", minimum=1, maximum=20) == 5
    with pytest.raises(HTTPException):
        parse_int("0", "poll_hz", minimum=1, maximum=20)


def test_optional_str():
    assert optional_str("tcp") == "tcp"
    assert optional_str("") is None
