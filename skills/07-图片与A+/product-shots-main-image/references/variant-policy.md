# Variant Policy

- `variation_count <= 1`：跳过 `Variants` 模块，保留主图、场景、细节、尺寸和对比图。
- `variation_count > 1`：可使用变体图，但必须逐项保留颜色/容量/尺寸对应关系。
- 缺变体数据时标 `DATA_UNAVAILABLE`，不得把 0 个变体硬套变体模块。
- 类目由 `image-category-profiles.json` 解析；未命中时使用 `general` 并标注降级。
