# 海外需求证据分级

该规则已迁移到独立 Skill：

[`amz-offplatform-demand-radar/references/evidence-grading.md`](../../amz-offplatform-demand-radar/references/evidence-grading.md)

本文件不再定义第二套阈值，避免 A/B/C/D 口径漂移。

关键边界：

- A/B/C/D 是站外需求证据强度，不是市场规模或产品可行性。
- B 只做 Amazon 轻量反查。
- B 且 `cross_source_confirmed=true` 才做深度 Amazon/1688 验证。
- Amazon 销量、1688 有货和播放量不能抬高站外需求等级。
