"""DLsite HTTP client with cookie authentication and retry/backoff.

All data requests go through ``export_runtime.http`` so an active sync run
records them for projection replay. The credential probe uses the session
directly: it runs before the sync run exists and is never projected.
"""

from __future__ import annotations

import requests
from requests.adapters import HTTPAdapter
from urllib3.util.retry import Retry

from app.cookies import get_cookie_header
from dlsite.api_endpoints import COOKIE_DOMAINS

_USER_AGENT = (
    'Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 '
    '(KHTML, like Gecko) Chrome/131.0.0.0 Safari/537.36'
)
_ACCEPT_LANGUAGE = 'ja-JP,ja;q=0.9,en-US;q=0.8,en;q=0.7'


class DlsiteClient:
    """Thin cookie-authenticated session for the DLsite web endpoints."""

    def __init__(self) -> None:
        self.cookie = get_cookie_header(COOKIE_DOMAINS, dedupe_by_name=True)
        self.session = requests.Session()
        # DLsite rate-limits bursts with 429 and occasionally returns 5xx.
        # Retry with backoff so a short throttle does not abort a whole run;
        # a persistent 429 still reaches the caller as a stop signal.
        retry = Retry(
            total=5,
            connect=5,
            read=5,
            other=5,
            backoff_factor=1,
            status_forcelist=[429, 500, 502, 503, 504],
            allowed_methods=['GET'],
        )
        adapter = HTTPAdapter(max_retries=retry)
        self.session.mount('https://', adapter)
        self.session.mount('http://', adapter)
        self.session.headers.update(
            {
                'Cookie': self.cookie,
                'User-Agent': _USER_AGENT,
                'Accept-Language': _ACCEPT_LANGUAGE,
            }
        )
