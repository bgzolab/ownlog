---
goal: 把 DLsite 收藏与已购作品编号及作品详情写入 SQLite 投影层
created: 2026-12-05
modified: 2026-12-05
status: Completed
design: docs/design/dlsite-library-ingest.md
---

# DLsite 收藏与已购作品入库计划

## 目标

新增 `ownlog --db-only dlsite`：抓取 DLsite 收藏与已购编号，按作品号补齐详情，写入 raw 层和 `dlsite_favorite` / `dlsite_bought` / `dlsite_product` 三张投影表；不生成 Markdown。

## 约束与前提

- **CON-001**：只入库；命令必须与 `--db-only` 一起使用，不写 Markdown/索引。
- **CON-002**：不新增运行时依赖，复用 `requests`、`sqlite3`、`click`、`beautifulsoup4`（仅测试需要时使用现有依赖）。
- **CON-003**：详情来源固定为 `https://www.dlsite.com/home/api/=/product.json?workno=<workno>`。
- **CON-004**：不做删除检测、多账号、Markdown 导出、价格历史。
- **CON-005**：收藏/已购列表按全量快照处理；不实现分页。
- **GUD-001**：遵循 raw -> projection、`response_id` 溯源、`db_created_at` / `db_updated_at` 约定。
- **GUD-002**：复用 `export_runtime.http`、`app.credential_guard`、`app.context.run_action`，不在 exporter 里复制 CLI/投影逻辑。
- **GUD-003**：单文件 < 1000 行，不使用 emoji；新增平台模块保持与 `v2ex` / `netease` 相同的目录风格。

## 实施步骤

### 阶段 1：数据模型与编号解析

完成标准：迁移可重复执行，schema 测试通过，编号解析有单元测试。

| Task     | Status  | Description | Verification Steps | Date |
| -------- | ------- | ----------- | ------------------ | ---- |
| TASK-001 | Completed | 新增 `src/db/migrations/008_dlsite.sql`：创建 `dlsite_favorite`、`dlsite_bought`、`dlsite_product` 三张 STRICT 表及 `idx_dlsite_product_maker`、`idx_dlsite_product_regist_date`；更新 `tests/test_db_schema.py`、`tests/test_projection_schema.py` 的 `user_version=8`、表/索引/平台时间列断言。 | `PYTHONPATH=src pytest tests/test_db_schema.py tests/test_projection_schema.py -q` | 2026-12-05 |

#### TASK-001 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 新增 DLsite 三张投影表迁移，并把 schema 断言的 `user_version` 提升到 8。
- **逻辑变更**:
  - **新增**: `008_dlsite.sql` 创建收藏、已购两张来源关系表和共享作品详情表；详情表按投影层约定带 JSON 校验列、公共溯源列和 maker/regist_date 索引。
  - **修改**: schema 测试登记三张新表、两个索引及 `regist_date`/`update_date` 平台时间列，`user_version` 断言改为 8。
- **相关代码**: `src/db/migrations/008_dlsite.sql`、`tests/test_db_schema.py`、`tests/test_projection_schema.py`
- **验证结果**: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_db_schema.py tests/test_projection_schema.py -q`，19 passed。
| TASK-002 | Completed | 新增 `src/dlsite/__init__.py`、`src/dlsite/api_endpoints.py`、`src/dlsite/entity.py`：定义 URL、超时、`WORKNO_RE = ^[A-Z]{2}\d{5,10}$`、`normalize_workno`、`parse_workno_payload(payload, key)`、`parse_product_payload(payload, workno)` 及 `DlsiteResponseError` / `DlsiteProductNotFound`；在 `tests/test_dlsite.py` 覆盖 RJ/VJ、小写、重复、非法项、空详情、编号不匹配。 | `PYTHONPATH=src pytest tests/test_dlsite.py -q` | 2026-12-05 |

#### TASK-002 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 建立 DLsite 平台包，完成 URL/endpoint 常量、作品号归一化及列表/详情响应校验。
- **逻辑变更**:
  - **新增**: `api_endpoints.py` 集中上游路径、超时、Cookie 域名与 raw endpoint 名；`entity.py` 提供 `normalize_workno`、`parse_workno_payload`、`parse_product_payload`，用 `DlsiteResponseError` / `DlsiteProductNotFound` 区分结构错误与空详情。
  - **修改**: 无。
- **相关代码**: `src/dlsite/api_endpoints.py`、`src/dlsite/entity.py`、`tests/test_dlsite.py`
- **验证结果**: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_dlsite.py -q`，29 passed；ruff check/format 通过。

### 阶段 2：投影层

完成标准：`rebuild_platform('dlsite')` 可从 raw 重放三张表，幂等且坏响应按约定回滚。

| Task     | Status  | Description | Verification Steps | Date |
| -------- | ------- | ----------- | ------------------ | ---- |
| TASK-003 | Completed | 新增 `src/db/projections/dlsite.py`：删除顺序 `dlsite_favorite` -> `dlsite_bought` -> `dlsite_product`；回放 `dlsite.favorites` -> `dlsite.bought` -> `dlsite.product`；实现关系 upsert、详情字段映射、空详情 `SkipResponse`、`known_product_ids`；在 `src/db/projections/__init__.py` 注册 `dlsite`。新增 `tests/test_projection_dlsite.py` 覆盖字段映射、JSON 列、幂等、空详情、坏响应回滚、`response_id` 守卫、`known_product_ids`。 | `PYTHONPATH=src pytest tests/test_projection_dlsite.py tests/test_projection_base.py -q` | 2026-12-05 |

#### TASK-003 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 实现 DLsite raw 回放投影，并把 `dlsite` 注册进 `SUPPORTED_PLATFORMS`。
- **逻辑变更**:
  - **新增**: `db/projections/dlsite.py` 按固定顺序回放收藏、已购和详情；关系行独立记录来源 `response_id`；详情表映射标量字段并把 images/ranks/rating 等嵌套字段合并为 JSON 列；`known_product_ids` 供详情剪枝。
  - **修改**: `db/projections/__init__.py` 注册 `dlsite`，使 `--db-only` 和 `db rebuild dlsite` 可用。
- **相关代码**: `src/db/projections/dlsite.py`、`src/db/projections/__init__.py`、`tests/test_projection_dlsite.py`
- **验证结果**: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_projection_dlsite.py tests/test_projection_base.py -q`，17 passed；ruff check/format 通过。

### 阶段 3：抓取与编排

完成标准：收藏/已购/详情三个 endpoint 正常记录 raw；exporter 能去重、剪枝、隔离失败并在 429 时停止。

| Task     | Status  | Description | Verification Steps | Date |
| -------- | ------- | ----------- | ------------------ | ---- |
| TASK-004 | Completed | 新增 `src/dlsite/client.py`：`DlsiteClient` 读取 `dlsite.com` Cookie、设置 UA/语言、挂 429/5xx Retry；在 `src/app/credential_guard.py` 增加 `probe_dlsite_credentials`（`/home/mypage/` 302 到 `/regist/user` 判 invalid，200 判 valid，403/网络判 unknown）；在 `tests/test_credential_guard.py` 补 valid/invalid/unknown/缺 Cookie 用例。 | `PYTHONPATH=src pytest tests/test_credential_guard.py -q` | 2026-12-05 |

#### TASK-004 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 增加 DLsite Cookie 客户端与登录验活探针。
- **逻辑变更**:
  - **新增**: `dlsite/client.py` 从 cookies.txt 取 `www.dlsite.com`/`dlsite.com` Cookie，设置桌面 UA 和 `Accept-Language`，并对 429/5xx 做 5 次退避重试；`probe_dlsite_credentials` 用 `/home/mypage/` 的不跟随跳转响应判断登录态。
  - **修改**: `app/credential_guard.py` 接入新客户端与探针；缺 Cookie 判 invalid，配置缺失抛 `ClickException`，403/网络异常判 unknown。
- **相关代码**: `src/dlsite/client.py`、`src/app/credential_guard.py`、`tests/test_credential_guard.py`
- **验证结果**: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_credential_guard.py -q`，75 passed；ruff check/format 通过。
| TASK-005 | Completed | 新增 `src/dlsite/library.py`：`get_favorite_worknos`、`get_bought_worknos`、`get_product`；分别使用 endpoint `dlsite.favorites`、`dlsite.bought`、`dlsite.product`；非 200 调用 `raise_for_status()`，429 抛 `DlsiteRateLimited`，200 非法 JSON/结构抛 `DlsiteResponseError`；在 `tests/test_dlsite.py` 补 endpoint 与抓取用例，在 `tests/test_raw_platforms.py` 补三个 endpoint 断言。 | `PYTHONPATH=src pytest tests/test_dlsite.py tests/test_raw_platforms.py -q` | 2026-12-05 |

#### TASK-005 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 实现收藏、已购、详情三个抓取入口，并统一记录 raw endpoint。
- **逻辑变更**:
  - **新增**: `dlsite/library.py` 通过 `export_runtime.http.get` 抓取并记录三个 endpoint；429 抛 `DlsiteRateLimited`，其他非 200 调用 `raise_for_status()`，200 但 JSON/结构非法抛 `DlsiteResponseError`。
  - **修改**: `tests/test_dlsite.py` 增加抓取行为用例，`tests/test_raw_platforms.py` 增加三个 endpoint 名断言。
- **相关代码**: `src/dlsite/library.py`、`tests/test_dlsite.py`、`tests/test_raw_platforms.py`
- **验证结果**: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_dlsite.py tests/test_raw_platforms.py -q`，65 passed；ruff check/format 通过。
| TASK-006 | Completed | 新增 `src/dlsite/exporter.py` 的 `sync(force=False)`：抓两个来源、收藏优先去重、按 `known_product_ids` 跳过已知、逐条抓详情、429 立即停止、连续 10 次失败停止、单条失败 `mark_run_partial()` 后继续；在 `tests/test_dlsite.py` 覆盖两来源去重、跳过已知、`--force`、单条失败、429、连续失败、两来源都失败。 | `PYTHONPATH=src pytest tests/test_dlsite.py -q` | 2026-12-05 |

#### TASK-006 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 实现 DLsite 同步编排：两个列表来源合并去重，详情按投影剪枝后逐条抓取。
- **逻辑变更**:
  - **新增**: `dlsite/exporter.py` 收藏优先去重；默认用 `known_product_ids` 跳过已入库详情，`--force` 时重新抓取；单条失败标记 partial 后继续，429 立即停止，连续 10 次失败停止；两个列表都失败时抛错让 run 记为 failed。
  - **修改**: `tests/test_dlsite.py` 增加 exporter 编排与失败隔离用例。
- **相关代码**: `src/dlsite/exporter.py`、`tests/test_dlsite.py`
- **验证结果**: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_dlsite.py -q`，46 passed；ruff check/format 通过。

### 阶段 4：CLI、文档与全量验证

完成标准：命令契约正确，文档同步，全量测试和 ruff 通过。

| Task     | Status  | Description | Verification Steps | Date |
| -------- | ------- | ----------- | ------------------ | ---- |
| TASK-007 | Completed | 在 `src/app/cli.py` 注册 `dlsite` 子命令：必须 `--db-only`，调用 `probe_dlsite_credentials` 和 `run_action('dlsite','sync',None, ...)`；在 `tests/test_cli_db.py` 覆盖必须 db-only、operation/scope/status、`--force` 传递。 | `PYTHONPATH=src pytest tests/test_cli_db.py -q -k dlsite` | 2026-12-05 |

#### TASK-007 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 注册 `ownlog --db-only dlsite [--force]`，接入登录验活与 `dlsite/sync` 运行记录。
- **逻辑变更**:
  - **新增**: `app/cli.py` 的 `dlsite` 子命令；强制要求 `--db-only`，通过 `run_with_credential_guard` 调用 `probe_dlsite_credentials`，再以 `platform='dlsite'`、`operation='sync'`、`scope=None` 执行 `run_action`。
  - **修改**: `tests/test_cli_db.py` 增加必须 db-only、`--force` 传递、run 字段与 `db rebuild dlsite` 幂等用例。
- **相关代码**: `src/app/cli.py`、`tests/test_cli_db.py`
- **验证结果**: `PYTHONPATH=src .venv/bin/python -m pytest tests/test_cli_db.py -q -k dlsite`，4 passed；ruff check/format 通过。
| TASK-008 | Completed | 同步文档：`README.md` 模块列表和用法示例；`AGENTS.md` 的模块列表、CLI 契约、环境变量、增量行为、测试状态、非目标；`docs/usages/README.md` 的命令索引和 COOKIES 说明；新增 `docs/usages/dlsite.md`；`docs/design/projection-layer.md` 增加 3.11 节、时间列、回放顺序、`008_dlsite.sql` 和 `user_version=8`；`docs/design/incremental-pruning.md` 增加 DLsite 小节和 known 表行。 | `test -f docs/usages/dlsite.md && rg -n "dlsite" README.md AGENTS.md docs/usages/README.md docs/usages/dlsite.md docs/design/projection-layer.md docs/design/incremental-pruning.md` | 2026-12-05 |

#### TASK-008 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 同步 README、AGENTS、命令用法页和两份设计文档，补齐 DLsite 的公开契约与内部约定。
- **逻辑变更**:
  - **新增**: `docs/usages/dlsite.md` 记录参数、凭证、抓取范围、三张表、raw endpoint、增量限制和查询示例。
  - **修改**: README 模块列表与示例；AGENTS 的模块/CLI/环境变量/增量/测试/非目标；usages 索引、COOKIES 与 db-only 说明；projection-layer 增加 3.11 节、时间列、回放顺序和 `008_dlsite.sql`/`user_version=8`；incremental-pruning 增加 known 行和 DLsite 详情剪枝小节。
- **相关代码**: `README.md`、`AGENTS.md`、`docs/usages/README.md`、`docs/usages/dlsite.md`、`docs/design/projection-layer.md`、`docs/design/incremental-pruning.md`
- **验证结果**: `test -f docs/usages/dlsite.md && rg -n "dlsite" ...` 命中全部目标文件。
| TASK-009 | Completed | 全量校验：运行 ruff 与全量测试；有 Cookie 的环境手工跑一轮 `ownlog --db-only dlsite`，检查 raw/投影计数、`sync_run.status`、没有 Markdown 写入。 | `ruff check src tests && ruff format --check src tests && PYTHONPATH=src pytest tests -q`；手工 smoke 见 TEST-008。 | 2026-12-05 |

#### TASK-009 执行记录
- **状态**: 已完成（2026-12-05）
- **变更摘要**: 跑通 ruff、全量测试和真实 DLsite smoke；smoke 发现并修复了空详情占满连续失败阈值、导致后续编号被饿死的问题。
- **逻辑变更**:
  - **新增**: exporter 对 `DlsiteProductNotFound` 单独处理：空详情只标记 partial，不计入连续失败次数；补回归测试覆盖 12 个连续空详情后仍会处理后续编号。
  - **修改**: 设计文档、AGENTS、用法页和增量剪枝文档补充“空详情不计入连续失败阈值”的约束；设计文档状态改为 `已实现`，计划 front matter 改为 `Completed`。
- **相关代码**: `src/dlsite/exporter.py`、`tests/test_dlsite.py`、`docs/design/dlsite-library-ingest.md`、`AGENTS.md`、`docs/usages/dlsite.md`、`docs/design/incremental-pruning.md`
- **验证结果**: `ruff check src tests`、`ruff format --check src tests` 通过；`PYTHONPATH=src pytest tests -q` 为 618 passed、2 skipped。使用仓库根目录 `cookies.txt` 真实执行 `ownlog --cookies-file ./cookies.txt --db-only dlsite`：首轮收藏 68、已购 75、去重 142、详情请求 142，得到 `dlsite_favorite=68`、`dlsite_bought=75`、`dlsite_product=120`；第二轮跳过已知 120、只请求 22 个空详情，投影行数不变；`--force` 重新请求全部 142 个详情，行数仍为 120；四轮 `sync_run.status` 均为预期的 `partial`（22 个作品已下架/返回空数组），未生成 Markdown。

## 涉及文件

- **FILE-001**：`src/db/migrations/008_dlsite.sql` — 三张 DLsite 投影表和索引。
- **FILE-002**：`src/dlsite/__init__.py` — 平台包。
- **FILE-003**：`src/dlsite/api_endpoints.py` — URL、超时、编号正则。
- **FILE-004**：`src/dlsite/entity.py` — 编号归一化与响应校验。
- **FILE-005**：`src/dlsite/client.py` — Cookie、Session、Retry。
- **FILE-006**：`src/dlsite/library.py` — 收藏/已购/详情抓取。
- **FILE-007**：`src/dlsite/exporter.py` — `sync(force=False)` 编排。
- **FILE-008**：`src/db/projections/dlsite.py` — raw 回放与投影 upsert。
- **FILE-009**：`src/db/projections/__init__.py` — 注册 `dlsite`。
- **FILE-010**：`src/app/cli.py` — `dlsite` 子命令。
- **FILE-011**：`src/app/credential_guard.py` — `probe_dlsite_credentials`。
- **FILE-012**：`tests/test_dlsite.py` — 解析、抓取、exporter 测试。
- **FILE-013**：`tests/test_projection_dlsite.py` — 投影测试。
- **FILE-014**：`tests/test_db_schema.py` — `user_version` 8。
- **FILE-015**：`tests/test_projection_schema.py` — 表、索引、平台时间列。
- **FILE-016**：`tests/test_credential_guard.py` — 登录验活。
- **FILE-017**：`tests/test_cli_db.py` — CLI 契约。
- **FILE-018**：`tests/test_raw_platforms.py` — 三个 raw endpoint。
- **FILE-019**：`README.md` — 模块列表与用法。
- **FILE-020**：`AGENTS.md` — 内部契约。
- **FILE-021**：`docs/usages/README.md` — 命令索引与 COOKIES。
- **FILE-022**：`docs/usages/dlsite.md` — 新用法页。
- **FILE-023**：`docs/design/projection-layer.md` — 3.11 节与迁移表。
- **FILE-024**：`docs/design/incremental-pruning.md` — DLsite 剪枝说明。

## 测试与验证

- **TEST-001**：`PYTHONPATH=src pytest tests/test_db_schema.py tests/test_projection_schema.py -q` 通过，`user_version=8`。
- **TEST-002**：`PYTHONPATH=src pytest tests/test_dlsite.py -q` 通过，覆盖编号解析、三个 endpoint、exporter 编排。
- **TEST-003**：`PYTHONPATH=src pytest tests/test_projection_dlsite.py -q` 通过，覆盖字段映射、幂等、空详情、坏响应回滚。
- **TEST-004**：`PYTHONPATH=src pytest tests/test_credential_guard.py -q` 通过，覆盖 200/302/403/缺 Cookie。
- **TEST-005**：`PYTHONPATH=src pytest tests/test_cli_db.py -q -k dlsite` 通过。
- **TEST-006**：`PYTHONPATH=src pytest tests/test_raw_platforms.py -q` 通过。
- **TEST-007**：`ruff check src tests && ruff format --check src tests` 通过。
- **TEST-008**：有 Cookie 的环境执行 `ownlog --db-only dlsite`，确认：
  - `dlsite_favorite` / `dlsite_bought` 行数与接口返回一致；
  - `dlsite_product` 覆盖全部未失败编号；
  - `sync_run.status` 为 `success` 或预期的 `partial`；
  - 没有生成 Markdown/索引文件；
  - 再跑一次时已知详情被跳过，`--force` 会重新抓取。

## 风险与遗留

- **RISK-001**：DLsite 内部 AJAX 接口可能变更；raw 保留，修好解析后可 `db rebuild dlsite`。
- **RISK-002**：Cloudflare/Cookie 过期会导致 403 或空列表；登录验活只能把明确 302 判为失效，403 判 unknown。
- **RISK-003**：`boughts` 无分页字段，按全量快照假设；若上游改为分页，会漏旧购买。
- **RISK-004**：每条详情一个请求，首轮可能较慢并触发 429；本轮停止、下轮继续。
- **RISK-005**：默认不刷新已入库详情，价格/评分会过期；需要 `--force`。
- **RISK-006**：不做删除检测，取消收藏/退款后关系行保留。
- **RISK-007**：作品号与请求不一致（语言版/换号）会按失败处理，可能每轮重试；后续可加别名表。
- **RISK-008**：本阶段没有 Markdown/索引，Obsidian 导出留到后续。
