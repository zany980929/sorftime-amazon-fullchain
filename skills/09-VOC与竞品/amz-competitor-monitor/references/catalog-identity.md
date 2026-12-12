# Catalog Identity Detection

## 用途

检测“当前标题/ProductType”和“历史评论语义”是否描述同一个产品概念。适合发现旧 Listing 改品、评论污染、变体错挂或目录历史复用。

## 调用

```bash
python3 scripts/catalog_identity.py \
  --product product_request.json \
  --voice customers_say.json \
  --output catalog_identity.json
```

Seller Health 可以自动调用：

```bash
python3 scripts/seller_health_triage.py \
  --input seller_health.json \
  --product product_request.json \
  --voice customers_say.json \
  --output seller_health_result.json
```

状态：

- `MATCH`：目录和评论概念有交集。
- `MISMATCH`：评论描述的是另一个产品概念。
- `UNKNOWN`：概念词不足，不能判断。

`MISMATCH` 只表示需要 catalog review，不直接断言违规或评论造假。
