# 全链路 `status.json` / `missing.json` 契约

## `status.json`

每次运行必须写入 11 个阶段：`G0, G0.5, G1, G2, G3, G4, G5, G6, G7, G8, G9`。

每个阶段至少包含：

```json
{
  "state": "PASS | BLOCKED | DEGRADED | SKIPPED | NOT_RUN",
  "timestamp": "ISO-8601 UTC",
  "evidence_path": "相对路径或 null",
  "evidence_type": "observed | observed_cached | derived | user_input | none",
  "reason": "人类可读原因",
  "gate_reasons": [],
  "attempts": 0
}
```

汇总由 `status_store.py` 计算：`amazon_validation_status` 从 G2/G3 推导，不能恒为 `not_run`；有任何 `BLOCKED` 时 `can_claim_go=false`。

## `missing.json`

```json
{
  "aborted": true,
  "aborted_at": "G4",
  "counts": {"blocking": 1, "degraded": 0},
  "items": [{"stage": "G4", "code": "STAGE_GATE_FAILED", "severity": "blocking", "what_would_fix": "..."}]
}
```

空数据、未执行、降级和阻断必须分开记录；“没查”不能写成“没有风险/没有需求”。

## `capability_status.json`

`capability_probe.py` 读取 `capability-matrix.json`，逐项记录 `available / state / degrade_mode`。无图、无官方政策快照、无专利接口时，报告必须显示对应降级模式。
