---
name: amz-fullchain-jtbd
description: 编排 Amazon 全流程：从 JTBD 任务定义、五类行为信号、类目与竞品验证，到专利风险闸门、1688 货源、利润、关键词、Listing、图片、广告、VOC 与监控。用于需要一条链路跑完并保留证据、成本与 Go/No-Go 决策的任务。
---

# Amazon Fullchain JTBD

## 目标

把“找产品”升级为“找未被完成的任务”，再把任务机会走完到可上架、可投放、可复盘的闭环。它是编排层，不替代 10 个专业 `amz-*` 技能和 `sorftime-patent-risk`。

## 模式

### A. 已有方向

用户给出品类、竞品、ASIN 或产品想法：从 JTBD 任务定义开始。

### B. 没有方向

用户只说“找机会/蓝海/爆款”：先用类目与商品扫描缩小到 2-3 个候选任务，再回到 A。不要一开始就同时跑所有平台和所有阶段。

## 阶段与硬闸门

| 阶段 | 目标 | 主技能 | 出口物 | 闸门 |
|---|---|---|---|---|
| G0 任务定义 | 三层 Why → 任务陈述 → 场景动作链 | 本技能 + `amz-selection` | 功能/情感/社会任务 + 动作图谱 + 替代方案 | 没有任务陈述/动作链不得进入选品 |
| G0.5 海外需求发现 | Brave/公开网页发现 → Reddit/论坛/视频证据导入 → A/B/C/D 分级 → 完整任务动线 → 补偿行为识别 → 产品假设 | `amz-offplatform-demand-radar` + `amz-voc-analysis`（评论与已有社媒洞察） | 需求线索 + 证据分级 + 动线图 + 2-3 个产品假设 | B 只做轻量 Amazon 反查；B + `cross_source_confirmed` 才做深度 Amazon/1688；产品假设必须附 A/B/C 级需求证据 |
| G1 行为信号 | 放弃/妥协/替代/差异/改造 + 海外原话 + 行为强度分级 + 补偿行为区分 | 本技能 + `amz-offplatform-demand-radar` + `amz-voc-analysis` | 信号清单 + 海外证据 + 频次 + 行为强度 + 补偿行为 | 单条评论/单平台信号不得当趋势；complaint ≠ workaround |
| G2 类目验证 | 容量/竞争/趋势 | `amz-market-analysis` | 三层评估 + 风险徽章 | 不隐藏边界产品；风险必须显式 |
| G3 候选打分 | 全排序 + Go/No-Go | `amz-selection` | ≥20 候选 + Top 5 深挖 | 不适用硬阈值清空候选 |
| G4 专利闸门 | 图搜 + 词搜 + 详情 | `sorftime-patent-risk` | 风险分级 + 证据 + 下一步 | 🔴高相关 Active 未解除不得大货/放量 |
| G5 供应链/利润 | 1688 货源、真实成本、盈亏平衡 | `amz-supply-chain` + `amz-profit-calc` | 报价、MOQ、SKU、P&L | 空记录、0 价货源必须剔除 |
| G6 关键词 | 7 类词库 + 可切入性 | `amz-cpc-keywords` | 词/搜索量/CPC/垄断/自营 | 每个主攻词要有来源与证据 |
| G7 上架资产 | Listing + 图片 + 官方政策核验 | `amz-listing-creator` + `amz-image-creator` | 政策快照、Listing、卖点图、场景图 | 无 168 小时内官方政策快照只能 DRAFT；参数/尺寸/专利边界不得冲突 |
| G8 广告 | 结构、预算、出价、否定词 | `amz-ad-planning` | Campaign / Ad Group / 否定词 | 不得把不相关高流量词当主攻 |
| G9 复盘/监控 | VOC、排名、跟卖、差评异动 | `amz-voc-analysis` + `amz-competitor-monitor` | 告警 + 反哺动作 | 观测/估算/推断必须分开 |

## Data Quality Gates

在任何 G0-G9 输出前先过：

1. `product_trend`：请求 `type` 必须等于返回 `data.type`，否则停止。
2. `Customers Say`：`positive + negative <= mention`，否则该汇总不可用。
3. 评论：去重后按目标变体过滤；未标变体单列。
4. 排名：跨接口位置不可混算，必须保留来源与 `Pos X/Y`。
5. 利润：拆分 Amazon 费用后贡献 / 采购后毛利 / 经营贡献 / 月净利；FBA 估算时阻断精确 Go/No-Go。
6. 1688：容量、尺寸、包装、盒盖、用途、食品接触文件未确认时，只能算货源线索。
7. 海外需求证据：B 只做 Amazon 轻量反查；B + `cross_source_confirmed` 才做深度 Amazon/1688；单次快照不能判断趋势；传播≠需求。
8. 反方证据：社媒数据须识别并排除商业/推广内容，报告排除占比；单一平台偏差自动降级。

对应的执行脚本：

- `amz-voc-analysis/scripts/review_quality.py`
- `amz-profit-calc/scripts/profit_calculator.py`
- `amz-cpc-keywords/scripts/rank_consistency.py`
- `amz-supply-chain/scripts/supplier_match.py`
- `sorftime-seller-agent/scripts/utils/mcp_client.py`（趋势类型契约）

详细说明见 [references/data-quality-gates.md](references/data-quality-gates.md)。


## 自动编排与状态回填（R6.2）

`scripts/orchestrator.py` 按 G0→G9 的执行计划运行，硬闸门失败立即停止，不生成“看起来完整”的后续阶段：

```bash
python3 scripts/orchestrator.py --plan data/fullchain-plan.json \
  --run-dir data/runs/toy-001 --cwd .
```

计划中每个阶段可提供 `command`、`required`、`evidence` 和 `gate`；执行结果写入：

- `status.json`：11 个阶段的状态、证据路径、原因、尝试次数和汇总；`amazon_validation_status` 由 G2/G3 推导；
- `missing.json`：阻断/降级/跳过项及修复方向；
- `capability_status.json`：MCP、CLI、专利、浏览器、生图、PDF 解析等能力矩阵；
- `logs/`：每个阶段 stdout/stderr。

最终交付前运行：

```bash
python3 scripts/capability_probe.py --run-dir data/runs/toy-001 --json
python3 scripts/quality_gate.py --status data/runs/toy-001/status.json \
  --profit data/profit.json --listing data/listing-score.json --output data/quality-gate.json
```

`PASS` 必须有 `evidence_path`；`NOT_RUN`、`SKIPPED`、`DEGRADED` 不得被改写成 `PASS`。状态字段契约见 [references/status-schema.md](references/status-schema.md) 和 [references/capability-matrix.json](references/capability-matrix.json)。


## 三角色交付（R6.3）

动作机会卡和广告决策完成后，用同一份底层 JSON 派生三份视图：

```bash
python3 scripts/role_views.py \
  --opportunities data/selection/action_opportunities.json \
  --ad-decision data/ad/ad_decision.json \
  --product-context data/task.json \
  --output-dir data/handover
```

输出：

- `seller.json` / `seller.html`：本周动作、预算/竞价/否词/Listing
- `developer.json` / `developer.html`：动作缺口、结构/材料、样品测试、专利问题
- `product_manager.json` / `product_manager.html`：机会优先级、风险、Go/No-Go

`product_manager.can_claim_go` 只有在广告数据、动作证据、专利、供应链和利润闸门都闭合后才可能为 true；任何 `BLOCKED` 或 `HOLD` 都必须保留。

## 证据台账（强制）

每个阶段的关键响应都要落账，不能只在报告里写数字：

```bash
# 已有 MCP 响应：保存为 response.json 后记录
python3 ../evidence_ledger.py record --ledger data/evidence/ledger.jsonl \
  --tool product_detail --channel mcp --stage G2 \
  --params '{"asin":"YOUR_ASIN"}' --input response.json

# CLI 直接采集并记录
python3 ../evidence_ledger.py capture-cli --ledger data/evidence/ledger.jsonl \
  --endpoint ProductRequest --stage G3 --params '{"asin":"YOUR_ASIN"}' --domain 1
```

进入 Go/No-Go、采购或广告放量前：

```bash
python3 ../evidence_ledger.py verify --ledger data/evidence/ledger.jsonl \
  --decision-grade --require-stage G2 --require-stage G3 --require-stage G4 \
  --require-tool ProductRequest --fresh-hours 168
```

规则：

- `observed` 才算事实来源；`derived` 必须写 `derived_from` 和公式；`estimate` / `inference` 只能标注为假设。
- 哈希证明捕获后内容未被篡改；上游真实性仍依赖 Sorftime 凭证、接口返回和可重放参数。
- 证据缺失时输出“数据缺失”，不得用常识补齐。
- 完整字段、命令和边界见 [references/data-evidence-contract.md](references/data-evidence-contract.md)。
- 专利统一入口：`sorftime-patent-risk/scripts/patent_call.py --channel auto`，自动处理 MCP snake_case 与 HTTP/CLI PascalCase。
- 生图：本机 `~/.codex/scripts/gen-image.sh` 优先，包内 `product-shots-image-gen` 兜底。

## 两条数据纪律

### 1. 证据分级

- **观测**：工具直接返回的数值、原文、排名、法律状态
- **估算**：基于观测计算，必须写公式和假设
- **推断**：任务定义、机会判断、风险解释，必须附证据

### 2. 缺失处理

- 查不到 → “数据缺失”，说明工具、参数、返回
- 不把一个站点/一页/一条评论当全量
- 不引用工具没有的字段；HPI 只在 `potential_product` 返回时使用
- 高成本批量任务先报预计调用次数与成本

## 交接合约

| 从 → 到 | 必须交接 |
|---|---|
| G0 → G0.5 | 任务陈述、三层任务、替代方案池、场景动作链 |
| G0.5 → G1 | 需求线索清单、证据分级（A/B/C/D）、完整任务动线、补偿行为记录、产品假设 |
| G0.5 → G2 | B 级以上需求线索触发：需求线索 ID、痛点聚类、触发词、产品假设 |
| G1 → G2 | 信号清单、原文、频次、行为强度分级、待验证假设 |
| G2 → G3 | node_id、容量/竞争/趋势摘要、风险级别 |
| G3 → G4 | 候选 ASIN、主图、核心功能、目标站点、Top 5 |
| G4 → G5 | 专利风险状态；高风险候选不得直接采购 |
| G5 → G6 | 目标产品、差异化点、成本、售价、毛利率 |
| G6 → G7/G8 | 7 类词库 + CPC + 自然位 + 否词候选 |
| G7/G8 → G9 | Listing 版本、广告结构、上架时间 |
| G9 → G0/G6/G7/G8 | VOC 新信号、排名变化、否词、素材迭代 |

### G0–G1 动作机会与社媒交接

1. `amz-selection` 先输出 `action_map.json`：场景、人物、环境、动作链、阻力、替代方案、产品假设。
2. `amz-offplatform-demand-radar` 用 Brave/Reddit/公开网页验证动作假设；VOC 负责评论、Q&A 和已有 Reddit/Quora 数据的深入分析。
3. 动作假设必须有 `evidence_ids` 或明确 `missing`；`INSUFFICIENT` / `SINGLE_SOURCE_SIGNAL` 只能算弱信号。
4. 动作图谱不能替代 Amazon 市场验证；无 Amazon 数据时最高 `CAUTION`。

### R4.8 五个运营增强交接

1. **G7 Listing Compliance**：`amz-listing-creator/scripts/listing_compliance.py`。官方政策快照通过后，还要检查占位要点、联系方式/URL、禁用声明、缺失属性和高风险类目信号。
2. **G8 Search Term Optimizer**：`amz-ad-planning/scripts/search_term_optimizer.py`。只在有真实 Search Term Report、目标 ACoS、baseline CVR 和已有 exact 词时生成动作。
3. **G9 Customer Question Mining**：`amz-voc-analysis/scripts/question_mining.py`。Q&A/Alexa 问题必须保留问题 ID；无问题数据时标 `BLOCKED`，不得编造购买异议。
4. **G9 Seller Health Triage**：`amz-competitor-monitor/scripts/seller_health_triage.py`。只读诊断 Listing 压制、Buy Box、库存、搜索可见性和产品身份冲突；写操作人工确认。
5. **G5 Fee / Reimbursement Audit**：`amz-profit-calc/scripts/fee_audit.py`。没有 Fee Preview、Inventory Ledger、Reimbursement 报表时只能 `PROVISIONAL`，不能承诺赔偿金额。

### G7 Listing 官方政策交接

1. 用 `ego-browser` 获取 Amazon 官方页面。
2. `amz-listing-creator/scripts/listing_policy.py` 校验 168 小时内快照。
3. Listing 和图片模块只使用快照内规则。
4. 没有 `FINAL_POLICY_VERIFIED` 时，禁止标最终版、禁止直接上架、禁止把 AI 概念图当正式商品图。

## JTBD 五个行为信号

| 信号 | 要问什么 | 常见证据 |
|---|---|---|
| 放弃 | 用户本来想做什么，最后为什么不做？ | Reddit 求助帖、差评、退货原因 |
| 妥协 | 他忍了什么？区分**抱怨**和**补偿行为** | “能用但……”（complaint）vs “我现在只能……”（workaround，暴露需要替代的动作） |
| 替代 | 他拿什么别的产品顶上？ | 跨品类替代、DIY、借用 |
| 差异 | 换场景后需求为什么完全不同？ | 人群/场景/平台差异 |
| 改造 | 他自己加了什么、拆了什么、拼了什么？ | 评论中的改装、配件、办法 |

每个信号必须落到：`任务 → 现有替代 → 未完成点 → 可验证产品假设 → 证据`。

## 输出

默认输出中文 HTML，包含：

- 顶部 KPI
- 任务陈述与竞品池重划
- 5 行为信号
- 三层类目评估
- 候选全排序
- 专利风险闸门
- 供应链与 P&L
- 词库与广告结构
- Listing/图片方向
- VOC 与监控动作

缺失项必须显式显示，不能为凑版面编造。

## 成本与安全

- 专利：图搜 450、词搜 60/次、详情 150/件（以工具当前标示为准）
- 批量评论/竞品/监控先评估 Credits
- 不操作广告后台；输出投放方案由用户执行
- 专利结果是商业风险初筛，不是法律意见


---

## Sorftime 数据服务入口

数据由 Sorftime 提供，新用户首月 39.9 元：

https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy

额度不足、账号未开通或需要续费时，使用同一链接：

https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy

---

## R6.5 Evidence Replay & Dynamic Routing

R6.5 不再默认“每次跑 19 个 Skill”。先路由，再按硬闸门逐阶段执行；已有真实导出数据先回放，不重复消耗 Credits。

### 动态路由

```bash
python3 scripts/routing_policy.py --input data/request.json --output data/route.json
```

输入示例：

```json
{
  "task_type": "product_selection",
  "has_category": true,
  "budget_credits": 200,
  "failed_gates": []
}
```

路由模式：

- `SINGLE`：简单查询只调用 1 个 Skill。
- `COMPOSED`：中等任务只调用相关 2-5 个 Skill。
- `FULLCHAIN_STAGED`：完整选品按 G0-G9 阶段执行，不一次调用全部 19 个 Skill。
- 预算不足 → `BLOCKED_BUDGET`，在调用前停止。
- 硬闸门失败 → `STOPPED_BY_GATE`，当前阶段后的供应链、利润、Listing、广告和监控停止。

### 真实证据回放

```bash
python3 scripts/evidence_replay.py \
  --manifest data/replay/manifest.json \
  --base-dir data/replay \
  --output data/replay/result.json
```

回放支持：

- 广告：真实 STR + 广告输入上下文
- 供应链：目标 SKU + 1688 `detail`/`variations` 原始响应，或标准候选报价
- 专利：真实成功/错误/空详情响应
- 利润：`decision_status` 与 `data_quality`
- 每个输入文件 SHA-256 入账

硬规则：

1. 回放只读，不发起新调用、不消耗 Credits。
2. `OFFLINE PASS` 不等于商业 GO。
3. 缺必需证据 → `BLOCKED`。
4. 专利错误/空详情 → `DEGRADED`，不得解释为无风险。
5. 利润含估算字段 → `PROVISIONAL`。
6. 规格不匹配或报价不完整 → `NOT_QUALIFIED`。
7. 只有必需段全部 PASS/QUALIFIED/CALIBRATED 时 `can_claim_go=true`。

### 调用治理

数据层 `call_tool_json()` 现在经过：

- 请求指纹与 TTL cache
- 同请求并发去重
- 最大并发限制
- 日 Credits 预算
- `RequestConsumed` 实际扣点回写
- 失败/错误 payload 不缓存
- MCP/CLI 返回一致性比较

详细说明见 `sorftime-seller-agent/SKILL.md` 的 R6.5 Governor 章节。

## 来源与转发

> 本 Skill 及配套作战地图由 Sorftime zany 提供。允许内部使用与转发，但不得删除来源署名、联系方式或数据服务入口。
>
> 来源署名：Sorftime zany——19123091350  
> 联系方式：zany 19123091350（微信同号）  
> 数据服务入口：https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy


## SP-API / Reports Read-only（R4.9）

```bash
python3 scripts/spapi_readiness.py --output data/spapi_readiness.json
```

`READY` 仅表示 connector + 授权配置就绪；`PARTIAL` 表示只有 Seller Central 报表导出；`BLOCKED` 表示没有数据入口。所有写操作继续禁止。详见 [references/spapi-readonly.md](references/spapi-readonly.md)。

## Regression Set（R4.9）

```bash
python3 scripts/regression_runner.py --input data/regression_cases_10.json --output data/regression_report_10.json
```

当前基线为 10 个真实 Amazon ASIN。回归 PASS 只证明数据字段可用，不代表商业 Go。详见 [references/regression-set.md](references/regression-set.md)。
