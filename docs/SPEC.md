# 业务接口与发布契约

`POST /playback` 接收对象。`text` 为查询内容，`context` 包含业务参数，`limit` 限制返回条数。
`session` 与正整数 `turn` 必须一起出现。只有运营角色可以显式回放 `at`。时间为 UTC Unix 秒，区间左闭右开。
请求中的角色字段不参与授权。HTTP 角色由凭证分配，CLI 的 `--role` 由已获本地数据库访问权限的操作员传入。

同一 `session` 内，`turn` 递增的询问视为续查。若本问句是追问（如 `same`、`that`、空查询），
系统沿用上一问已经实际发出字幕包的影片身份，按资产/许可编号在**当前**版本中重新定位该片，
因此馆藏换版、档案号改变后仍指向同一部片；仅凭片名造成的同名片不会被当作已确认影片。
若上一问没有确认任何影片（或该片在本版已撤回、过期、被许可规则挡住），追问不会从片名猜测，
而是明确返回需要澄清或该片不可用。`turn` 的写入按轮次排序：同一会话的追问即使乱序完成，
较早一轮也不会覆盖较晚一轮已确认的影片。

`GET /healthz` 返回健康状态和当前发布游标。`GET /routes` 列出所有路由。
`POST /playback/batch` 接收最多 30 个无会话请求，返回逐条结果与汇总。
`POST /playback/inspect` 返回查询归一、来源、许可过滤、召回和排序的统计，需要运营角色。

## 发布与回滚

`POST /publications` 需要 `expected_cursor`、`effective` 和 `patch`。
`records` 用于全量档案，`changes` 接收包含 `action`、`id`、`at` 的记录级事件。`upsert` 另带 `record`。
档案记录需要 `id`、`label`，可带 `begin`、`until`、`updated`、`text`、`tags`、`roles` 与 `meta`。
发布游标单调递增。SQLite 事务并发比较当前游标。冲突返回 409，运营员可查看 `GET /versions` 后重提。
回滚请求提供 `expected_cursor`、`generation`、`effective`。回滚产生新游标，保留中间发布历史。
回执包含游标、来源摘要、原因码、匹配证据和实际业务行动。需要转人工时 `status` 为 `manual-review`。

## 身份与部署

`OPERATOR_KEY` 提供运营密钥。`READER_KEYS` 为 JSON 对象，键是读取密钥，值形如 `{"id":"reader-01","roles":["membership"]}`。
`--sample` 会加载演示角色和固定时钟，供本机操作。服务接收最大 512 KB 的请求体。持久化文件启用 SQLite WAL。
具体的档案字段、查询、变更与业务状态可以查看本工程自带的数据文件。
