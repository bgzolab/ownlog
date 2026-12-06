"""Fetch DLsite work-number lists and product details.

Every request goes through ``export_runtime.http`` so raw bodies are recorded
for projection replay. HTTP retries live in the client adapter; this module
only translates terminal statuses into the errors the exporter acts on.
"""

from __future__ import annotations

from typing import Any

from dlsite import api_endpoints
from dlsite.client import DlsiteClient
from dlsite.entity import (
    DlsiteResponseError,
    parse_product_payload,
    parse_workno_payload,
)
from export_runtime import http


class DlsiteRateLimited(RuntimeError):
    """HTTP 429 after retries: stop detail fetches until the next run."""


def get_favorite_worknos(client: DlsiteClient | None = None) -> list[str]:
    """Return normalized favourite work numbers in source order."""
    payload = _get_json(
        client,
        api_endpoints.FAVORITES_URL,
        endpoint=api_endpoints.ENDPOINT_FAVORITES,
    )
    return parse_workno_payload(payload, 'favorites')


def get_bought_worknos(client: DlsiteClient | None = None) -> list[str]:
    """Return normalized purchased work numbers in source order."""
    payload = _get_json(
        client,
        api_endpoints.BOUGHT_URL,
        endpoint=api_endpoints.ENDPOINT_BOUGHT,
    )
    return parse_workno_payload(payload, 'boughts')


def get_product(
    workno: str,
    client: DlsiteClient | None = None,
) -> dict[str, Any]:
    """Return one product object, raising ``DlsiteProductNotFound`` on ``[]``."""
    payload = _get_json(
        client,
        api_endpoints.PRODUCT_URL,
        endpoint=api_endpoints.ENDPOINT_PRODUCT,
        params={'workno': workno},
    )
    return parse_product_payload(payload, workno)


def _get_json(
    client: DlsiteClient | None,
    url: str,
    *,
    endpoint: str,
    params: dict[str, Any] | None = None,
) -> Any:
    if client is None:
        client = DlsiteClient()
    response = http.get(
        client.session,
        url,
        endpoint=endpoint,
        params=params,
        timeout=api_endpoints.REQUEST_TIMEOUT,
    )
    if response.status_code == 429:
        raise DlsiteRateLimited(f'{endpoint}: HTTP 429')
    if response.status_code != 200:
        # A 4xx/5xx must be visible to the caller; a non-error 3xx still has no
        # usable body, so fall back to a response error instead of parsing it.
        response.raise_for_status()
        raise DlsiteResponseError(f'{endpoint}: HTTP {response.status_code}')
    try:
        return response.json()
    except (ValueError, TypeError, AttributeError) as exc:
        raise DlsiteResponseError(f'{endpoint}: invalid JSON: {exc}') from exc
