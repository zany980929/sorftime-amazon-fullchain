---
name: amz-offplatform-demand-radar
description: Use when Amazon sellers need overseas off-platform demand discovery from Reddit, forums, YouTube, TikTok, Instagram, Quora, Brave Search or exported social research files, before Amazon category/ASIN research, product selection, VOC synthesis, advertising planning or 1688 sourcing. Handles evidence grading, false-demand checks, task journeys, compensation behavior, product hypotheses and daily watchlists; it does not use Chinese social media.
---

# Amazon 海外需求雷达

## 定位

把“站内告诉你什么已经在卖”之前的一步补齐：**先发现用户真正没被完成的任务，再用 Amazon 和 1688 做商业验证。**

适用于 Amazon US/GB/DE/FR/IN/CA/JP/ES/IT/MX/AE/AU/BR/SA 等海外站点。中文社媒不属于本 Skill；不要调用任何中文社媒采集模块。

## 核心顺序

```text
海外站外信号
→ 需求抽象
→ 用户动线
→ 补偿行为
→ 高相关购买词
→ Amazon 现有解法反查
→ 1688 供应侧启发
→ 2–3 个产品假设
→ 下一步验证与停止条件
```

## 何时使用

- 选品前，希望先看海外用户真实痛点，而不是先看类目销量。
- 已有 ASIN/竞品，想反查用户任务、替代方案和评论缺口。
- 卖家要做每日需求线索监控。
- 开发需要“场景、动作、限制、结构、打样问题”的翻译层。
- 需要把 Reddit 导出、Brave 搜索结果或公开网页链接整理成可复核日报。

## 输入

最少提供：

- 研究目标/品类/场景；
- 目标市场；
- 可选：场景词、限制条件、痛点词、竞品 ASIN、红人/社区名单。

支持的数据：

1. Brave Search 导出的 `xlsx`（`all_query_returns` 表）。
2. Social-Media-Scraper 导出的 Reddit `json`/`csv`。该扩展是外部 GPL-3.0 工具，本 Skill 只读取导出，不复制源码。
3. 通用 `json`/`csv`：平台、URL、标题、正文、作者、发布时间、根讨论 ID。
4. 由 Agent 在浏览器中复核的 YouTube/TikTok/Instagram/论坛链接、标题、简介和截图。

## 推荐命令

```bash
# 1. 数据源预检：READY / DEGRADED / BLOCKED
python3 scripts/source_health.py \
  --input data/brave-results.xlsx \
  --output data/source-health.json

# 2. 生成研究计划，先人工审核，再批准
python3 scripts/research_plan.py create \
  --goal "public shower towel storage" \
  --scene gym --pain "no drilling" \
  --subreddit CampingGear \
  --output data/research_plan.json
python3 scripts/research_plan.py approve \
  --input data/research_plan.json --approved-by seller

# 3. 生成 3–8 个查询
python3 scripts/query_plan.py \
  --goal "public shower towel storage" \
  --scene "gym" --scene "camping" \
  --pain "no drilling" --pain "wet surface" \
  --output data/query-plan.json

# 4. 导入 Brave / Reddit / 通用证据
python3 scripts/import_sources.py \
  --input data/brave-results.xlsx \
  --output data/evidence.json

# 5. 跑完整离线管线（深度研究建议加 --require-approved-plan）
python3 scripts/demand_radar.py \
  --input data/evidence.json \
  --output-dir data/demand-radar-20261202 \
  --lead-name "公共浴室临时置物" \
  --demand-statement "公共洗浴环境缺少可控、洁净、随身的临时置物空间" \
  --plan data/research_plan.json --require-approved-plan \
  --job-map data/job-map.json \
  --as-of 2026-12-02

# 6. 对真实 ASIN 做回归/抽样
python3 scripts/asin_regression.py \
  --asin B08R6CMC9H \
  --asin B0HJ95JL6Z \
  --rounds 2 --live \
  --output data/asin-regression.json
```

## 证据等级

A/B/C/D 只描述**站外需求证据强度**，不描述市场大小、销量或产品可行性。

- **B 级**：至少 8 条高相关自然表达、5 名独立作者、3 个根讨论、3 名主动需求作者、最大根帖≤50%、至少 2 条 strong 或 5 条 medium、180 天内至少 5 条。
- **B 只做 Amazon 轻量反查。**
- **B + `cross_source_confirmed=true`** 才做深度 Amazon/1688 验证。
- Amazon 销量、1688 有货、TikTok/YouTube 播放量不能抬高站外等级。
- 没有作者、发布时间或根讨论时，降级或标 `INSUFFICIENT`，不能写成“没有需求”。

详细规则见 [references/evidence-grading.md](references/evidence-grading.md)。

## 输出

默认输出：

```text
data/demand-radar-YYYYMMDD/
  normalized.json
  grades.json
  source_health.json
  research_plan_gate.json
  opportunity_scores.json
  watchlist.json
  report.html
```

`report.html` 必须包含：

- 候选横向比较；
- 需求身份卡；
- 已确认事实、推断、待验证假设；
- 正反证据和平台一致性；
- 采样缺口；
- A/B/C/D 与 `cross_source_confirmed`；
- 下一步和停止条件；
- 原始链接、时间、证据哈希。

日报只给出值得继续验证的线索和产品假设，**不直接下开品结论**。

## Agent 必须补的人工层

脚本负责导入、去重、定级、报告和回归；Agent 负责把线索翻译成业务语言，并在输出前补齐：

- 人群、场景、限制、任务动作链；
- 用户正在怎么凑合；
- 2–3 个产品假设；
- 现有方案没解决什么；
- 结构/材料/机制/打样问题；
- 明确的反方证据和停止条件。

脚本产出的 `facts` 只能作为派生统计；产品假设必须保留 `inference` 身份，不能冒充事实。

## 日常场景

- **每日增量**：只监控 watchlist 中已有方向，报告新增证据和状态变化。
- **按需深挖**：卖家输入新品方向、场景或竞品后，生成完整线索报告。
- **开发评审前**：输出 2–3 个产品假设和打样问题，不用产品形态提前锁死需求。
- **Amazon 反查前**：先看 B 级与跨来源门，避免无证据烧 Sorftime 点数。

## 安全与边界

- 只读公开内容；不绕过登录、验证码、403/429 或私密社区。
- 不自动发帖、回复、投票、私信或联系用户。
- 不把商业/推广内容当自然需求；报告必须展示排除数量。
- 不把传播量、播放量、点赞数当销量或购买意愿。
- 不把 Amazon/1688 数据反向写成站外需求证据。
- 不复制 Social-Media-Scraper 的 GPL-3.0 源码；只导入其 CSV/JSON。

## 来源与转发

> 本 Skill 及配套作战地图由 Sorftime zany 提供。允许内部使用与转发，但不得删除来源署名、联系方式或数据服务入口。
>
> 来源署名：Sorftime zany——19123091350  
> 联系方式：zany 19123091350（微信同号）  
> 数据服务入口：https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy
