# Ad Decision Engine Schema

## 输入

```json
{
  "as_of": "2026-12-05",
  "business_profile": "jingpin",
  "product_stage": "growth",
  "target_acos": 0.25,
  "breakeven_acos": 0.35,
  "daily_budget": 20,
  "spend_today": 10,
  "inventory_days": 30,
  "baseline_ctr": 0.004,
  "baseline_cvr": 0.05,
  "search_term_rows": [],
  "keyword_snapshots": [],
  "placements": {},
  "listing_signals": {}
}
```

## 输出

```json
{
  "status": "READY | DEGRADED | BLOCKED | NO_ACTION",
  "execution_mode": "RECOMMEND_ONLY",
  "actions": [
    {
      "rule_id": "BID-001",
      "priority": "P2",
      "action_type": "raise_bid",
      "action": "...",
      "reason": "...",
      "requires": [],
      "stop_condition": "...",
      "keyword": "..."
    }
  ],
  "role_views": {
    "seller": {},
    "developer": {},
    "product_manager": {}
  }
}
```

## 硬约束

- 没有 `Search Term Report` 或 `keyword_snapshots` → `BLOCKED`，不输出加价/降价。
- 同一域出现相反动作 → `HOLD`，不自动执行。
- P0 库存、合规、账号风险优先于利润和排名。
- `profit` 不能当净利润；广告决策必须读取经营贡献和盈亏平衡。
- 规则目录必须通过唯一 ID、90 条规则/9 组、停止条件与 requires 检查。


## STR Calibration（R6.4）

`scripts/ad_calibration.py` 是广告决策前的数据质量与回归校准层。其输出不能与 `ad_decision_engine.py` 的 `READY` 混为一谈：

```json
{
  "status": "BLOCKED | UNLABELED | CALIBRATED | DEGRADED",
  "data_status": "DATA_UNAVAILABLE | OBSERVED_STR_LOADED",
  "can_generate_bid_actions": false,
  "labels": {
    "accuracy": null,
    "macro_recall": null,
    "confusion": []
  },
  "rule_evidence_coverage": {
    "rules_total": 90,
    "evidence_ready": 0,
    "blocked": 90,
    "readiness_pct": 0.0
  },
  "claim_boundary": "..."
}
```

- 无 STR → `BLOCKED / DATA_UNAVAILABLE`
- 有 STR 无标签 → `UNLABELED`
- 有标签且 `accuracy >= 0.8` → `CALIBRATED`
- 有标签但准确率不足 → `DEGRADED`
- 90 条规则的字段可评估率不是准确率，也不是“全部已真实校准”

`ad_decision_engine.py --calibration <file>` 会读取该报告。校准状态为 `BLOCKED` 或 `DEGRADED` 时，竞价、预算、否词/收割动作全部冻结并输出 HOLD。
