"""Projection tests for DLsite favourites, purchases and products."""

from __future__ import annotations

import json

import pytest

from db.connection import connect
from db.projections import ProjectionError, rebuild_platform
from db.projections.dlsite import known_product_ids
from db.raw import record_response, start_run
from tests.projection_helpers import business_rows, record_json

TABLES = ('dlsite_favorite', 'dlsite_bought', 'dlsite_product')

PRODUCT = {
    'workno': 'RJ123456',
    'work_name': '作品',
    'work_name_kana': 'さくひん',
    'work_name_masked': '作品',
    'work_type': 'adult',
    'work_type_string': '成人向け',
    'site_id': 'home',
    'work_category': 'voice',
    'age_category': 3,
    'age_category_string': '18禁',
    'sex_category': 1,
    'maker_id': 'RG12345',
    'maker_name': 'サークル',
    'maker_name_en': 'Circle',
    'circle_id': 123,
    'brand_id': None,
    'series_id': 'SER001',
    'series_name': 'Series',
    'price': 1100,
    'official_price': 1320,
    'price_without_tax': 1000,
    'official_price_without_tax': 1200,
    'discount_rate': 20,
    'is_discount_work': 1,
    'campaign_end_date': '2026-12-31',
    'on_sale': True,
    'regist_date': '2025-01-02 00:00:00',
    'update_date': '2026-01-02 00:00:00',
    'file_type': 'audio',
    'file_type_string': '音声',
    'contents_file_size': 123456,
    'content_count': 5,
    'intro_s': '<p>intro</p>',
    'options': 'option',
    'product_dir': 'voice',
    'genres': [{'id': 1, 'name': 'genre'}],
    'creaters': {'author': [{'id': 1}]},
    'platform': ['windows'],
    'image_main': 'main.jpg',
    'image_thumb': 'thumb.jpg',
    'image_samples': ['sample.jpg'],
    'rank_total': 10,
    'rank_total_date': '2026-01-01',
    'rank_year': 11,
    'rank_year_date': '2026-01-02',
    'rank_month': 12,
    'rank_month_date': '2026-01-03',
    'rank_week': 13,
    'rank_week_date': '2026-01-04',
    'rank_day': 14,
    'rank_day_date': '2026-01-05',
    'rate_average_star': 4.5,
    'rate_count_detail': {'1': 1, '5': 10},
    'editions': [{'edition_id': 1}],
    'translation_info': {'lang': 'ja'},
}


def _record_product(connection, workno, **overrides):
    product = {**PRODUCT, 'workno': workno, **overrides}
    return record_json(connection, 'dlsite.product', [product])


def test_rebuild_projects_both_relation_sources():
    connection = connect(':memory:')
    favorite_response = record_json(
        connection,
        'dlsite.favorites',
        {'favorites': ['RJ123456', 'vj123456', 'RJ123456']},
    )
    bought_response = record_json(
        connection,
        'dlsite.bought',
        {'boughts': ['RJ123456', 'RJ654321']},
    )

    result = rebuild_platform(connection, 'dlsite')

    favorites = connection.execute(
        'SELECT workno, response_id FROM dlsite_favorite ORDER BY rowid'
    ).fetchall()
    bought = connection.execute(
        'SELECT workno, response_id FROM dlsite_bought ORDER BY rowid'
    ).fetchall()
    assert [row['workno'] for row in favorites] == ['RJ123456', 'VJ123456']
    assert {row['response_id'] for row in favorites} == {favorite_response}
    assert [row['workno'] for row in bought] == ['RJ123456', 'RJ654321']
    assert {row['response_id'] for row in bought} == {bought_response}
    assert result.responses == 2
    assert result.rows == 4
    connection.close()


def test_rebuild_maps_product_fields_and_json_columns():
    connection = connect(':memory:')
    response_id = _record_product(connection, 'RJ123456')

    result = rebuild_platform(connection, 'dlsite')

    row = connection.execute('SELECT * FROM dlsite_product').fetchone()
    assert row['workno'] == 'RJ123456'
    assert row['work_name'] == '作品'
    assert row['work_name_kana'] == 'さくひん'
    assert row['work_type_string'] == '成人向け'
    assert row['age_category'] == 3
    assert row['maker_id'] == 'RG12345'
    assert row['circle_id'] == '123'
    assert row['brand_id'] is None
    assert row['series_id'] == 'SER001'
    assert row['price'] == 1100
    assert row['discount_rate'] == 20
    assert row['is_discount'] == 1
    assert row['campaign_end_date'] == '2026-12-31'
    assert row['on_sale'] == 1
    assert row['regist_date'] == '2025-01-02 00:00:00'
    assert row['update_date'] == '2026-01-02 00:00:00'
    assert row['content_count'] == 5
    assert row['intro_s'] == '<p>intro</p>'
    assert row['response_id'] == response_id

    assert json.loads(row['genres_json']) == [{'id': 1, 'name': 'genre'}]
    assert json.loads(row['creaters_json']) == {'author': [{'id': 1}]}
    assert json.loads(row['platform_json']) == ['windows']
    assert json.loads(row['images_json']) == {
        'image_main': 'main.jpg',
        'image_thumb': 'thumb.jpg',
        'image_samples': ['sample.jpg'],
    }
    assert json.loads(row['ranks_json'])['rank_week'] == 13
    assert json.loads(row['ranks_json'])['rank_day_date'] == '2026-01-05'
    assert json.loads(row['rating_json']) == {
        'rate_average_star': 4.5,
        'rate_count_detail': {'1': 1, '5': 10},
    }
    assert json.loads(row['editions_json']) == [{'edition_id': 1}]
    assert json.loads(row['translation_json']) == {'lang': 'ja'}
    assert result.rows == 1
    connection.close()


def test_rebuild_is_idempotent():
    connection = connect(':memory:')
    record_json(connection, 'dlsite.favorites', {'favorites': ['RJ123456']})
    record_json(connection, 'dlsite.bought', {'boughts': ['RJ123456']})
    _record_product(connection, 'RJ123456')

    rebuild_platform(connection, 'dlsite')
    first = business_rows(connection, TABLES)
    rebuild_platform(connection, 'dlsite')
    second = business_rows(connection, TABLES)

    assert first == second
    connection.close()


def test_empty_product_payload_is_skipped():
    connection = connect(':memory:')
    record_json(connection, 'dlsite.favorites', {'favorites': ['RJ123456']})
    record_json(connection, 'dlsite.product', [])

    result = rebuild_platform(connection, 'dlsite')

    assert connection.execute('SELECT count(*) FROM dlsite_product').fetchone()[0] == 0
    assert connection.execute('SELECT count(*) FROM dlsite_favorite').fetchone()[0] == 1
    assert result.responses == 1
    assert result.skipped == 1
    connection.close()


def test_malformed_product_payload_rolls_back_existing_rows():
    connection = connect(':memory:')
    record_json(connection, 'dlsite.favorites', {'favorites': ['RJ123456']})
    _record_product(connection, 'RJ123456')
    rebuild_platform(connection, 'dlsite')
    before = business_rows(connection, TABLES)

    record_json(connection, 'dlsite.product', {})

    with pytest.raises(ProjectionError):
        rebuild_platform(connection, 'dlsite')
    assert business_rows(connection, TABLES) == before
    connection.close()


def test_invalid_relation_item_rolls_back_platform():
    connection = connect(':memory:')
    record_json(connection, 'dlsite.favorites', {'favorites': ['RJ123456']})
    rebuild_platform(connection, 'dlsite')

    record_json(connection, 'dlsite.bought', {'boughts': ['RJ654321', 'bad']})

    with pytest.raises(ProjectionError):
        rebuild_platform(connection, 'dlsite')
    assert connection.execute('SELECT count(*) FROM dlsite_favorite').fetchone()[0] == 1
    assert connection.execute('SELECT count(*) FROM dlsite_bought').fetchone()[0] == 0
    connection.close()


def test_response_id_guard_keeps_newer_product():
    connection = connect(':memory:')
    run_id = start_run(connection, 'test', 'seed')
    older_id = record_response(
        connection,
        run_id,
        endpoint='dlsite.product',
        request={},
        status_code=200,
        body=json.dumps(
            [{**PRODUCT, 'work_name': 'older'}],
            ensure_ascii=False,
        ).encode('utf-8'),
    )
    newer_id = record_response(
        connection,
        run_id,
        endpoint='dlsite.product',
        request={},
        status_code=200,
        body=json.dumps(
            [{**PRODUCT, 'work_name': 'newer'}],
            ensure_ascii=False,
        ).encode('utf-8'),
    )
    # Replay the lower response id last; the upsert guard must keep the newer
    # body even though it is observed first.
    connection.execute(
        "UPDATE sync_response SET fetched_at = '2026-01-02T00:00:00+00:00' "
        'WHERE id = ?',
        (older_id,),
    )
    connection.execute(
        "UPDATE sync_response SET fetched_at = '2026-01-01T00:00:00+00:00' "
        'WHERE id = ?',
        (newer_id,),
    )
    connection.commit()

    rebuild_platform(connection, 'dlsite')

    row = connection.execute('SELECT * FROM dlsite_product').fetchone()
    assert row['work_name'] == 'newer'
    assert row['response_id'] == newer_id
    connection.close()


def test_known_product_ids_returns_projected_worknos():
    connection = connect(':memory:')
    _record_product(connection, 'RJ123456')
    _record_product(connection, 'VJ654321')
    record_json(connection, 'dlsite.product', [])

    rebuild_platform(connection, 'dlsite')

    assert known_product_ids(connection) == {'RJ123456', 'VJ654321'}
    connection.close()
