"""DLsite library sync orchestration.

Both list endpoints are fetched every run, then unseen detail requests are
issued one by one. A list failure only marks the run partial; both failing is
fatal. A 429 stops the detail loop so the next run can resume, and a run of
consecutive failures stops it too so an expired cookie or block page cannot
produce hundreds of pointless requests.
"""

from __future__ import annotations

from collections.abc import Callable

from app.context import mark_run_partial
from dlsite.client import DlsiteClient
from dlsite.entity import DlsiteProductNotFound
from dlsite.library import (
    DlsiteRateLimited,
    get_bought_worknos,
    get_favorite_worknos,
    get_product,
)

MAX_CONSECUTIVE_FAILURES = 10


def sync(force: bool = False) -> None:
    """Fetch DLsite favourites, purchases and missing product details."""
    client = DlsiteClient()
    favorites = _fetch_source('收藏', lambda: get_favorite_worknos(client))
    boughts = _fetch_source('已购', lambda: get_bought_worknos(client))
    if favorites is None and boughts is None:
        raise RuntimeError('DLsite 收藏与已购接口均失败')

    # Favourites win ties in the detail queue: the design makes the favourite
    # source the primary list, and purchases only add work numbers.
    worknos = list(dict.fromkeys([*(favorites or []), *(boughts or [])]))
    known = set() if force else _known_product_ids()
    pending = [workno for workno in worknos if workno not in known]
    print(
        f'DLsite 收藏 {len(favorites or [])} 条，已购 {len(boughts or [])} 条，'
        f'去重 {len(worknos)} 条，跳过已知 {len(worknos) - len(pending)} 条，'
        f'待抓详情 {len(pending)} 条'
    )
    _fetch_details(client, pending)


def _fetch_source(
    label: str,
    fetch: Callable[[], list[str]],
) -> list[str] | None:
    """Run one list request; a failure only costs that source."""
    try:
        return fetch()
    except Exception as exc:
        mark_run_partial()
        print(f'DLsite {label}接口失败: {exc}')
        return None


def _fetch_details(client: DlsiteClient, worknos: list[str]) -> None:
    consecutive_failures = 0
    for workno in worknos:
        try:
            product = get_product(workno, client)
        except DlsiteRateLimited as exc:
            mark_run_partial()
            print(f'DLsite 详情接口限流，停止本轮，剩余留待下一轮: {exc}')
            break
        except DlsiteProductNotFound as exc:
            # A delisted product is a stable per-item outcome, not evidence of a
            # broken cookie. Counting it toward the consecutive-failure stop
            # would keep retrying the same first ten missing works forever while
            # later pending details are never reached.
            mark_run_partial()
            print(f'跳过 DLsite 作品 {workno}: {exc}')
            continue
        except Exception as exc:
            mark_run_partial()
            print(f'跳过 DLsite 作品 {workno}: {exc}')
            consecutive_failures += 1
            if consecutive_failures >= MAX_CONSECUTIVE_FAILURES:
                print(f'连续 {MAX_CONSECUTIVE_FAILURES} 个详情抓取失败，停止本轮')
                break
            continue
        consecutive_failures = 0
        print(f'完成: {product.get("work_name") or workno} ({workno})')


def _known_product_ids() -> set[str]:
    """Read the detail pruning set lazily so client tests need no database."""
    from app.context import get_database
    from db.projections.dlsite import known_product_ids

    return known_product_ids(get_database())
