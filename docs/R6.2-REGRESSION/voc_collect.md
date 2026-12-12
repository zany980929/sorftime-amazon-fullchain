## VOC 样本状态

- 样本 ASIN：`B0G2KJ8V5R`
- nodeId：`166099011`
- status：`DEGRADED_NEIGHBOR_SAMPLES`
- data_status：`NO_REVIEWS_FOR_SAMPLE`
- 评论数：300
- 数据来源：sorftime_category_products_neighbor_reviews

### 降级来源

- 原样本：`B0G2KJ8V5R`（NO_REVIEWS_FOR_SAMPLE）
- 原因：sample_returned_zero_reviews
- 邻居样本 ASIN：`B00NHQFA1I`, `B09JKVKC47`, `B00NHQF6MG`

### 邻居样本明细（同类目参考，不并入目标 ASIN 统计）

| ASIN | RatingsCount | 取得评论数 | data_status |
|---|---|---|---|
| B00NHQFA1I | 58536 | 100 | READY |
| B09JKVKC47 | 34400 | 100 | READY |
| B00NHQF6MG | 32857 | 100 | READY |

### 限制

- sample_no_reviews
- neighbour_sample_substitution_not_same_asin

> 已用同 nodeId 邻居样本降级；邻居评论只作同类目参考，不代表目标 ASIN 的 VOC。
