# AGENTS.md

Instructions for OpenCode. This file is the source of truth for internals; `README.md` is the
user-facing overview and `docs/usages/` is the per-command usage reference. All are kept in
sync manually. Issue-specific design notes may live in `docs/design/`; implementation plans
live in `docs/implement-plans/`.

## Project overview

`ownlog` is a Python CLI tool for a personal digital life: it exports saved content from
multiple platforms into Markdown files and keeps every raw API response in SQLite. The CLI
entry point is `ownlog`.

- Thin entry: `src/ownlog.py` -> `src/app/cli.py`
- Platform modules (all registered in the CLI): `bangumi`, `bilibili`, `cnblog`, `dlsite`,
  `github`, `qireader`, `netease`, `twitter`, `v2ex`, `weibo`, `zhihu`, each orchestrated in
  `src/<platform>/exporter.py`; `dlsite` and `netease` are database-only and write no
  Markdown.
- Shared runtime: `src/export_runtime/` (index_writer, exporter_support, http) and
  `src/db/` (append-only SQLite raw response layer)
- Common utilities: `src/utils/`, `src/entity/`

## Runtime flow

1. `ownlog` -> `src/app/cli.py` parses top-level options and the subcommand.
2. `app.context` builds the root context, opens the SQLite database and injects
   IndexWriter into the chosen exporter.
3. `app.cookies` extracts per-domain Cookie headers from the Netscape `cookies.txt`.
4. Each exporter converts entries to front matter + Markdown via `utils.template` /
   `utils.md_utils`.
5. `export_runtime.http` records API responses into `sync_run` / `sync_response` while a
   sync run is active; `export_runtime.exporter_support` handles output paths, incremental
   pruning, file writes and index appends; `index_writer` prints the index or appends it to
   the index file.
6. `--db-only` suppresses every Markdown/index write, then calls
   `db.projections.rebuild_platform` after the fetch inside the same `sync_run`.
   `ownlog db rebuild <platform>` runs the same projection without network or output.

## Constraints

- Only lightweight exporter helpers exist; there is no `BaseExporter`-style abstraction.
- `bangumi.bangumi` is a historical compatibility import layer.
- The database has an append-only raw layer (`sync_run` / `sync_response`) plus per-platform
  projection tables. Projections are rebuilt from raw, never edited in place; there is no
  normalized cross-platform `item` table.
- Projection parsers live in `src/db/projections/`; add a platform there and register it in
  `SUPPORTED_PLATFORMS` before using `--db-only` / `db rebuild` for that platform.

## Tech stack

- Python >= 3.12, click (CLI), requests (HTTP), pycryptodome (NetEase weapi AES)
- stdlib `sqlite3` for the append-only raw response database (no ORM, no Alembic)
- beautifulsoup4 / html2text / markdownify (HTML to Markdown), python-frontmatter
- Poetry packaging (pyproject.toml, poetry-core backend), `[tool.poetry.scripts] ownlog`
- Ruff for lint + format (`ruff 0.17.4`), enforced by the PR workflow

## Development commands

```shell
pip install -e .                 # dev install
source ./export-env.sh           # load env vars from .env (export + source .env)
PYTHONPATH=src pytest tests -q                 # run all tests
PYTHONPATH=src pytest tests/test_utils.py -q   # run a single test file
ruff check src tests                           # lint
ruff format --check src tests                  # verify formatting
ruff format src tests                          # apply formatting
```

- You must explicitly set `PYTHONPATH=src` to run pytest.
- After changes, only run the smallest affected test slice.

## Code conventions

- **No emoji**; large code blocks (> a few hundred lines) need doc comments in
  **Simplified Chinese**.
- Modular: keep single files < 1000 lines, avoid monoliths.
- Every change must include unit tests; aim for high coverage.
- Prefer minimal changes; no unrelated refactoring. Source in `src/`, tests in `tests/`.
- Adding a platform still requires manually registering a click subcommand in
  `src/app/cli.py` and explicitly injecting IndexWriter into the exporter
  (see `get_index_writer` in `src/app/context.py`).

## CLI contract (gotchas)

- `--index-file`、`--prefix`、`--cookies-file`、`--db` and `--db-only` are **top-level
  options and must come before the subcommand**; when `--index-file` is omitted, the index
  is printed to the terminal. `--cookies-file` points to a Netscape-format `cookies.txt`;
  when omitted, the environment variable `COOKIES` (the file path) is used. `--db` defaults
  to `data/eto.db`; the database file is treated as a credential file.
  `--index-file` and `--db-only` are mutually exclusive.
- The console script is `ownlog`; `eto` is kept as a compatibility alias. The default
  database filename stays `data/eto.db` so existing databases are not split by the rename.
- Subcommands: `cnblog(-o [--force])`, `bangumi(-t -s -o [-c] [--force])`,
  `qireader(-t -o [--force])`, `v2ex(-o [--force] [--tipped])`,
  `twitter(-o [--force] [--max-pages] [--bookmarks] [--full])`, `zhihu(-c -o [--force])`,
  `weibo(-u -o [--force])`, `bilibili(-f -o [--force])`, `github(-t -o [--force])`,
  `netease(-u [--force])`, `dlsite([--force])`, `import-markdown(<path>)`,
  `db rebuild(<platform>)`.
- `-o` is required unless `--db-only`; `-t` is required for bangumi/github unless
  `--db-only`. Missing values raise `UsageError`.
- `v2ex --tipped` requires `--db-only`; it replaces the favourites source, ingests sent-thanks
  transactions from `/balance`, and writes no Markdown or index. Its run operation is
  `tipped` instead of `favorites`.
- `twitter --bookmarks` requires `--db-only` and only ingests data (no bookmark Markdown in
  this phase); `--full` requires `--bookmarks`. Both invalid combinations raise `UsageError`.
  Bookmark mode uses a separate `count=1` Bookmarks probe instead of the Likes probe.
- `netease` requires `--db-only` for the same reason (v1 writes no Markdown); `--uid` only
  overrides/validates the uid auto-detected from the account endpoint, and `--force`
  disables playlist-detail pruning.
- `dlsite` requires `--db-only` for the same reason. It fetches favourites and purchases in
  one run, prunes product details already present in `dlsite_product` unless `--force`, and
  has no `-o` / `-t` requirement.
- `--force` is available on every export subcommand. Outside `--db-only` it overwrites
  existing Markdown; under `--db-only` it disables incremental pruning and fetches the full
  scope again. For `twitter --bookmarks` it implies `--full` and ignores the saved checkpoint.

## Environment variables (required by module exports)

`CNBLOG_ACCESS_TOKEN`, `BGM_ACCESS_TOKEN`, `V2EX_ACCESS_TOKEN`,
`TWITTER_CSRF_TOKEN`, `TWITTER_USER_ID`. `TWITTER_CSRF_TOKEN` / `TWITTER_USER_ID`
fall back to deriving from the cookies.txt Cookie (`ct0` / `twid`). `COOKIES` holds the
path to a Netscape-format `cookies.txt` shared by qireader, v2ex, zhihu, weibo,
bilibili, twitter, netease (the `music.163.com` `MUSIC_U` Cookie) and dlsite (the
`www.dlsite.com` Cookie). `GITHUB_TOKEN` is used by the github module.
Optional notifications: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`.

## Incremental / output behavior

- Most modules treat "target file already exists" as the local pruning signal and end the
  current sync run immediately — not a remote cursor. When that happens, the active
  `sync_run` is marked `partial`. `partial` means "result is incomplete", including
  `--max-pages` truncation and failure paths.
- `--db-only` disables that pruning; explicit limits such as `--max-pages` still apply. It
  writes no Markdown and no index, and does not require `-o` / `-t`.
- API responses and imported Markdown are appended to `sync_response`. `--db-only` uses the
  projection tables as a detail/aux pruning hint (list pages are still fetched); `--force`
  disables that pruning. Detail/aux pruning keeps the run `success` because the list is
  complete. All platforms except v2ex favourites also stop pagination when a whole page is
  already known (optimistic ordering assumption: lists are stable and newest-first); those
  runs are `partial` and must not drive deletion detection. github/weibo/bangumi/qireader
  only page-stop when their detail/aux pending count is zero, so missing details are repaired
  before pruning resumes. cnblog page-stops when no bookmark unseen in the current run still
  lacks a post body; pending only counts bookmarks whose URL yields a post id, so empty and
  slug-only URLs never block the stop. v2ex favourites stays `success` when it stops on a
  repeated favorites page (out-of-range pagination), but has no whole-page-known stop: that
  would need a global replies-pending gate. V2EX replies are capped at 200 per topic.
- `v2ex --tipped` pages `/balance` and stops when a whole page of sent-thanks transactions is
  already in `v2ex_thanks`; that run is `partial`. After the page stop it still scans every
  tipped topic from `v2ex_thanks` and repairs missing details/replies, so earlier
  quota-truncated runs converge; `--force` disables the page stop and re-fetches the full
  balance history plus every topic. Balance pages are HTML and do not consume the API 2.0
  quota; topic details/replies do. Ten consecutive topic fetch failures abort the rest of the
  scan (the run is already `partial`): each failure has already burned the client retry
  backoff, so continuing would only hammer the throttled endpoint; remaining topics converge
  on a later run. The threshold does not distinguish 429 from other permanent failures.
  Topics whose latest detail response is 404 are skipped before fetching and stay skipped
  until a later 200 response; `--force` retries them. A balance page
  without the flow table stops paging (`partial`) but still scans the tipped topics: a broken
  HTML page does not imply a broken API.
- `twitter --bookmarks` (default incremental) starts at the top and stops when a whole page is
  already in `twitter_bookmark`; that run is `partial`. `--full` derives its resume cursor from
  the latest `sync_run.scope='full'` bookmark response, never page-stops, and is `partial` on
  rate limit, `--max-pages`, cursor stalls, or fetch errors. Its `success` may describe a
  resumed round rather than one complete top-to-bottom observation. `--force` restarts from the
  top. Bookmark incremental responses never feed the full-run checkpoint. A cursor-only
  empty page whose bottom cursor repeats the request cursor marks the list end and keeps the
  run `success`.
- `dlsite` always fetches both list endpoints as full snapshots; neither response has
  pagination. Product details already present in `dlsite_product` are skipped unless
  `--force`. A failed list endpoint marks the run `partial` and the other endpoint still
  runs; both failing aborts with `failed`. A 429 stops the remaining detail requests
  immediately, and ten consecutive non-empty detail failures stop the scan. A delisted
  product's empty response is a stable per-item result: it marks the run `partial` but does
  not consume that failure budget, otherwise the same first missing works would starve
  later pending details. Single-item failures are retried by the next run. A product
  response whose workno differs from the request is treated as a failure. There is no
  deletion detection, so cancelled favourites and refunds leave their relation rows in
  place.
- `netease` always fetches every playlist-list page; it never page-stops. It prunes playlist
  details only when the current list matches the last successful detail's
  `detail_track_count` / `detail_track_update_time` (stored separately from the list metadata),
  `detail_response_id` is set, and every member song already has projected song metadata;
  songs a successful batch reported as unavailable do not block pruning, and a failed song
  batch keeps the playlist pending for the next run. A failed detail retry leaves the stored
  detail state unchanged, so the playlist is fetched again. `--force` bypasses that pruning;
  recent plays and both ranks are fetched every run. HTTP 429 stops the remaining requests and
  marks the run `partial`.
  `netease_play_record` is a rolling recent-play window (about 300 per run), so history grows
  only from the first sync onward; it never inserts into `netease_song`, and ranks stay in raw.
- Projection tables are rebuilt inside one transaction: delete the platform's rows, replay
  raw responses in fixed endpoint order, then commit. Transport errors (`body IS NULL` or
  `error` set) and non-200 responses are skipped and counted; auxiliary endpoints also skip
  invalid 200 JSON or missing auxiliary fields. Main-entity business-level no-data payloads
  (`result: null`, errors-only, `ok != 1`) are skipped and counted; a main-entity 200 body
  that cannot parse or violates constraints rolls back the whole platform. `response_id`
  points at the producing `sync_response`, not `sync_run`. Twitter replays likes before
  bookmarks; `twitter_tweet` is the shared entity, while `twitter_like` / `twitter_bookmark`
  hold provenance and independent pruning facts (delete relations before the entity).
  NetEase replays playlists, details, songs, then recent plays; `netease.playlists.page` is
  filtered by `request.meta.uid`, details replace `netease_playlist_song` members with
  placeholder songs, and `netease_play_record` keeps song snapshots without referencing
  `netease_song`. A playlist-list `code` of 301/401/403 rolls back the platform instead of
  clearing it.
- Main-entity business-level no-data payloads (`v2ex` missing/null `result`, bilibili
  `code != 0`, twitter errors-only, weibo `ok != 1`) are also skipped and counted; malformed
  top-level types still roll back.
- Auxiliary data that misses or ambiguously matches its main row is skipped and counted in
  `RebuildResult.aux_missed`; the rebuild summary prints the count.
- Projection failures under `--db-only` mark the run `partial` and exit non-zero; raw data
  remains available for `ownlog db rebuild <platform>`.
- Per-item failures in exporters are isolated: the item is skipped, the run is marked
  `partial`, and the batch continues. This applies to zhihu/cnblog/qireader as well as the
  platforms that already had item-level guards.
- Each entry is one Markdown file with YAML front matter; the top-level `--prefix` controls
  the filename prefix (default `~`).
- Index file is grouped by module: module is `##`, entries are appended under that section.
- Special cases: bangumi and github render from template files, bilibili emits iframe embeds,
  github injects the repo README.

## Workflow: planning & execution

- Before planning a new feature, read this file (and `README.md` plus `docs/usages/` for the user-facing contract).
- Write plans into `docs/implement-plans/`; tasks must be atomic (with file paths and
  verification steps), status one of `Completed / In progress / Planned / Deprecated / On Hold`.
- Execute plans TASK by TASK, only advancing after verification passes; update the plan's
  execution records when done; update this file if architecture/tech-stack changes.

## Test status

Each platform has `tests/test_<platform>.py`; shared pieces are covered by
`test_cookies.py`, `test_credential_guard.py`, `test_utils.py`, `test_db_schema.py`,
`test_db_raw.py`, `test_http_recorder.py`, `test_import_markdown.py`,
`test_cli_db.py`, `test_raw_platforms.py` and `test_raw_integration.py`.
Projection coverage lives in `tests/test_projection_schema.py`, `test_projection_base.py`
and one `test_projection_<platform>.py` per platform. DLsite parsing, fetching and
exporter orchestration live in `tests/test_dlsite.py`; its projection lives in
`tests/test_projection_dlsite.py`. NetEase encryption has its own known-vector suite in
`tests/test_netease_weapi.py`.

## Non-goals

- No normalized cross-platform database model; projections are per platform.
- No Twitter bookmark Markdown export yet; `--bookmarks` only ingests data.
- No NetEase Markdown export yet and no NetEase play-rank projection; `netease` is
  `--db-only` and ranks stay in the raw layer.
- No DLsite Markdown export yet; `dlsite` is `--db-only` and data lives in its three
  projection tables.
- No Markdown or index export for `v2ex --tipped` yet; it only ingests data.
- No deletion detection, multi-account support, message queue / async task system, web
  service or plugin framework yet.
