"""DLsite work-number parsing and response validation."""

from __future__ import annotations

import pytest
import requests

from dlsite.entity import (
    DlsiteProductNotFound,
    DlsiteResponseError,
    normalize_workno,
    parse_product_payload,
    parse_workno_payload,
)
from dlsite.library import (
    DlsiteRateLimited,
    get_bought_worknos,
    get_favorite_worknos,
    get_product,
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


class _FakeResponse:
    def __init__(self, payload, status_code=200):
        self._payload = payload
        self.status_code = status_code

    def json(self):
        if isinstance(self._payload, Exception):
            raise self._payload
        return self._payload

    def raise_for_status(self):
        if self.status_code >= 400:
            raise requests.HTTPError(f'HTTP {self.status_code}')


class _FakeClient:
    session = object()


def _patch_library_http(monkeypatch, response):
    calls = []

    def fake_get(session, url, *, endpoint, params=None, **kwargs):
        calls.append((endpoint, params))
        return response

    monkeypatch.setattr('dlsite.library.http.get', fake_get)
    return calls


def test_get_favorite_worknos_uses_favorites_endpoint(monkeypatch):
    calls = _patch_library_http(
        monkeypatch,
        _FakeResponse({'favorites': ['rj123456', 'VJ654321', 'RJ123456']}),
    )

    assert get_favorite_worknos(_FakeClient()) == ['RJ123456', 'VJ654321']
    assert calls == [('dlsite.favorites', None)]


def test_get_bought_worknos_uses_bought_endpoint(monkeypatch):
    calls = _patch_library_http(
        monkeypatch,
        _FakeResponse({'boughts': ['RJ123456', 'RJ654321']}),
    )

    assert get_bought_worknos(_FakeClient()) == ['RJ123456', 'RJ654321']
    assert calls == [('dlsite.bought', None)]


def test_get_product_uses_product_endpoint_with_workno(monkeypatch):
    calls = _patch_library_http(
        monkeypatch,
        _FakeResponse([{'workno': 'RJ123456', 'work_name': 'work'}]),
    )

    assert get_product('rj123456', _FakeClient()) == {
        'workno': 'RJ123456',
        'work_name': 'work',
    }
    assert calls == [('dlsite.product', {'workno': 'rj123456'})]


def test_get_product_empty_array_is_not_found(monkeypatch):
    _patch_library_http(monkeypatch, _FakeResponse([]))

    with pytest.raises(DlsiteProductNotFound):
        get_product('RJ123456', _FakeClient())


def test_get_json_rate_limit_raises(monkeypatch):
    _patch_library_http(monkeypatch, _FakeResponse({}, status_code=429))

    with pytest.raises(DlsiteRateLimited):
        get_favorite_worknos(_FakeClient())


def test_get_json_http_error_raises(monkeypatch):
    _patch_library_http(monkeypatch, _FakeResponse({}, status_code=500))

    with pytest.raises(requests.HTTPError):
        get_bought_worknos(_FakeClient())


def test_get_json_unsupported_redirect_raises_response_error(monkeypatch):
    _patch_library_http(monkeypatch, _FakeResponse({}, status_code=302))

    with pytest.raises(DlsiteResponseError):
        get_favorite_worknos(_FakeClient())


def test_get_json_invalid_json_raises(monkeypatch):
    _patch_library_http(
        monkeypatch,
        _FakeResponse(ValueError('Expecting value')),
    )

    with pytest.raises(DlsiteResponseError, match='invalid JSON'):
        get_favorite_worknos(_FakeClient())


def test_get_json_invalid_structure_raises(monkeypatch):
    _patch_library_http(monkeypatch, _FakeResponse({'favorites': 'nope'}))

    with pytest.raises(DlsiteResponseError):
        get_favorite_worknos(_FakeClient())
