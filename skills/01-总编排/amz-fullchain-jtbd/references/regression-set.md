# Amazon 回归测试集

## 目标

用固定 ASIN 集合验证 ProductRequest 的核心字段、价格、FBA、评分、评论数、类目、排名和图片是否持续可用。

## 当前基线

```bash
python3 scripts/regression_runner.py \
  --input data/regression_cases_10.json \
  --output data/regression_report_10.json
```

当前真实回归集包含 10 个 Digital Calendars ASIN：

- B0HNF4LWW3
- B0G618GK4S
- B0F1WYX8J6
- B0HMX2KG1M
- B0GZZ46M5N
- B0FVFWH1X6
- B0GKN9H49N
- B0HDXNJ46N
- B0FCRKXWVD
- B0F1F9FQCL

判定：`PASS` 表示核心字段存在且处于合理范围，不代表商业 Go。
