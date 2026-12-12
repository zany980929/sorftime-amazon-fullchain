# Action Graph Schema

## 结构

```text
Scenario
  → Persona / Constraints
  → Action DAG
  → Friction
  → Workaround
  → Opportunity
  → Validation
```

## 节点最小字段

```json
{
  "action_id": "PREFIX-001",
  "name": "动作名称",
  "sequence": 1,
  "category": "动作类别",
  "goal": "完成标准",
  "depends_on": [],
  "parallel_with": [],
  "optional": false,
  "retryable": true,
  "loop_back_to": null,
  "preconditions": [],
  "objects": [],
  "persona_refs": [],
  "constraints": [],
  "success_condition": "",
  "frictions": []
}
```

## Friction

类型只能是：

```text
physical / cognitive / emotional / environmental / social
```

证据等级只能是：

```text
observed / derived / hypothesis
```

`observed` 必须有 `evidence_refs`；没有证据的内容只能是 `derived` 或 `hypothesis`。

## Opportunity

```json
{
  "opportunity_id": "O1",
  "name": "产品机会",
  "mechanism": "为什么可能解决摩擦",
  "feature": "首版功能",
  "why_now": "为什么现在值得做",
  "risk": [],
  "amazon_keywords": [],
  "competitor_asins": [],
  "supplier_questions": [],
  "patent_questions": [],
  "sample_tests": [],
  "evidence_level": "observed / derived / hypothesis",
  "evidence_refs": []
}
```

## 证据比例（R6.4）

```json
{
  "evidence_counts": {"observed": 4, "derived": 1, "hypothesis": 2},
  "evidence_ratios": {"observed": 0.5714, "derived": 0.1429, "hypothesis": 0.2857},
  "observed_ratio": 0.5714,
  "sample_eligible": true
}
```

## 决策

- `SAMPLE`：动作分 >= 75，且 `observed_ratio >= 0.40`，且至少一条 OBSERVED
- `EXPLORE`：OBSERVED/DERIVED 且动作分 >= 55
- `HOLD`：证据不足、OBSERVED 占比不足 40% 或分数偏低

动作机会分不等于选品商业分；最终选品仍需市场、供应链、专利、利润验证。
