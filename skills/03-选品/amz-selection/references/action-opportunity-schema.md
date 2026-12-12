# Action Opportunity Schema

## `action_map.json`

```json
{
  "scenario": "厨房做饭",
  "persona": "租房、小厨房、讨厌清洁",
  "environment": "家庭厨房",
  "trigger": "准备一顿家常饭",
  "actions": [
    {
      "action_id": "A1",
      "sequence": 1,
      "name": "洗菜",
      "goal": "把蔬菜洗干净",
      "context": "水槽较小",
      "frictions": [
        {
          "name": "水花外溅",
          "frequency": 5,
          "severity": 4,
          "willingness": 4,
          "complexity": 2,
          "clarity": 5,
          "difference": 4,
          "cross_platform_evidence": 4,
          "compliance_risk": 1
        }
      ],
      "alternatives": ["毛巾", "盆"],
      "product_hypotheses": [
        {
          "name": "水槽挡水条",
          "mechanism": "阻挡水花",
          "evidence_ids": ["t3_xxx"],
          "amazon_keywords": ["sink splash guard"],
          "competitor_asins": []
        }
      ]
    }
  ]
}
```

所有 1-5 分字段必须是数字；缺字段时不得自动补成高分。
