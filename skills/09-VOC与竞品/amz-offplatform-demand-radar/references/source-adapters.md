# 海外数据源适配器

## 0. Source Health

正式运行前先执行 `scripts/source_health.py`。搜索摘要只有标题/URL/摘要而没有作者或评论树时，只能算发现线索，不能当独立需求证据。输出状态必须为 `READY / DEGRADED / BLOCKED`，并写入 `source_health.json`。

## 1. Brave Search

- `xlsx` 优先读取 `all_query_returns`。
- 核心字段：`platform`、`query`、`title`、`url`、`description`。
- Brave 结果是“发现线索”，不是独立自然表达；没有作者时不能计入作者门槛。
- 同一 URL 被多个查询召回时保留 `matched_queries`。

## 2. Social-Media-Scraper（Reddit）

- 外部 Chrome 扩展，GPL-3.0-only。
- 本 Skill 不复制源码，只读取导出的 JSON/CSV。
- JSON 需保留：`postId`、`commentId`、`parentCommentId`、`depth`、`author`、`createdAt`、`permalink`、`body`。
- CSV 一行一条评论；缺少评论正文的帖子不进入证据统计。
- 不绕过验证码、403/429、登录或私密社区。

## 3. YouTube / TikTok / Instagram / 论坛

第一版：

- 标题、简介、来源 URL、发布时间、场景截图；
- 公开页面人工复核；
- 不承诺全量评论 API；
- 视频播放量只作为传播背景，不能单独定级。

## 4. Quora

可作为补充讨论平台；与 Reddit/论坛同属讨论来源，但不因“多一个平台”自动变 A。

## 5. Google Trends

只做宏观趋势旁证，不参与 A/B/C/D 定级。

## 6. Amazon / 1688

- Amazon：验证市场、现有方案、价格、评论缺口。
- 1688：验证结构、材料、工艺、MOQ、开模和打样。
- 两者都不能反向抬高站外需求等级。
