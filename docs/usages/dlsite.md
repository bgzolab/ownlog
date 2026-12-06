# dlsite

把当前登录账号的 DLsite 收藏、已购作品编号和作品详情写入数据库。该命令只支持
`--db-only`，不生成 Markdown 和索引。

## 用法

```shell
ownlog [全局参数] --db-only dlsite [--force]
```

## 参数

| 参数 | 必需 | 说明 |
| --- | --- | --- |
| `--force` | 否 | 忽略详情剪枝，重新抓取全部作品详情 |

`--db-only` 是全局参数，必须写在 `dlsite` 前面。非 db-only 调用会报
`dlsite requires --db-only` 并退出 2。

## 凭证

需要 `www.dlsite.com` / `dlsite.com` 域的登录 Cookie。Cookie 来自 Netscape 格式的
`cookies.txt`：

- 默认读取环境变量 `COOKIES` 指向的文件；
- 可用全局 `--cookies-file` 覆盖。

命令先请求 `/home/mypage/` 验活。未登录时 DLsite 的收藏/已购接口也会返回 200 空数组，
所以不能把空列表当成“账号没有数据”。只有跳转到 `/regist/user` 或
`login.dlsite.com` 才判为凭证失效并跳过本轮；403、5xx 和网络异常判为无法确认，
打印提示后继续。

```shell
ownlog --cookies-file ./cookies.txt --db-only dlsite
```

## 抓取范围

1. `/home/load/favorite/product`：当前收藏的作品编号。
2. `/home/load/bought/product`：当前已购的作品编号。
3. 收藏优先合并两个来源并按作品号去重。
4. 对尚未入库的编号逐条请求 `/home/api/=/product.json?workno=<workno>`。

收藏和已购接口没有分页参数，按全量快照处理。任一列表接口失败只把本次 run 标记为
`partial`，另一个来源仍会处理；两个列表都失败时命令报错，run 为 `failed`。

## 数据表

| 表 | 内容 |
| --- | --- |
| `dlsite_favorite` | 收藏关系，主键 `workno` |
| `dlsite_bought` | 已购关系，主键 `workno` |
| `dlsite_product` | 作品详情，主键 `workno` |

`workno` 保留原始大写编号（`RJ...` / `VJ...`）。两张关系表不建到 `dlsite_product`
的外键：编号先到，详情可能抓取失败或作品已下架。详情表的嵌套字段按投影层约定落
JSON 列（`genres_json`、`creaters_json`、`images_json`、`ranks_json`、`rating_json` 等），
未落列的字段仍可从 raw 层读取。

raw endpoint：

- `dlsite.favorites`
- `dlsite.bought`
- `dlsite.product`

## 增量与限制

- 默认跳过 `dlsite_product` 已存在的作品；`--force` 重新抓取全部详情。详情剪枝不把
  run 标记为 `partial`，因为列表本身仍然完整。
- 单条详情失败只跳过该作品并标记 `partial`，下一轮自动重试。
- 详情接口 429 会立即停止本轮剩余请求；连续 10 个非空详情失败也会停止，避免坏
  Cookie 或风控页产生数百次无效请求。返回 `[]` 的已下架作品不计入该阈值，否则固定
  缺失的编号会占满失败次数，导致后面的待抓作品永远轮不到。
- 不做删除检测：取消收藏或退款后，关系行仍保留。
- 作品号与请求编号不一致（语言版/换号）按失败处理，可能每轮重试。
- 不保存价格历史；价格、评分和排名只在 `--force` 重抓时刷新。
- `--db-only` 抓取结束后自动执行 `db rebuild dlsite`。投影失败时 run 标记为
  `partial`，raw 保留，可稍后手工重建。

## 示例

```shell
ownlog --cookies-file ./cookies.txt --db-only dlsite
ownlog --cookies-file ./cookies.txt --db-only dlsite --force
ownlog --db data/eto.db db rebuild dlsite
```

常用查询：

```sql
SELECT count(*) FROM dlsite_favorite;
SELECT count(*) FROM dlsite_bought;
SELECT workno, work_name, maker_name, price FROM dlsite_product
ORDER BY regist_date DESC LIMIT 20;
```

## 相关

- 设计：[docs/design/dlsite-library-ingest.md](../design/dlsite-library-ingest.md)
- 投影层：[docs/design/projection-layer.md](../design/projection-layer.md)
- 增量剪枝：[docs/design/incremental-pruning.md](../design/incremental-pruning.md)
- 数据库维护：[db.md](./db.md)

[返回命令索引](./README.md)
