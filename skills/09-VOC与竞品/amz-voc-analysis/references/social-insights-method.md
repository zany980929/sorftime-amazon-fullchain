# Reddit / Quora 社媒研究方法

## 目标

把 Reddit/Quora 的公开讨论转成可追溯的 VOC 证据，用于动作机会、选品假设、关键词和 Listing 卖点。社媒不代表 Amazon 销量、市场规模或买家总体比例。

## 双数据源

1. **Sorftime**：搜索、帖子问题详情、评论/回答。
2. **Social-Media-Scraper JSON**：导入已采集的 Reddit 公开 DOM 帖子、评论树、subreddit、score、flair、permalink。

第三方扩展不是硬依赖。未安装扩展时仍可用 Sorftime；已有导出文件时可通过 `import_files` 合并。

## 推荐流水线

1. 建立查询矩阵：品牌痛点、产品痛点、购买意图、场景、替代方案、安全/清洗。
2. 每个平台 3–8 个查询，禁止只用一个词下结论。
3. 搜索全部查询后再统一去重，记录 `matched_queries` 与 `query_types`。
4. 用产品词 + 场景词做硬相关性闸门；命中噪声词直接排除。
5. 按 `relevance_score`、互动量和时间排序。
6. 按 subreddit/平台做轮询配额，避免一个社区占满样本。
7. 只对 Top 条目取详情和评论/回答，控制积分。
8. 统计正向/负向方面、愿望、替代动作和购买意图。
9. 输出 JSON + CSV + HTML，并追加证据台账。
10. 记录缺口：样本少、单平台、只有摘要无评论、Quora 不相关。

## 相关性

- 默认要求至少 1 个产品词 + 1 个场景词。
- 出现明确噪声词时排除，即使互动量很高。
- `filter_relevance` 是兼容旧版的词面预筛；新流程使用 `score_item_relevance`。
- Quora 必须看题干和正文；搜索排序不能当相关性。
- 单平台信号不能升级为跨平台共识。

## 计费

以最新 `sorftime-points-pricing` 快照为准：

- 搜索 25 点/次。
- 详情、评论、回答 5 点/次。
- 3 个查询 + 2 个详情 + 1 页评论约 90 点（单平台）；双平台按实际查询数计算。
- 执行前先跑 `research --dry-run`。

## 质量状态

- `INSUFFICIENT`：有效样本 < 5。
- `SINGLE_SOURCE_SIGNAL`：至少 5 条但单平台。
- `MULTI_SOURCE_SIGNAL`：至少 10 条且至少两个平台。
- 任何状态都不等于市场验证通过。

## 输出边界

- `observed`：接口或导入文件直接提供的标题、正文、评论和字段。
- `derived`：去重、相关性、排序、计数、方面和情感聚合。
- `inference`：产品机会假设，必须单独标注。
- `missing`：空数据、接口失败、相关性不足或没有评论正文。
