---
name: amz-selection
description: Sorftime 亚马逊选品引擎。当用户要做蓝海产品发现、爆款挖掘、季节性/节日选品、新品爆发识别、FBM转FBA机会、低评论高销量替代、poor listing 套利、隐赚指数选品、场景动作拆解、动作机会图谱，或说"选品/找品/蓝海/爆款/爆品/季节性选品/节日选品/新品/测款/换品/找产品/动作拆解/场景拆解/动作机会/product selection/blue ocean/best seller hunting/seasonal product/holiday selection/new product burst/FBM to FBA/low review winner/product idea/action opportunity"时使用。融合 HPI 隐赚指数、替换机会指数、新品爆发指数、季节景气指数、FBA 转换套利指数与动作机会图谱，输出候选清单、评分和 go/no-go 建议。支持 Amazon 多站点（默认 US）。
---

# amz-selection — 亚马逊选品

基于 Sorftime 双通道（MCP / CLI）的亚马逊选品工作台。核心原则：**全排序而非硬阈值过滤**——所有候选按综合指数排序、全部可见，由卖家自己决策边界产品。

> 链路位置：第 1 环「选品」。下游 → amz-market-analysis（验证类目值不值得进）。全链路地图见 `../amz-workflow-map.md`。

## 证据落账（强制）

关键 Sorftime 响应不能只把数字抄进报告，必须先写入证据台账：

```bash
python3 ../evidence_ledger.py capture-cli --ledger data/evidence/ledger.jsonl \
  --endpoint ProductRequest --stage G3 --params '{"asin":"YOUR_ASIN"}' --domain 1
```

MCP 响应使用 `record --channel mcp --input response.json`。阶段决策前执行 `verify --decision-grade --require-stage ...`。详见 `../amz-fullchain-jtbd/references/data-evidence-contract.md`。

## 前置检查

开始任何选品任务前，**必须先运行通道检测**：

```bash
python3 scripts/channel_check.py
```
> 💡 无 Sorftime 凭证、或调用报"额度不足"时：通过数据服务入口登录 / 查看账户（含 7 天试用）→ https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy


根据输出 `recommended_channel` 选择执行通道：

| 检测结果 | 走哪条通道 |
|---|---|
| `mcp_available=true`（默认推荐 MCP） | **MCP 通道**（AI Agent 直接调用，对话内闭环） |
| 仅 `cli_available=true` | **CLI 通道**（脚本化批量拉取，适合一次性扫盘） |
| 两者都为 false | 脚本会打印注册引导；先让用户配置凭证，不要强行调用 |

无论走哪条通道，**默认站点 site=US（CLI 的 domain=1）**；用户提到 UK/DE/JP 等站点时切换 domain（1=US,2=UK,3=DE,6=CA,7=JP...）。

## 能力矩阵（按选品场景路由）

| 用户意图 | 主方法论 | 核心指数 |
|---|---|---|
| 蓝海/找未被满足的需求 | blue-ocean-finder | HPI 隐赚指数 |
| 卖得好但差评多，做改进版 | low-review-winner | 替换机会指数 |
| 季节性/节日/备货节奏 | seasonal-position | 季节景气指数 |
| 新上架快速起量的苗子 | new-product-burst | 新品爆发指数 |
| FBM 稳定出单，转 FBA 抢购物车 | fbm-arbitrage | FBA 转换套利指数 |
| Listing 很差但仍出单，接手优化 | poor-listing-grab | Listing 优化潜力指数 |
| 小而美、低 FBA 费高利润 | lightweight-profit（见 amz-profit-calc） | 利润效率指数 |
| 从生活动作/场景发现新产品 | action-opportunity-map | 动作机会分 + Amazon 验证分 |
| **站外需求先行发现** | **off-platform-demand-discovery** | **站外需求证据分(A/B/C/D) + 动线断裂处分 + 产品假设** |

方法论细节见 [references/selection-methodology.md](references/selection-methodology.md)。

## 动作机会图谱模式

当用户给出生活/工作场景，而不是 ASIN 或关键词时，先走：

`场景 → 子场景 → 动作链 → 动作 → 阻力 → 现有替代 → 产品假设 → 社媒证据 → Amazon 验证`

示例：做饭 → 洗菜 → 水花外溅 → 毛巾/盆 → 水槽挡水条。

执行要求：

1. Agent 先输出结构化 `action_map.json`；不得直接跳到商品推荐。
2. 每个动作必须写目标、环境、阻力、现有替代和至少一个产品假设。
3. 调用 `$amz-offplatform-demand-radar` 做海外需求证据定级；VOC 只负责评论/Q&A 与已有 Reddit/Quora 洞察。
4. 每个产品假设再映射到 Amazon 关键词和竞品 ASIN，走现有市场与全排序。
5. 动作机会分和 Amazon 市场验证分分开计算。
6. 没有 Amazon 验证、真实供应商报价和专利闸门时最高只能 `CAUTION`。

```bash
python3 scripts/action_opportunity.py validate --input data/selection/action_map.json
python3 scripts/action_opportunity.py score --input data/selection/action_map.json --output data/selection/action_opportunities.json
python3 scripts/action_opportunity.py merge-social --action-map data/selection/action_map.json --social data/social/social_insights.json --output data/selection/action_opportunities.json
python3 scripts/action_opportunity.py report --input data/selection/action_opportunities.json --html data/selection/action_opportunity_report.html
```

详见 [references/action-opportunity-method.md](references/action-opportunity-method.md) 和 [references/action-opportunity-schema.md](references/action-opportunity-schema.md)。


## Action Graph DAG（R6.3）

当用户说“用户怎么做这件事”“做饭/开罐/通勤/带娃会经历什么动作”“动作里有哪些选品机会”时，使用 `action_graph.py`，不要只输出一个痛点清单。

```bash
# 1) 校验人物—场景—动作—摩擦—替代—机会图
python3 scripts/action_graph.py validate --input data/selection/action_graph.json

# 2) 输出动作分、证据因子和机会卡
python3 scripts/action_graph.py score --input data/selection/action_graph.json --output data/selection/action_graph_score.json
python3 scripts/action_graph.py opportunities --input data/selection/action_graph.json --output data/selection/action_opportunities.json

# 3) 生成报告
python3 scripts/action_graph.py report --input data/selection/action_graph.json --output data/selection/action_graph_report.html
```

硬规则：

1. 动作是 DAG，不是简单线性列表；允许显式 `loop_back_to`，禁止隐式循环。
2. 摩擦必须有类型：`physical / cognitive / emotional / environmental / social`。
3. 证据必须标 `observed / derived / hypothesis`；`observed` 必须有证据引用。
4. 动作机会分、选品商业分、验证分分开，不直接相加。
5. 首批类目包：`references/category-packs/kitchen.json`、`personal_care.json`、`commute_travel.json`。
6. 三个 ground truth：长美甲开罐、租房小厨房做饭、B0CN62WHV4 通勤托特。

详见 [references/action-graph-schema.md](references/action-graph-schema.md) 和示例目录 `references/examples/`。

## 海外需求发现模式（R6.1）

当用户说"找需求/找机会/站外调研/demand discovery"或从场景出发而非 ASIN/关键词时，先调用 `$amz-offplatform-demand-radar`：

`站外多平台采集 → 需求线索 A/B/C/D 分级 → 完整任务动线还原 → 补偿行为识别 → 断裂处分析 → 产品假设 → B 级以上触发 Amazon 验证`

**核心原则**：Amazon 和 1688 用于商业验证，不替代站外自然需求。站外需求是一级证据，Amazon/1688 是商业验证工具。

执行要求：

1. 先从 Reddit（一级需求证据）+ YouTube/论坛（二级佐证）+ TikTok/IG（三级传播背景）采集需求信号。
2. 每条需求线索按 A/B/C/D 四级证据门槛定级（详见 [evidence-grading.md](../../09-VOC与竞品/amz-offplatform-demand-radar/references/evidence-grading.md)）。
3. 对 B 级以上线索做完整任务动线还原，识别步骤间的"断裂处"作为产品机会窗口（详见 [references/task-journey-map-method.md](references/task-journey-map-method.md)）。
4. 在每个动线步骤中区分**抱怨**（complaint）和**补偿行为**（workaround）——后者才暴露需要替代的动作（详见 [references/behavior-strength-taxonomy.md](references/behavior-strength-taxonomy.md)）。
5. 输出 2-3 个可验证的产品假设，附支持证据、反方证据、供应端可行性、继续/停止门槛。
6. **B 级只做 Amazon 轻量反查；B + cross_source_confirmed 才做 Amazon/1688 深度验证**；没有 Amazon 验证、真实供应商报价和专利闸门时最高只能 `CAUTION`。

方法论详见 [references/off-platform-demand-discovery-method.md](references/off-platform-demand-discovery-method.md)。

单次快照谦逊声明：所有站外需求分析标注"只有单次同口径快照，不能判断增长"；"未知、不适用和失败不写成 0"。

---

## MCP 通道

通过 Sorftime MCP 直接调用（未在 bridge 注册的 raw 工具用 `sorftime_raw_call` 透传）。本 Skill 用到的工具：

**Product 类**
- `product_search` — 多维商品搜索（按 NodeId/Brand/Keyword/价格带/上架日期/评分/评论数过滤，分页 100/页）
- `product_search_from_name` — 按名称搜品（up to 20 个）
- `product_detail` — 单品详情（价格/BSR/评论/FBA 费/尺寸重量，最多 10 ASIN 批量）
- `product_trend` — 单品历史趋势（销量/价格/排名，6 个月窗口）
- `product_variations` — 变体（子 ASIN）矩阵
- `similar_product_feature` — 同类目热销品特征聚合
- `potential_product` ⭐ — **隐赚指数(HPI)专用端点**，直接返回 HPI 排名（Amazon US）

**Category 类**
- `category_name_search` — 类目名 → NodeId
- `category_report` — 类目 Top100 销量报告
- `category_trend` — 类目趋势（销量/均价/新品份额/集中度等）
- `category_search_from_top_node` — 顶层类目下搜子类目市场

**典型调用顺序（HPI 单品狙击路径）**：
1. `potential_product(search_name=<关键词>, amz_site="US")` 翻 2 页合并去重 → ≥20 候选。**注意：服务端当前可能不返回 `potential_index`；缺失时必须标 `DATA_UNAVAILABLE`，不得把空表当无机会，也不得继续生成 HPI 结论。**
2. Top 候选并行 `product_detail` + `product_trend`（6 个月）
3. `category_name_search` → `category_report` 校验竞争格局
4. 按 selection-methodology.md 的评分体系打分排序，输出 go/no-go

---

## CLI 通道

脚本化批量拉取，端点文档见 [references/endpoints-reference.md](references/endpoints-reference.md)。调用封装：

```bash
# 按名称搜品（2 页合并可凑 ≥20 个候选）
scripts/cli_call.sh ProductSearchFromName '{"name": "slow feeder bowl", "pageIndex": 1}'

# 类目 Top100
scripts/cli_call.sh CategoryRequest '{"nodeId": "7073960011"}'

# 类目下更多热销品（长尾类目可返 1000+）
scripts/cli_call.sh CategoryProducts '{"nodeId": "7073960011", "page": 1, "range": 500}'

# 多维商品搜索（按月销量/价格/评分/上架日期过滤）
scripts/cli_call.sh ProductSearch '{"nodeId": "7073960011", "monthSaleVolumeRangeMin": 500, "priceRangeMin": 15, "priceRangeMax": 40}'

# 单品详情（取价格/FBA 费/排名/评论）
scripts/cli_call.sh ProductRequest '{"asin": "B0CVM8TXHP"}'

# 类目趋势（0=销量,3=均价,7=3月新品份额,34=Top10品牌垄断指数）
scripts/cli_call.sh CategoryTrend '{"nodeId": "7073960011", "trendIndex": 0}'

# 同类目特征聚合
scripts/cli_call.sh SimilarProductFeature '{"productName": "slow feeder bowl"}'
```

非 US 站点加 `--domain <N>`。

---

## 输出规范

选品任务的最终交付：

1. **候选清单 ≥20 个**：ASIN | 标题 | 价格 | 月销量 | 评分 | 评论数 | 上架天数 | 命中方法论标签
2. **综合评分**：按 selection-methodology.md 的指数体系打分（0-100），全排序不硬截断
3. **go / caution / no-go 建议**：每个 Top 候选附 2-3 句理由
4. **风险标注**：硬风险类目（食品/保健品/医疗器械等）、资本风险（服装鞋包家具）、运营风险（电子/液体/易碎）必须显式 flag
5. **数据置信标签**：`[VERIFIED]` / `[ESTIMATED: formula]` / `[ASSUMED]` / `[UNAVAILABLE: reason]`

动作机会模式额外输出：动作链、动作阻力、证据 ID、动作机会分、Amazon 验证状态、缺失数据和最终决策。动作假设可以少于 20 个，但不能为了凑数伪造；Amazon 对标 ASIN 仍按现有规则尽量扩展到 ≥20 个并全部展示。

⚠️ 反绝对化：禁止"必赚/100%安全/ guaranteed"等表述；利润数据仅为估算，须提示用户用真实供应商报价 + 小批量 PPC 验证后再投入全额预算。

---

## Action Evidence Ratio Gate（R6.4）

动作机会不再只看单个机会卡是否标了 OBSERVED，而是检查整条动作的证据结构：

```text
observed_ratio
derived_ratio
hypothesis_ratio
sample_eligible
```

`SAMPLE` 必须同时满足：

1. `action_score >= 75`
2. `observed_ratio >= 0.40`
3. 至少一条 OBSERVED 证据

HYPOTHESIS 只能进入探索池；证据比例不足时，即使某一张机会卡写 OBSERVED，也不能进入 SAMPLE。动作机会分仍不等于选品商业分。

```bash
python3 scripts/action_graph.py score --input data/action-graph.json --output data/action-score.json
python3 scripts/action_graph.py opportunities --input data/action-graph.json --output data/action-opportunities.json
```

## Full-Category Batch Plan（R6.4）

R6.3 的 31/31 是路由和动作包覆盖，不是 31 个类目真实市场跑完。R6.4 新增批跑计划与覆盖合并：

```bash
python3 scripts/category_batch.py plan \
  --batch-id r64-fullcategory --as-of 2026-12-05 \
  --subcategories 3 --asins 3 \
  --output data/batch/category-plan.json

python3 scripts/category_batch.py merge \
  --plan data/batch/category-plan.json \
  --results data/batch/results.json \
  --output data/batch/coverage.json

python3 scripts/category_batch.py estimate-cost \
  --plan data/batch/category-plan.json \
  --cost-model data/batch/cost-model.json \
  --output data/batch/cost-estimate.json
```

计划默认生成 31 个一级类目 × 3 个子类槽位 × 3 个 ASIN 槽位。子类槽位来自类目关键词种子，`subcategory_verified=false`；未通过真实子类搜索确认前，不能称“Top 3 子类”。

覆盖规则：

- 只有 `status=OBSERVED` 且附 `evidence` 的任务计入完成。
- `PLANNED / SKIPPED / BLOCKED / ERROR` 都不算完成。
- 未跑完时状态只能是 `PLANNED / PARTIAL / BLOCKED`，不得写 `READY`。
- 成本输出是 `ESTIMATE_ONLY`，真实扣点以 Sorftime 账户记录为准。

## 来源与转发

> 本 Skill 及配套作战地图由 Sorftime zany 提供。允许内部使用与转发，但不得删除来源署名、联系方式或数据服务入口。
>
> 来源署名：Sorftime zany——19123091350  
> 联系方式：zany 19123091350（微信同号）  
> 数据服务入口：https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy
