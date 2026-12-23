"""Leitura tolerante de JSON vindo de fora (provedores, CLIs, serviços)."""

from __future__ import annotations

import pytest

from backend.core.types.contracts import (
    JsonValue,
    float_vector,
    int_or_zero,
    object_or_empty,
    objects_in,
    text_list,
    text_or_empty,
)


def test_readers_return_the_value_when_the_shape_matches() -> None:
    assert object_or_empty({"a": 1}) == {"a": 1}
    assert objects_in([{"a": 1}, "x", None, {"b": 2}]) == [{"a": 1}, {"b": 2}]
    assert text_or_empty("oi") == "oi"
    assert int_or_zero(7) == 7
    assert int_or_zero("7") == 7


@pytest.mark.parametrize("value", [None, "x", 1, True, [1]])
def test_object_reader_returns_empty_for_other_shapes(value: JsonValue) -> None:
    assert object_or_empty(value) == {}


@pytest.mark.parametrize("value", [None, "abc", 1, {"a": 1}])
def test_objects_reader_returns_empty_for_non_lists(value: JsonValue) -> None:
    assert objects_in(value) == []


@pytest.mark.parametrize("value", [None, 1, ["a"], {"a": 1}])
def test_text_reader_returns_empty_for_non_strings(value: JsonValue) -> None:
    assert text_or_empty(value) == ""


@pytest.mark.parametrize("value", [None, "abc", [1], {"a": 1}])
def test_int_reader_returns_zero_for_non_numbers(value: JsonValue) -> None:
    assert int_or_zero(value) == 0


def test_vector_reader_accepts_only_numbers() -> None:
    assert float_vector([1, 2.5]) == [1.0, 2.5]


@pytest.mark.parametrize("value", [None, "1", [1, "x"], [True], {"a": 1}])
def test_vector_reader_rejects_other_shapes(value: JsonValue) -> None:
    assert float_vector(value) is None


def test_text_list_keeps_only_strings() -> None:
    assert text_list(["a", 1, None, "b"]) == ["a", "b"]
    assert text_list("a") == []
