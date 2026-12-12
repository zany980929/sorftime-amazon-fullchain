# Job Map 与 Opportunity Score

## 用途

用于把站外需求从“痛点描述”转成可验证的用户结果。只有用户提供 importance / satisfaction 时才计算 Opportunity Score，不用模型猜分。

## 结构

```json
{
  "job_statement": "用户在什么场景完成什么任务",
  "steps": [
    {
      "name": "进入场景",
      "outcomes": [
        {"statement": "不接触公共表面", "importance": 9, "satisfaction": 3}
      ]
    }
  ]
}
```

## 公式

```text
opportunity_score = importance + max(importance - satisfaction, 0)
```

- importance / satisfaction 范围 1–10；
- score ≥15：critical；
- score 10–14.9：significant；
- score <10：low。

## 禁止

- 没有真实访谈、问卷或用户输入时，不得伪造 importance/satisfaction；
- 不得把 Amazon 销量当作 importance；
- 不得把竞品评分当作 satisfaction。
