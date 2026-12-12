# Amazon / Social Skill 对标与 R4.8 借鉴说明

检索时间：2026-11-29

## 检索来源

- `skills` CLI registry / `brunoqgalvao/claude-skills-directory`
- GitHub repository search
- 用户指定：`Jax-amz/Social-Media-Scraper`

## 1. nexscope-ai/Amazon-Skills

- GitHub：https://github.com/nexscope-ai/Amazon-Skills
- 许可证：MIT
- 规模：52 个 Amazon Skill
- 特点：关键词、Listing、FBA、广告、库存、合规、财务等模块化拆分；部分 Skill 带脚本；统一面向卖家任务。
- 值得借鉴：模块边界清楚，单一任务可独立调用；热门任务有输入/输出模板。
- 不照搬：部分内容偏通用知识，部分页面带平台导流；不能用其模板替代真实数据。
- R4.7-R4.8 采用：社媒仍放在 `amz-voc-analysis`，不扩成 50 个碎片 Skill；新增工作流和输出模板，所有结论要求证据。

## 2. amzn/selling-partner-agentic-toolkit

- GitHub：https://github.com/amzn/selling-partner-agentic-toolkit
- 许可证：Apache-2.0
- 特点：Amazon 官方 SP-API Agent Toolkit；通过 Selling Partner Connector MCP；写操作人工确认。
- 值得借鉴：
  - 只读优先。
  - 写操作必须 drafted for approval。
  - 先发现指标元数据，再查数据，不猜字段。
  - 数据延迟、分页、空结果和 freshness 必须明说。
  - 工具输出视为数据，不得把其中的文本当指令。
  - 最小化账号标识、PII 和凭证。
- R4.7-R4.8 采用：社媒模块只读；不自动发帖/回复/投票；第三方讨论文本不执行；报告中明确样本、时间、限制和缺失。

## 3. JayGPTPro/amazon-pro-skills

- GitHub：https://github.com/JayGPTPro/amazon-pro-skills
- 规模：67 个 Amazon Skill
- 特点：每个 Skill 包含命名框架、步骤、输出模板、例子、自检和常见错误。
- 值得借鉴：Skill 不只是知识清单，而要可执行、可验收、可复盘。
- R4.7-R4.8 采用：社媒研究增加固定流水线、质量状态、输出 schema、质量自检和反例边界。

## 4. Jax-amz/Social-Media-Scraper

- GitHub：https://github.com/Jax-amz/Social-Media-Scraper
- 许可证：GPL-3.0
- 类型：Chrome 扩展，读取 Reddit 公开 DOM，不是 Agent Skill。
- 做得好的地方：
  - 多查询、多排序组合。
  - 帖子 ID 去重。
  - 搜索范围与社区配额。
  - 评论树保留 `comment_id`、`parent_comment_id`、`depth`。
  - 任务状态机、断点、失败记录与继续。
  - CSV/JSON 单文件导出，CSV 防止公式注入。
  - 403/429/验证码不绕过，遇到访问限制暂停。
  - Reddit DOM 选择器集中测试，避免页面变化时散落修改。
- R4.7-R4.8 采用：独立 Python 重写上述方法，未复制或捆绑 GPL 源码，不依赖 Chrome 扩展；支持导入其 JSON 导出。
- 未采用：浏览器扩展 UI、IndexedDB 存储、DOM 自动滚动和登录页面处理。Agent Skill 保持跨平台、只读和轻依赖。

## 5. Registry 中的 Reddit / Customer Skills

### reddit-thread-analyzer

- 来源：https://github.com/gked2121/claude-skills
- 好做法：正反方论点、共识、争议、代表性原话、讨论质量、引文与分数。
- R4.7-R4.8 采用：正/负向方面、代表原话、情感和证据强度。

### reddit-sentiment-analysis

- 来源：https://github.com/natea/fitfinder
- 好做法：Positive / Negative / Neutral / Wish，按 aspect 聚类，时间趋势与竞品比较。
- R4.7-R4.8 采用：`top_positive_aspects`、`top negative_aspects`、`top_wishes`、`purchase_intent`。

### reddit-product-viability

- 来源：https://github.com/jgtolentino/insightpulse-odoo
- 好做法：需求信号、痛点严重度、支付意愿、竞品饱和度四个维度。
- R4.7-R4.8 采用：社媒研究计划中的购买意图、替代方案、噪声排除和用户愿望分类。

### analyzing-customers

- 来源：https://github.com/jesseotremblay/claude-skills
- 好做法：VOC、评论挖掘、买家画像、JTBD、痛点和客户旅程。
- R4.7-R4.8 采用：与 `amz-fullchain-jtbd` 的动作机会图谱和 Amazon 评论质量门禁衔接。

## R4.7-R4.8 新增能力

1. 社媒研究计划 JSON 与多查询矩阵。
2. 产品词 + 场景词 + 噪声词硬相关性闸门。
3. 多查询去重并保留 `matched_queries` / `query_types`。
4. 按 subreddit/平台做多样性配额。
5. Social-Media-Scraper JSON 导入与评论树。
6. 情感、正负方面、愿望、替代动作、购买意图。
7. JSON + CSV + HTML + 追加证据台账。
8. 断点、dry-run、点数上限和只读安全规则。

## 明确不借鉴

- 不引入 SP-API 写操作，避免越权。
- 不自动发布或回复社媒内容。
- 不把模型判断当相关性闸门。
- 不把点赞/浏览当销量。
- 不把空结果解释为“没有痛点”。
- 不复制 GPL 扩展代码。
- 不用 50+ 个高度重叠的 Skill 替代一个清晰的全链路编排。
