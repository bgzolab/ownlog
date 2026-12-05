"""DLsite favourites, purchases and product metadata projections.

Relations replay before product details because work numbers arrive first and
must survive a failed or missing detail fetch. Each table keeps its own
provenance, so a later detail refresh cannot rewrite when a favourite or
purchase was observed.
"""

from __future__ import annotations

import sqlite3
from typing import Any

from db import raw
from db.projections._upsert import (
    RebuildResult,
    SkipResponse,
    apply_handler,
    iter_json_responses,
    json_dumps,
    reset_tables,
    skip_handler_response,
    upsert,
)
from dlsite.entity import (
    DlsiteResponseError,
    normalize_workno,
    parse_product_payload,
    parse_workno_payload,
)

FAVORITES_ENDPOINT = 'dlsite.favorites'
BOUGHT_ENDPOINT = 'dlsite.bought'
PRODUCT_ENDPOINT = 'dlsite.product'

DELETE_ORDER = ('dlsite_favorite', 'dlsite_bought', 'dlsite_product')

# The product endpoint keeps ranks and ratings as flat keys. Projecting them
# into one object per column keeps the raw-only fields available without
# inventing a new nested schema.
_RANK_KEYS = (
    'rank_total',
    'rank_total_date',
    'rank_year',
    'rank_year_date',
    'rank_month',
    'rank_month_date',
    'rank_week',
    'rank_week_date',
    'rank_day',
    'rank_day_date',
)


def rebuild(connection: sqlite3.Connection) -> RebuildResult:
    """Replay DLsite raw responses in the fixed endpoint order."""
    now = raw.utc_now()
    reset_tables(connection, DELETE_ORDER)
    result = RebuildResult()

    for endpoint, table, key in (
        (FAVORITES_ENDPOINT, 'dlsite_favorite', 'favorites'),
        (BOUGHT_ENDPOINT, 'dlsite_bought', 'boughts'),
    ):
        for response, payload in iter_json_responses(
            connection,
            endpoint,
            result=result,
        ):
            result.rows += apply_handler(
                endpoint,
                response,
                _upsert_relations,
                connection,
                table,
                payload,
                key,
                response['id'],
                now,
            )

    for response, payload in iter_json_responses(
        connection,
        PRODUCT_ENDPOINT,
        result=result,
    ):
        try:
            result.rows += apply_handler(
                PRODUCT_ENDPOINT,
                response,
                _upsert_product,
                connection,
                payload,
                response['id'],
                now,
            )
        except SkipResponse as exc:
            skip_handler_response(result, PRODUCT_ENDPOINT, response, str(exc))

    return result


def known_product_ids(connection: sqlite3.Connection) -> set[str]:
    """Return work numbers that already have a product row.

    The exporter uses this as a detail-fetch pruning set. A failed detail fetch
    leaves no row, so it is retried on the next run.
    """
    rows = connection.execute('SELECT workno FROM dlsite_product')
    return {row['workno'] for row in rows}


def _upsert_relations(
    connection: sqlite3.Connection,
    table: str,
    payload: Any,
    key: str,
    response_id: int,
    now: str,
) -> int:
    """Upsert one list snapshot; malformed items abort the whole platform.

    Work numbers are the only data these endpoints carry, so dropping one
    silently would make the projection look complete while missing a purchase.
    """
    rows = 0
    for workno in parse_workno_payload(payload, key):
        rows += upsert(
            connection,
            table,
            {'workno': workno},
            {},
            response_id,
            now,
        )
    return rows


def _upsert_product(
    connection: sqlite3.Connection,
    payload: Any,
    response_id: int,
    now: str,
) -> int:
    """Upsert one product detail; an empty array means a delisted product."""
    if not isinstance(payload, list):
        raise DlsiteResponseError('product response is not a JSON array')
    if not payload:
        raise SkipResponse('empty product payload')
    first = payload[0]
    if not isinstance(first, dict):
        raise DlsiteResponseError('product item is not a JSON object')
    # Reuse the fetch-side validator: the row key must come from the response
    # and must still be a well-formed work number.
    workno = normalize_workno(first.get('workno'))
    product = parse_product_payload(payload, workno)

    values = {
        'work_name': _text(product.get('work_name')),
        'work_name_kana': _text(product.get('work_name_kana')),
        'work_name_masked': _text(product.get('work_name_masked')),
        'work_type': _text(product.get('work_type')),
        'work_type_string': _text(product.get('work_type_string')),
        'site_id': _text(product.get('site_id')),
        'work_category': _text(product.get('work_category')),
        'age_category': _integer(product.get('age_category')),
        'age_category_string': _text(product.get('age_category_string')),
        'sex_category': _integer(product.get('sex_category')),
        'maker_id': _text(product.get('maker_id')),
        'maker_name': _text(product.get('maker_name')),
        'maker_name_en': _text(product.get('maker_name_en')),
        'circle_id': _optional_text(product.get('circle_id')),
        'brand_id': _optional_text(product.get('brand_id')),
        'series_id': _optional_text(product.get('series_id')),
        'series_name': _optional_text(product.get('series_name')),
        'price': _integer(product.get('price')),
        'official_price': _integer(product.get('official_price')),
        'price_without_tax': _integer(product.get('price_without_tax')),
        'official_price_without_tax': _integer(
            product.get('official_price_without_tax')
        ),
        'discount_rate': _optional_integer(product.get('discount_rate')),
        'is_discount': _flag(product.get('is_discount_work')),
        'campaign_end_date': _optional_text(product.get('campaign_end_date')),
        'on_sale': _flag(product.get('on_sale')),
        'regist_date': _optional_text(product.get('regist_date')),
        'update_date': _optional_text(product.get('update_date')),
        'file_type': _text(product.get('file_type')),
        'file_type_string': _text(product.get('file_type_string')),
        'contents_file_size': _integer(product.get('contents_file_size')),
        'content_count': _integer(product.get('content_count')),
        'intro_s': _text(product.get('intro_s')),
        'options': _text(product.get('options')),
        'product_dir': _text(product.get('product_dir')),
        'genres_json': json_dumps(product.get('genres') or []),
        'creaters_json': json_dumps(product.get('creaters') or {}),
        'platform_json': json_dumps(product.get('platform') or []),
        'images_json': json_dumps(_images(product)),
        'ranks_json': json_dumps(_ranks(product)),
        'rating_json': json_dumps(_rating(product)),
        'editions_json': json_dumps(product.get('editions') or []),
        'translation_json': json_dumps(product.get('translation_info') or {}),
    }
    return upsert(
        connection,
        'dlsite_product',
        {'workno': workno},
        values,
        response_id,
        now,
    )


def _images(product: dict[str, Any]) -> dict[str, Any]:
    """Merge the three image keys into one JSON column."""
    return {
        'image_main': product.get('image_main'),
        'image_thumb': product.get('image_thumb'),
        'image_samples': product.get('image_samples'),
    }


def _ranks(product: dict[str, Any]) -> dict[str, Any]:
    """Keep every observed rank and its date under the original keys."""
    return {key: product.get(key) for key in _RANK_KEYS}


def _rating(product: dict[str, Any]) -> dict[str, Any]:
    return {
        'rate_average_star': product.get('rate_average_star'),
        'rate_count_detail': product.get('rate_count_detail'),
    }


def _text(value: Any) -> str:
    """Coerce a required TEXT column, treating missing values as empty."""
    if value is None:
        return ''
    return str(value)


def _optional_text(value: Any) -> str | None:
    """Coerce a nullable TEXT column without inventing an empty value."""
    if value is None:
        return None
    return str(value)


def _integer(value: Any) -> int:
    """Coerce upstream numbers so STRICT INTEGER columns accept the value."""
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return 0


def _optional_integer(value: Any) -> int | None:
    """Coerce an optional upstream number, keeping a missing value as NULL."""
    if isinstance(value, int):
        return value
    if isinstance(value, float):
        return int(value)
    return None


def _flag(value: Any) -> int:
    """Normalize upstream booleans and 0/1 strings for CHECK (0, 1) columns."""
    if isinstance(value, str):
        return 1 if value.strip().lower() in {'1', 'true'} else 0
    return int(bool(value))
