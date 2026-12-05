---
status: 已实现
created: 2026-12-05
modified: 2026-12-05
tags: [feature, data]
---

# DLsite 收藏与已购作品入库设计

- Status: 已实现
- Date: 2026-12-05
- Related: [projection-layer.md](projection-layer.md)、[raw-response-layer.md](raw-response-layer.md)、[incremental-pruning.md](incremental-pruning.md)

## 背景与目标

DLsite 的收藏（favorites）和已购作品（boughts）都没有公开 API。登录后页面通过两个 AJAX 接口取作品编号：

- `GET https://www.dlsite.com/home/load/favorite/product` 返回 `favorites`；
- `GET https://www.dlsite.com/home/load/bought/product` 返回 `boughts`。

两个接口都只返回作品编号，不包含标题、社团、价格等元数据。作品详情需要按编号逐条请求：

- `GET https://www.dlsite.com/home/api/=/product.json?workno=<workno>`

本阶段只做入库：把编号和详情写入 raw 层与投影表，不生成 Markdown 或索引。

目标：

- 新增 `ownlog --db-only dlsite`，一次抓取收藏与已购两个来源；
- 对当前收藏/已购中尚未入库的作品编号抓取详情；
- 新增两张来源关系表和一张共享作品实体表；
- 支持 `--force` 重新抓取全部详情；
- 凭证失效、详情失败、限流按仓库现有约定处理；
- 补测试和文档。

非目标：

- 不导出 Markdown，不写索引；
- 不做删除检测；取消收藏/退款后的关系行保留；
- 不保存价格历史；只有 `--force` 重抓时 raw 才会追加新响应；
- 不处理 `rentals`、`dlsite_gifts`、`myrates`；
- 不做多账号、自动登录、验证码或 Cloudflare 绕过；
- 不做定时调度、价格监控或 Telegram 通知；
- 不把 `product.json` 的全部字段铺成列，未落列字段留在 raw。

## 范围

- 包含：
  - `/home/load/favorite/product` 与 `/home/load/bought/product` 的编号抓取；
  - 新增 raw endpoint `dlsite.favorites`、`dlsite.bought`、`dlsite.product`；
  - 新增投影表 `dlsite_favorite`、`dlsite_bought`、`dlsite_product`；
  - `ownlog --db-only dlsite [--force]`；
  - 登录验活、详情剪枝、失败隔离、限流停止；
  - `ownlog db rebuild dlsite`；
  - 测试与文档同步。
- 不包含：
  - Markdown/索引导出；
  - 删除检测、多账号；
  - 已购接口中的 `rentals`、`dlsite_gifts`、`myrates`；
  - 价格历史、自动刷新、定时任务；
  - 商品 HTML 页面解析；
  - 批量详情接口的二次合并。

## 方案设计

### 1. CLI 契约

新增：

```shell
ownlog --db-only dlsite [--force]
```

规则：

- 必须与 `--db-only` 一起使用；否则抛出 `click.UsageError('dlsite requires --db-only')`。
- 不需要 `-o` / `-t`，不写 Markdown，不写索引。
- 一次运行同时抓收藏与已购；两者共用同一份作品详情。
- `--force` 关闭详情剪枝，重新抓取全部作品详情；收藏/已购列表本来每轮都抓。
- `sync_run.platform = 'dlsite'`，`operation = 'sync'`，`scope = None`。
- `ownlog db rebuild dlsite` 通过现有 `SUPPORTED_PLATFORMS` 注册后可用。

### 2. 凭证与客户端

新增 `src/dlsite/client.py`：

- Cookie 域名：`('www.dlsite.com', 'dlsite.com')`，`dedupe_by_name=True`。
- 请求头：`Cookie`、桌面浏览器 `User-Agent`、`Accept-Language`。
- `requests.Session` 挂 `Retry(total=5, connect=5, read=5, other=5, backoff_factor=1, status_forcelist=[429,500,502,503,504])`。
- 所有请求显式设置超时（30 秒）。

登录验活：`GET https://www.dlsite.com/home/mypage/`，`allow_redirects=False`。

| 结果 | 判定 |
| --- | --- |
| 200 | valid |
| 301/302/303/307/308，Location 含 `/regist/user` 或 `login.dlsite.com` | invalid |
| 401 | invalid |
| 403 / 5xx / 网络异常 | unknown |
| 其他 | unknown |

必须做登录验活的原因：未登录时收藏和已购接口也返回 `200` + 空数组，不能把“空数组”当成“账号没有收藏”。

### 3. 抓取流程

```text
client = DlsiteClient()
connection = get_database()

favorites = fetch_list(dlsite.favorites, 'favorites')   # HTTP/JSON 失败单独隔离
boughts   = fetch_list(dlsite.bought, 'boughts')
if 两个来源都失败:
    raise RuntimeError('DLsite 收藏与已购接口均失败')

worknos = 收藏优先、按出现顺序去重
known = set() if force else known_product_ids(connection)
pending = [workno for workno in worknos if workno not in known]

print(收藏数、已购数、去重后数量、跳过已知数量、待抓数量)

consecutive_failures = 0
for workno in pending:
    try:
        product = get_product(workno, client)
    except DlsiteRateLimited:
        mark_run_partial()
        print('详情接口限流，停止本轮，剩余留待下一轮')
        break
    except Exception as exc:
        mark_run_partial()
        print(f'Skip DLsite product {workno}: {exc}')
        consecutive_failures += 1
        if consecutive_failures >= 10:
            print('连续 10 个详情抓取失败，停止本轮')
            break
        continue
    consecutive_failures = 0
    print(f'Done: {product.work_name} ({workno})')
```

说明：

- 收藏和已购分别抓取；一个来源失败只标记 `partial`，另一个来源仍继续处理。
- 关系行先由 raw 回放写入，所以即使详情抓取失败，“收藏/已购过该作品”这个事实仍会保留。
- 详情按作品号去重后逐条抓取；同一作品同时出现在收藏和已购中只抓一次。
- 429 立即停止本轮剩余详情，避免对着限流端点继续打请求；未完成部分下一轮继续。
- 连续 10 个非 429 失败也停止本轮，避免坏 Cookie/风控页导致数百次无效请求。
- 单条 404/空数组/JSON 异常只跳过该作品并标记 `partial`，不中断整批。
- 返回 `[]` 的已下架作品是稳定的单条结果，不计入连续失败阈值。否则固定缺失编号会在
  每轮开头占满 10 次阈值，后面的待抓编号永远轮不到。

### 4. 数据模型

新增迁移 `008_dlsite.sql`：

```sql
CREATE TABLE dlsite_favorite (
    workno TEXT PRIMARY KEY,
    response_id INTEGER NOT NULL REFERENCES sync_response(id),
    db_created_at TEXT NOT NULL,
    db_updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE dlsite_bought (
    workno TEXT PRIMARY KEY,
    response_id INTEGER NOT NULL REFERENCES sync_response(id),
    db_created_at TEXT NOT NULL,
    db_updated_at TEXT NOT NULL
) STRICT;

CREATE TABLE dlsite_product (
    workno TEXT PRIMARY KEY,
    work_name TEXT NOT NULL DEFAULT '',
    work_name_kana TEXT NOT NULL DEFAULT '',
    work_name_masked TEXT NOT NULL DEFAULT '',
    work_type TEXT NOT NULL DEFAULT '',
    work_type_string TEXT NOT NULL DEFAULT '',
    site_id TEXT NOT NULL DEFAULT '',
    work_category TEXT NOT NULL DEFAULT '',
    age_category INTEGER NOT NULL DEFAULT 0,
    age_category_string TEXT NOT NULL DEFAULT '',
    sex_category INTEGER NOT NULL DEFAULT 0,
    maker_id TEXT NOT NULL DEFAULT '',
    maker_name TEXT NOT NULL DEFAULT '',
    maker_name_en TEXT NOT NULL DEFAULT '',
    circle_id TEXT,
    brand_id TEXT,
    series_id TEXT,
    series_name TEXT,
    price INTEGER NOT NULL DEFAULT 0,
    official_price INTEGER NOT NULL DEFAULT 0,
    price_without_tax INTEGER NOT NULL DEFAULT 0,
    official_price_without_tax INTEGER NOT NULL DEFAULT 0,
    discount_rate INTEGER,
    is_discount INTEGER NOT NULL DEFAULT 0 CHECK (is_discount IN (0, 1)),
    campaign_end_date TEXT,
    on_sale INTEGER NOT NULL DEFAULT 0 CHECK (on_sale IN (0, 1)),
    regist_date TEXT,
    update_date TEXT,
    file_type TEXT NOT NULL DEFAULT '',
    file_type_string TEXT NOT NULL DEFAULT '',
    contents_file_size INTEGER NOT NULL DEFAULT 0,
    content_count INTEGER NOT NULL DEFAULT 0,
    intro_s TEXT NOT NULL DEFAULT '',
    options TEXT NOT NULL DEFAULT '',
    product_dir TEXT NOT NULL DEFAULT '',
    genres_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(genres_json)),
    creaters_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(creaters_json)),
    platform_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(platform_json)),
    images_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(images_json)),
    ranks_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(ranks_json)),
    rating_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(rating_json)),
    editions_json TEXT NOT NULL DEFAULT '[]' CHECK (json_valid(editions_json)),
    translation_json TEXT NOT NULL DEFAULT '{}' CHECK (json_valid(translation_json)),
    response_id INTEGER NOT NULL REFERENCES sync_response(id),
    db_created_at TEXT NOT NULL,
    db_updated_at TEXT NOT NULL
) STRICT;

CREATE INDEX idx_dlsite_product_maker
    ON dlsite_product(maker_id);

CREATE INDEX idx_dlsite_product_regist_date
    ON dlsite_product(regist_date);
```

设计说明：

- `dlsite_favorite` / `dlsite_bought` 是来源关系表，主键都是作品号；同一作品可以同时出现在两张表。
- 关系表不建到 `dlsite_product` 的外键：编号先到，详情可能抓取失败或作品已下架。
- `dlsite_product` 是共享作品实体；主键 `workno` 保留原始编号（`RJ...` / `VJ...`）。
- 平台时间 `regist_date`、`update_date` 原样保留为 `TEXT`。
- 嵌套字段按投影层约定落 JSON 列；不复制整份 raw JSON。
- `ranks_json` 合并 `rank_total` / `rank_year` / `rank_month` / `rank_week` / `rank_day` 及各自日期。
- `rating_json` 合并 `rate_average_star` 与 `rate_count_detail`。
- `images_json` 合并 `image_main`、`image_thumb`、`image_samples`。
- 其余列表/对象字段（`genres`、`creaters`、`platform`、`editions`、`translation_info`）原样落 JSON。
- 不落 `locale_price`、`currency_price`、`work_options` 等大字段；需要时从 raw 取。

### 5. 投影重建

新增 `src/db/projections/dlsite.py`：

- `FAVORITES_ENDPOINT = 'dlsite.favorites'`
- `BOUGHT_ENDPOINT = 'dlsite.bought'`
- `PRODUCT_ENDPOINT = 'dlsite.product'`
- 删除顺序：`dlsite_favorite`、`dlsite_bought`、`dlsite_product`。
- 回放顺序：`dlsite.favorites` -> `dlsite.bought` -> `dlsite.product`。
- 收藏回放：读取 `payload['favorites']`；必须是字符串数组；每个编号归一化为大写并 upsert 关系行。
- 已购回放：读取 `payload['boughts']`；规则同上。
- 详情回放：payload 必须是数组；空数组 `[]` 用 `SkipResponse` 跳过并计入 `skipped`；非空时取第一项，校验 `workno` 后 upsert 实体。
- `known_product_ids(connection)` 返回 `dlsite_product` 中已有的全部 `workno`，供详情剪枝使用。
- 顶层结构错误（不是 dict、`favorites`/`boughts` 不是数组、详情项缺少 `workno`）抛 `ProjectionError`，整个 `dlsite` 投影回滚。
- 单个编号格式非法也抛 `ProjectionError`：编号是核心数据，格式变化需要显式暴露。

### 6. 字段映射

详情映射使用原始 key，缺省值按列默认值处理：

| 列 | 来源 |
| --- | --- |
| `work_name` / `work_name_kana` / `work_name_masked` | 同名 key |
| `work_type` / `work_type_string` | 同名 key |
| `site_id` / `work_category` | 同名 key |
| `age_category` / `age_category_string` / `sex_category` | 同名 key |
| `maker_id` / `maker_name` / `maker_name_en` | 同名 key |
| `circle_id` / `brand_id` / `series_id` / `series_name` | 同名 key，缺失为 `NULL` |
| `price` / `official_price` / `price_without_tax` / `official_price_without_tax` | 同名 key |
| `discount_rate` / `campaign_end_date` | 同名 key，缺失为 `NULL` |
| `is_discount` | `is_discount_work` 转 0/1 |
| `on_sale` | `on_sale` 转 0/1 |
| `regist_date` / `update_date` | 同名 key |
| `file_type` / `file_type_string` | 同名 key |
| `contents_file_size` / `content_count` | 同名 key |
| `intro_s` / `options` / `product_dir` | 同名 key |
| `genres_json` | `genres` |
| `creaters_json` | `creaters` |
| `platform_json` | `platform` |
| `images_json` | `image_main` + `image_thumb` + `image_samples` |
| `ranks_json` | `rank_*` 五个名次及日期 |
| `rating_json` | `rate_average_star` + `rate_count_detail` |
| `editions_json` | `editions` |
| `translation_json` | `translation_info` |

### 7. 增量与运行状态

- 每轮都抓收藏和已购列表；列表接口没有分页参数，按全量快照处理。
- 默认跳过 `dlsite_product` 已存在的作品；`--force` 重抓全部详情。
- 详情剪枝不使 run 变成 `partial`：列表完整，跳过只是减少重复请求。
- 收藏或已购接口 HTTP/网络失败：标记 `partial`，继续处理另一个来源。
- 两个列表接口都失败：抛异常，run 为 `failed`。
- 任意详情失败、429、连续 10 次失败：标记 `partial`。
- 列表响应是 200 但 JSON/结构非法：异常向上抛，run 为 `failed`，不重建投影。
- 投影失败由 `run_action` 标记 `partial` 并返回非零退出码；raw 保留，可 `db rebuild dlsite`。
- 不做删除检测：投影回放所有历史收藏/已购响应，取并集；取消收藏或退款后关系行保留。这样也能避免“未登录返回 200 空数组”误清空已有行。

### 8. 文件布局

- `src/dlsite/__init__.py`
- `src/dlsite/api_endpoints.py`：URL、超时、编号正则。
- `src/dlsite/entity.py`：编号归一化、列表/详情响应校验。
- `src/dlsite/client.py`：`DlsiteClient`。
- `src/dlsite/library.py`：收藏/已购/详情抓取。
- `src/dlsite/exporter.py`：`sync(force=False)` 编排。
- `src/db/migrations/008_dlsite.sql`
- `src/db/projections/dlsite.py`
- `src/db/projections/__init__.py`
- `src/app/cli.py`
- `src/app/credential_guard.py`
- `tests/test_dlsite.py`
- `tests/test_projection_dlsite.py`
- `tests/test_db_schema.py`
- `tests/test_projection_schema.py`
- `tests/test_credential_guard.py`
- `tests/test_cli_db.py`
- `tests/test_raw_platforms.py`
- `README.md`
- `AGENTS.md`
- `docs/usages/README.md`
- `docs/usages/dlsite.md`
- `docs/design/projection-layer.md`
- `docs/design/incremental-pruning.md`

## 关键决策

- **DEC-001**：两张来源关系表 + 一张共享作品实体表。理由：同一作品可以同时被收藏和已购；关系表独立记录 `response_id`，未来做删除检测时互不污染。
- **DEC-002**：一个 `dlsite` 命令同时抓收藏和已购。理由：用户明确要求两者都抓；共享详情缓存，不需要额外 flag。
- **DEC-003**：只支持 `--db-only`。理由：本阶段没有 Markdown 输出契约，普通导出模式静默无输出会误导用户。
- **DEC-004**：详情使用 `api/=/product.json?workno=`，不解析商品 HTML。理由：接口返回稳定 JSON，字段远比 HTML 完整；实测支持 `VJ` 和 6/8 位旧编号。
- **DEC-005**：登录验活走 `/home/mypage/` 的 302。理由：未登录时收藏/已购接口返回 200 空数组，无法用接口自身区分“未登录”和“空账号”。
- **DEC-006**：`favorites` / `boughts` 按全量快照处理，不做分页。理由：68 条收藏样本一次返回，且请求没有分页参数；若上游以后分页，再扩展。
- **DEC-007**：支持通用作品号 `[A-Z]{2}\d{5,10}`，不只 `RJ`。理由：真实样本包含 10 个 `VJ` 编号。
- **DEC-008**：默认跳过已入库详情，`--force` 全量刷新。理由：详情请求逐条发出，收藏/已购多时成本高；价格/评分变化需要时用 `--force` 刷新。
- **DEC-009**：详情失败隔离，429 立即停止，连续 10 次失败停止。理由：单条坏作品不应中断整批，坏 Cookie/风控页不应产生数百次无效请求。
- **DEC-010**：不做删除检测，投影保留历史并集。理由：仓库 v1 非目标；同时避免未登录空数组误删已有行。

## 备选方案

- **ALT-001**：单表 `dlsite_work` 加 `is_favorite` / `is_bought` 布尔列。未采用：无法分别记录两个来源的 `response_id`，剪枝和未来删除检测会互相污染。
- **ALT-002**：抓商品 HTML 页面。未采用：DOM 结构变化频繁，新页面已是 Nuxt 组件；JSON 接口字段更全、测试更容易。
- **ALT-003**：使用 `product/info/ajax?product_id=a,b,c` 批量接口。未采用：它缺少 `genres`、`maker_name`、`intro_s` 等条目字段；只拿核心计数不值得引入第二条详情链路。
- **ALT-004**：拆分 `--favorites` / `--bought` 两个 flag。未采用：用户要求两者都抓；一个命令更简单，未来有单独需求再加。
- **ALT-005**：只回放最近一次列表响应，实现“当前收藏”语义。未采用：未登录返回 200 空数组会清空投影；删除检测是后续独立设计。
- **ALT-006**：只处理 `RJ`。未采用：样本已有 `VJ`，过滤会静默丢数据。
- **ALT-007**：新增 `--max-items`。未采用：用户没有要求；429 与连续失败停止已经能控制单轮范围，下一轮可继续。

## 风险与限制

- **RISK-001**：两个 `/load/*/product` 接口是内部 AJAX 接口，上游改路径或响应结构会导致抓取/投影失败；raw 保留，修好解析后可 `db rebuild dlsite`。
- **RISK-002**：未登录时接口返回 200 空数组；登录验活依赖 `/home/mypage/` 的 302，若上游改登录跳转路径，可能误判。届时需要更新 `probe_dlsite_credentials`。
- **RISK-003**：Cloudflare 可能返回 403；验活判 `unknown` 并继续，实际抓取仍可能失败并标记 `partial`/`failed`。需要重新导出含 `__cf_bm` 的 cookies.txt。
- **RISK-004**：`boughts` 未发现分页字段，按全量快照处理；若上游以后分页，会静默漏掉旧购买。届时需要扩展 `parse_workno_payload` 和翻页逻辑。
- **RISK-005**：每条详情一个请求；收藏/已购很多时首轮耗时较长，可能触发 429。429 会停止本轮，剩余下一轮继续。
- **RISK-006**：已入库详情默认不刷新，价格/评分/排名会过期；需要 `--force` 才能更新投影（raw 会追加新响应）。
- **RISK-007**：不做删除检测；取消收藏、退款、换号后旧关系行保留。
- **RISK-008**：`product.json` 返回的作品号如果与请求编号不一致（语言版/换号），当前实现按请求编号校验并判失败，可能每轮重试；需要时再引入编号别名。
- **RISK-009**：未落列字段只能从 raw 查；raw body 是 zlib 压缩，SQL 端不能直接 `json_extract`。
- **RISK-010**：本阶段没有 Markdown/索引；Obsidian 导出是后续工作。

## 验证方式

- **TEST-001**：迁移后 `user_version = 8`，存在三张 DLsite 表和两个索引，所有表为 `STRICT`，公共溯源列完整。
- **TEST-002**：编号解析覆盖 `RJ`、`VJ`、小写、6/8 位、重复、非法项；列表缺键/非数组/非字符串报错。
- **TEST-003**：详情解析覆盖正常、空数组、非数组、缺 `workno`、编号不匹配。
- **TEST-004**：投影重建覆盖收藏/已购关系、详情字段映射、JSON 列、空详情跳过、坏响应回滚、幂等、`response_id` 守卫、`known_product_ids`。
- **TEST-005**：exporter 覆盖两来源去重、收藏优先、跳过已知、`--force` 全量、单条失败继续、429 停止、连续 10 次失败停止、两来源都失败抛错。
- **TEST-006**：CLI 覆盖必须 `--db-only`、`operation='sync'`、`scope=None`、`--force` 传递、`db rebuild dlsite`。
- **TEST-007**：`PYTHONPATH=src pytest tests -q`、`ruff check src tests`、`ruff format --check src tests` 全部通过。
- **TEST-008**：有 Cookie 的环境手工跑 `ownlog --db-only dlsite`，检查收藏/已购/详情计数、`sync_run.status`、Markdown 未写入。
