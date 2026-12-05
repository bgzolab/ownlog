"""DLsite work-number parsing and response validation."""

from __future__ import annotations

import pytest

from dlsite.entity import (
    DlsiteProductNotFound,
    DlsiteResponseError,
    normalize_workno,
    parse_product_payload,
    parse_workno_payload,
)


@pytest.mark.parametrize(
    'value,expected',
    [
        ('RJ123456', 'RJ123456'),
        ('rj123456', 'RJ123456'),
        ('VJ123456', 'VJ123456'),
        (' RJ12345 ', 'RJ12345'),
        ('RJ12345678', 'RJ12345678'),
    ],
)
def test_normalize_workno_accepts_known_shapes(value, expected):
    assert normalize_workno(value) == expected


@pytest.mark.parametrize(
    'value',
    [None, 123, '', 'RJ', 'R123456', 'RJ12', 'RJ123456789012', 'RJ-123456'],
)
def test_normalize_workno_rejects_invalid_values(value):
    with pytest.raises(DlsiteResponseError):
        normalize_workno(value)


def test_parse_workno_payload_keeps_first_seen_order_and_dedupes():
    payload = {'favorites': ['RJ123456', 'vj123456', 'RJ123456', 'RJ12345']}

    assert parse_workno_payload(payload, 'favorites') == [
        'RJ123456',
        'VJ123456',
        'RJ12345',
    ]


@pytest.mark.parametrize(
    'payload,key',
    [
        ([], 'favorites'),
        ({}, 'favorites'),
        ({'favorites': 'RJ123456'}, 'favorites'),
        ({'favorites': ['RJ123456', None]}, 'favorites'),
        ({'favorites': ['RJ123456', 'bad']}, 'favorites'),
        ({'boughts': [123]}, 'boughts'),
    ],
)
def test_parse_workno_payload_rejects_bad_shapes(payload, key):
    with pytest.raises(DlsiteResponseError):
        parse_workno_payload(payload, key)


def test_parse_product_payload_accepts_first_item():
    payload = [
        {'workno': 'RJ123456', 'work_name': 'one'},
        {'workno': 'RJ999999', 'work_name': 'ignored'},
    ]

    assert parse_product_payload(payload, 'rj123456') == {
        'workno': 'RJ123456',
        'work_name': 'one',
    }


def test_parse_product_payload_treats_empty_list_as_not_found():
    with pytest.raises(DlsiteProductNotFound):
        parse_product_payload([], 'RJ123456')


@pytest.mark.parametrize(
    'payload',
    [
        {},
        None,
        '[]',
        [None],
        [{}],
        [{'workno': 'RJ999999'}],
        [{'workno': 'bad'}],
    ],
)
def test_parse_product_payload_rejects_bad_shapes(payload):
    with pytest.raises(DlsiteResponseError):
        parse_product_payload(payload, 'RJ123456')
