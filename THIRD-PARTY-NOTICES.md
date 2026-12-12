# 第三方组件与数据说明

## 第三方 Skill 许可证

本包包含以下 MIT License 组件，原始许可证文件均保留在对应 Skill 目录：

| Skill | 版权方 |
|---|---|
| sorftime-data-cli | DannylydST · Sorftime Data Technology |
| sorftime-seller-agent | DannylydST · Sorftime Data Technology |
| ecommerce-visual-copywriting | OpenClaw Community |
| product-shots-main-image | motiful |
| product-shots-detail-page | motiful |
| product-shots-image-gen | motiful |

发布时不得删除对应 `LICENSE` 文件。

## Social-Media-Scraper（外部工具）

- 项目：`Jax-amz/Social-Media-Scraper`
- 许可证：GPL-3.0-only
- 类型：Chrome 本地扩展，用于采集 Reddit 公开页面和评论树，导出 CSV/JSON。
- 本包**不复制、不捆绑、不修改、不再分发**该扩展源码。
- `amz-offplatform-demand-radar` 只读取用户自行导出的 CSV/JSON 文件。
- 若未来将本项目与 GPL-3.0 扩展源码合并分发，必须重新评估许可证兼容性、源码提供义务和商业化边界。

## Sorftime 数据与示例证据

- 卖家版不应把示例数据当作目标产品的真实数据。
- 生产使用时，卖家应使用自己的 Sorftime 凭证重新采集。
- 对外销售或分发前，请确认有权再分发相应的 Sorftime 返回数据；不确定时只保留脱敏后的汇总。
- `evidence_ledger.py` 记录工具、参数、通道、时间与响应哈希，证明捕获后内容未被篡改；它不替代 Sorftime 凭证、官方文件或律师意见。

## 专利与法律边界

专利检索结果仅作商业风险初筛，不构成侵权结论、FTO 意见或法律意见。高相关 Active 专利应由专业律师进一步核对权利要求和地域范围。

## 公开资料与工作流对标

R4.7-R6.1 参考了以下公开项目的工作流与质量原则，但未将其作为本包的运行时依赖：

- `amzn/selling-partner-agentic-toolkit`（Apache-2.0）：只读优先、写操作人工确认、指标发现、工具输出视为数据。
- `nexscope-ai/Amazon-Skills`（MIT）：Amazon 任务模块边界。
- `JayGPTPro/amazon-pro-skills`：框架、输出模板和自检结构。
- `Jax-amz/Social-Media-Scraper`（GPL-3.0）：多查询、去重、社区配额、评论树、断点与导出等方法。本包只提供独立导入适配，不复制其源码。

完整对标记录见 `docs/AMAZON-SKILL-BENCHMARK-R47.md`。
