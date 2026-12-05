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


def _fake_exporter(monkeypatch, favorites, boughts, products, known=()):
    from dlsite import exporter

    calls = {'favorites': 0, 'boughts': 0, 'known': 0, 'details': []}
    partial = []

    def fake_favorites(client):
        calls['favorites'] += 1
        if isinstance(favorites, Exception):
            raise favorites
        return favorites

    def fake_boughts(client):
        calls['boughts'] += 1
        if isinstance(boughts, Exception):
            raise boughts
        return boughts

    def fake_product(workno, client):
        calls['details'].append(workno)
        result = products[workno]
        if isinstance(result, Exception):
            raise result
        return result

    def fake_known():
        calls['known'] += 1
        return set(known)

    monkeypatch.setattr(exporter, 'DlsiteClient', lambda: object())
    monkeypatch.setattr(exporter, 'get_favorite_worknos', fake_favorites)
    monkeypatch.setattr(exporter, 'get_bought_worknos', fake_boughts)
    monkeypatch.setattr(exporter, 'get_product', fake_product)
    monkeypatch.setattr(exporter, '_known_product_ids', fake_known)
    monkeypatch.setattr(exporter, 'mark_run_partial', lambda: partial.append(True))
    return exporter, calls, partial


def test_sync_dedupes_sources_with_favorites_first(monkeypatch):
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        ['RJ123456', 'RJ654321'],
        ['RJ654321', 'VJ111111'],
        {
            'RJ123456': {'work_name': 'first'},
            'RJ654321': {'work_name': 'second'},
            'VJ111111': {'work_name': 'third'},
        },
    )

    exporter.sync()

    assert calls['details'] == ['RJ123456', 'RJ654321', 'VJ111111']
    assert calls['known'] == 1
    assert partial == []


def test_sync_skips_known_products(monkeypatch):
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        ['RJ123456', 'RJ654321'],
        [],
        {'RJ654321': {'work_name': 'second'}},
        known={'RJ123456'},
    )

    exporter.sync()

    assert calls['details'] == ['RJ654321']
    assert partial == []


def test_sync_force_refetches_even_known_products(monkeypatch):
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        ['RJ123456'],
        ['RJ654321'],
        {
            'RJ123456': {'work_name': 'first'},
            'RJ654321': {'work_name': 'second'},
        },
        known={'RJ123456', 'RJ654321'},
    )

    exporter.sync(force=True)

    assert calls['known'] == 0
    assert calls['details'] == ['RJ123456', 'RJ654321']
    assert partial == []


def test_sync_continues_after_single_detail_failure(monkeypatch):
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        ['RJ123456', 'RJ654321'],
        [],
        {
            'RJ123456': DlsiteProductNotFound('missing'),
            'RJ654321': {'work_name': 'second'},
        },
    )

    exporter.sync()

    assert calls['details'] == ['RJ123456', 'RJ654321']
    assert partial == [True]


def test_sync_stops_details_on_rate_limit(monkeypatch):
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        ['RJ123456', 'RJ654321', 'VJ111111'],
        [],
        {
            'RJ123456': {'work_name': 'first'},
            'RJ654321': DlsiteRateLimited('HTTP 429'),
            'VJ111111': {'work_name': 'third'},
        },
    )

    exporter.sync()

    assert calls['details'] == ['RJ123456', 'RJ654321']
    assert partial == [True]


def test_sync_stops_after_ten_consecutive_failures(monkeypatch):
    worknos = [f'RJ{100000 + i}' for i in range(12)]
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        worknos,
        [],
        {workno: DlsiteResponseError('boom') for workno in worknos},
    )

    exporter.sync()

    assert calls['details'] == worknos[:10]
    assert partial == [True] * 10


def test_sync_one_source_failure_continues_with_other(monkeypatch):
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        DlsiteResponseError('favorites failed'),
        ['RJ123456'],
        {'RJ123456': {'work_name': 'bought'}},
    )

    exporter.sync()

    assert calls['boughts'] == 1
    assert calls['details'] == ['RJ123456']
    assert partial == [True]


def test_sync_both_source_failures_raises(monkeypatch):
    exporter, _, partial = _fake_exporter(
        monkeypatch,
        DlsiteResponseError('favorites failed'),
        DlsiteResponseError('boughts failed'),
        {},
    )

    with pytest.raises(RuntimeError, match='均失败'):
        exporter.sync()

    assert partial == [True, True]


def test_sync_not_found_does_not_trigger_consecutive_stop(monkeypatch):
    worknos = [f'RJ{100000 + i}' for i in range(12)]
    products = {workno: DlsiteProductNotFound('not found') for workno in worknos}
    products[worknos[-1]] = {'work_name': 'last'}
    exporter, calls, partial = _fake_exporter(
        monkeypatch,
        worknos,
        [],
        products,
    )

    exporter.sync()

    # Missing products are expected per-item outcomes; they must not consume
    # the consecutive-failure budget and starve the remaining work numbers.
    assert calls['details'] == worknos
    assert partial == [True] * (len(worknos) - 1)
