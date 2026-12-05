"""Validation and normalization for DLsite list and product responses.

The raw response is the trust boundary: malformed work numbers or a changed
top-level shape must fail loudly instead of being stored under a wrong key.
"""

from __future__ import annotations

from typing import Any

from dlsite.api_endpoints import WORKNO_RE


class DlsiteResponseError(RuntimeError):
    """An upstream body does not match the expected DLsite shape."""


class DlsiteProductNotFound(DlsiteResponseError):
    """The product endpoint returned its empty-list not-found marker."""


def normalize_workno(value: Any) -> str:
    """Return an upper-case work number, rejecting anything malformed."""
    if not isinstance(value, str):
        raise DlsiteResponseError(f'invalid workno type: {type(value).__name__}')
    workno = value.strip().upper()
    if not WORKNO_RE.fullmatch(workno):
        raise DlsiteResponseError(f'invalid workno: {value!r}')
    return workno


def parse_workno_payload(payload: Any, key: str) -> list[str]:
    """Extract normalized work numbers from one list response.

    ``key`` is ``favorites`` or ``boughts``. Duplicates keep their first
    position: both endpoints may repeat entries, and each work number only
    needs one detail request per run. A missing key or a non-string item is
    fatal because this list is the source of truth for the platform.
    """
    if not isinstance(payload, dict):
        raise DlsiteResponseError('response is not a JSON object')
    values = payload.get(key)
    if not isinstance(values, list):
        raise DlsiteResponseError(f'missing {key} list')
    worknos: dict[str, None] = {}
    for value in values:
        worknos[normalize_workno(value)] = None
    return list(worknos)


def parse_product_payload(payload: Any, workno: str) -> dict[str, Any]:
    """Return the single product object from one detail response.

    The endpoint answers ``[]`` for a missing or delisted product; that is a
    per-item failure, not a malformed response. A non-empty body must carry the
    requested work number: a language variant or a renumbered product cannot
    update the row under the requested primary key.
    """
    if not isinstance(payload, list):
        raise DlsiteResponseError('product response is not a JSON array')
    if not payload:
        raise DlsiteProductNotFound(f'product not found: {workno}')
    product = payload[0]
    if not isinstance(product, dict):
        raise DlsiteResponseError('product item is not a JSON object')
    returned = normalize_workno(product.get('workno'))
    requested = normalize_workno(workno)
    if returned != requested:
        raise DlsiteResponseError(
            f'workno mismatch: requested {requested}, got {returned}'
        )
    return product
