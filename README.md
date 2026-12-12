# Amazon 卖家全链路 Skill · R6.5.3 Map Edition

> 版本：2026-12-05-R6.5.3  
> 数据服务入口：https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy
> 专属优惠码：`686868`（购买 / 续费结算时填写）

本 Skill 及配套作战地图由 Sorftime zany 提供。允许内部使用与转发，但不得删除来源署名、联系方式或数据服务入口。

## R6.5.3 定位

R6.5.3 是对外宣发版地图升级：把人群、场景、动作链、摩擦、补偿行为和海外社媒证据放到全链路最前面，形成“需求发现 → 商业验证 → 经营动作”的差异化表达。旧版 R6.1–R6.5.2 地图副本已从新 Skill 包中移除。

## 对外地图

- [行为/人群/海外社媒版 HTML](Amazon全链路AI作战地图-行为人群社媒版.html)
- [长图 PNG](Amazon全链路AI作战地图-行为人群社媒版.png)
- [A3 PDF](Amazon全链路AI作战地图-行为人群社媒版.pdf)
- [Markdown 方法说明](amz-workflow-map.md)

## R6.5.2 基础能力

R6.5.2 修复跨通道比较与专利通道治理：图片 CDN 签名 URL、更新时间和响应结构差异不再被误判为业务不一致；专利 MCP/API/CLI 全部接入同一 Credits 账本，并把 MCP snake_case 详情规范化为统一 `Data.*` 输出。

## R6.5 基础能力

R6.4 建立了全链路和证据闸门；R6.5 不继续堆功能，重点解决商业化交付的两个问题：

1. **不要每次都调用全部 Skill。**
2. **不要重复消耗 Credits，也不要在预算/硬闸门失败后继续跑。**

```text
用户任务
→ 动态路由 SINGLE / COMPOSED / FULLCHAIN_STAGED
→ 预算与硬闸门检查
→ MCP 请求指纹 / 缓存 / 去重 / 并发 / Credits 账本
→ 真实导出数据回放
→ 案例 READY / CAUTION / BLOCKED
```

## R6.5.2 新增

- 一致性比较忽略 `DataUpdatedAt`、通道元数据、签名图片 URL；`Photos` 比较数量而非 URL
- 可选 PDF/Image URL 缺失输出 warning，不掩盖标题/公开号/法律状态等核心差异
- 专利 MCP/API/CLI 全部经过 Credits 账本
- 专利 CLI 可执行文件预检：找不到时不调用、不计费
- 专利 MCP snake_case 自动规范化为 API/CLI `Data.*`
- JP1836429S 真实 API/CLI 测试：核心字段一致

## R6.5.1 热修复

- `Code!=0` 但响应含 `RequestConsumed`：按实际扣费入账，状态仍为 `FAILED`
- 失败响应无费用：`FAILED_COST_UNKNOWN`，保留估算预算，不按 0 处理
- 超时/断连：保留 `reserved_credits`，后续调用受同一预算约束
- 失败后重试：每次请求分别入账
- 跨进程相同请求：只执行 1 次
- 日预算：按 UTC 日期重置
- `ledger` 输出 `cost_status / actual_credits / charged_credits / unknown_cost_rows`

## R6.5 基础能力

- **动态路由**：`routing_policy.py`
  - 简单查询只调用 1 个 Skill
  - Listing、广告等中等任务只选相关 2-5 个 Skill
  - 完整选品按 G0-G9 分阶段执行，不一次调用 19 个 Skill
  - 预算不足 → `BLOCKED_BUDGET`
  - 硬闸门失败 → `STOPPED_BY_GATE`

- **MCP 调用治理**：`call_governor.py`
  - 请求指纹与 TTL cache
  - 同请求并发去重
  - 最大并发控制
  - 日 Credits 预算硬上限
  - `RequestConsumed` 实际扣点回写
  - 失败/错误 payload 不缓存
  - MCP/CLI 业务数据一致性比较

- **真实证据回放**：`evidence_replay.py`
  - 广告 STR/广告输入
  - 1688 原始 detail/variations
  - 专利成功/错误/空详情
  - 利润 `decision_status` 与 `data_quality`
  - 每个输入文件 SHA-256 入账
  - 只读，不发起新调用，不消耗 Credits

- 保留 R6.4 的 STR 校准、动作证据比例、供应商报价闸门、全类目批跑计划和专利多通道降级。

## 真实回放样例

宠物喂食器 `B0DCFW2LQT` 使用已有真实证据回放：

- 1688 详情与 SKU 变体：尺寸 `27.5×25.5×27.5 cm`，与目标 `34.8×20.4×20.19 cm` 不匹配
- 3 个专利详情响应：真实 `server_error`
- 利润结果：含估算字段
- 广告输入：Search Term Report 为空

回放结论：`CAUTION`，`can_claim_go=false`。

样例：[replay-result.json](docs/R6.5-REPLAY/pet-feeder-b0dcfw2lqt/replay-result.json)

## 安装

macOS：

```bash
python3 install.py
```

Windows：

```powershell
python install.py
```

覆盖旧版本：

```bash
python3 install.py --force
```

安装后：

```bash
python3 Amazon全链路-卖家版/doctor.py --dest ~/.codex/skills
```

## 推荐环境变量

```bash
export SORFTIME_DAILY_CREDIT_BUDGET=500
export SORFTIME_MAX_CONCURRENCY=3
```

- `SORFTIME_DAILY_CREDIT_BUDGET`：当日 Credits 硬上限
- `SORFTIME_MAX_CONCURRENCY`：最大并发
- `SORFTIME_GOVERNOR_DB`：治理账本 SQLite 路径
- `SORFTIME_ESTIMATED_CREDITS`：未知工具的单次成本，需人工核对
- `SORFTIME_GOVERNOR_DEBUG=1`：打印缓存命中

## 验证

```bash
python3.12 tests/run_all.py
python3 verify_package.py
python3 verify_installed.py --dest /tmp/amazon-r65-install
python3 doctor.py --dest /tmp/amazon-r65-install --strict
```

## 文件

- [R6.5.3 地图验收](docs/R6.5.3-MAP-ACCEPTANCE.html)
- [R6.5.2 通道治理验收](docs/R6.5.2-ACCEPTANCE.html)
- [R6.5 验收报告](docs/R6.5-ACCEPTANCE.html)
- [真实回放结果](docs/R6.5-REPLAY/pet-feeder-b0dcfw2lqt/replay-result.json)
- [路由样例](docs/R6.5-DEMO/routing-simple.json)
- [硬闸门停止样例](docs/R6.5-DEMO/routing-gate-stop.json)
- [预算阻断样例](docs/R6.5-DEMO/routing-budget-stop.json)
- [调用治理压力模拟](docs/R6.5-VERIFICATION/governor-stress.json)
- 历史验收：[R6.4](docs/R6.4-ACCEPTANCE.html)

## 边界

- 离线压力测试不等于真实 MCP 压测。
- 真实回放不等于新的 API 调用。
- 没有真实 STR 不能生成正式广告调价结论。
- 279 个类目槽位是计划，不等于 279 个真实商品已完成。
- 专利结果是商业风险初筛，不替代律师 FTO。
- 不把 OFFLINE PASS 写成商业 GO。

## 署名

Sorftime zany——19123091350  
联系方式：zany 19123091350（微信同号）  
数据服务入口：https://www.sorftime.com/zh-CN/plug/installdoc?tag=QURKV0Qy  
专属优惠码：`686868`（购买 / 续费结算时填写）
