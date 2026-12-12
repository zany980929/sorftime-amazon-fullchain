# 日报字段

## 必填

- lead_id / lead_name
- demand_statement
- audience / scene / constraints
- task_actions
- compensation_actions
- pain_clusters
- facts / inferences / hypotheses
- counter_evidence
- grade / metrics / decision_gate
- signal_type_counts
- evidence_integrity（missing_url_pct / missing_author_pct / missing_root_pct / missing_published_at_pct / unverifiable_pct）
- opportunity_scores（仅在用户提供 Job Map 时）
- next_actions / stop_conditions
- expressions（原始正文、平台、URL、时间、证据哈希）

## 禁止

- 把 `inference` 写成 `fact`。
- 无原始链接却写“已复核”。
- 用 Amazon 销量或 1688 有货替代站外需求证据。
- 把商业内容和自然用户表达混在一起。
- 为了凑满候选而伪造动作或产品假设。
