# 海外站外需求发现方法

## 核心顺序

```text
站外发现真实问题
→ 需求抽象
→ 用户动线
→ 补偿行为
→ 高相关购买词
→ Amazon 现有解法反查
→ 1688 供应侧启发
→ 产品假设
→ 下一步验证
```

## 六步操作

1. 定义任务，不先定义产品形态。
2. 用研究目标生成 3–8 个英文查询。
3. 从 Brave/Reddit/论坛/YouTube/TikTok/Instagram/Quora 导入候选。
4. 去重作者、根讨论和 URL，排除商业内容。
5. 按 A/B/C/D 定级；B 只做 Amazon 轻量反查，B+跨来源确认才做深度验证。
6. 输出 2–3 个产品假设、支持证据、反方证据、打样问题和停止条件。

## 数据源层级

| 来源 | 角色 |
|---|---|
| Reddit / 专业论坛 / Quora | 自然讨论和补偿行为 |
| YouTube | 场景/行为佐证 |
| TikTok / Instagram | 视觉传播背景，不能单独证明购买意愿 |
| Brave Search | 跨平台发现入口 |
| Google Trends | 宏观趋势旁证，不参与定级 |
| Amazon | 现有方案、价格、评论缺口 |
| 1688 | 结构、材料、工艺、MOQ、开模和打样 |

## 硬规则

- 传播 ≠ 需求；播放量 ≠ 购买意愿；搜索量 ≠ 需求成立。
- Amazon/1688 不能反向抬高站外需求等级。
- 单次快照不能判断趋势。
- 空数据写 `INSUFFICIENT`，不能写“没有需求”。
- 没有作者/根讨论/发布时间时降级。

详细 A/B/C/D 见 `amz-offplatform-demand-radar/references/evidence-grading.md`。
