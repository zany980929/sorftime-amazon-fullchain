# Official Fee Schedule

## 快照

- 市场：US
- 官方页面：https://sellercentral.amazon.com/help/hub/reference/external/GTG4BAWSY39Z98Z3
- 抓取日期：2026-11-29
- 本地快照：`official-fee-schedule-us-20261129.json`
- 当前已录入：Office Products、Home & Kitchen、Consumer Electronics、Small Appliances、Furniture。

## 使用

```bash
python3 scripts/fee_schedule.py \
  --snapshot references/official-fee-schedule-us-20261129.json \
  --price 139.99 \
  --category "Office Products" "Digital Calendars" \
  --title "15.6 Digital Calendar" \
  --output data/profit/referral_fee.json
```

```bash
python3 scripts/fee_audit.py \
  --input data/profit/fee_audit_input.json \
  --schedule references/official-fee-schedule-us-20261129.json \
  --output data/profit/fee_audit.json
```

硬规则：

- Fee Schedule 每 168 小时应复核；过期后不能给 FINAL 费用结论。
- 分类匹配不确定时输出 `UNKNOWN_CATEGORY`。
- 官方费率只是预期值，实际仍需 Fee Preview 报告。
