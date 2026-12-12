# Amazon Listing 官方政策来源

## 强制要求

任何标记为 FINAL 的 Listing 必须绑定 168 小时内的 Amazon 官方政策快照。模型记忆、旧文章、竞品页面和内部总结都不算官方依据。

## 来源优先级

1. Amazon Seller Central Help / Product Detail Page Rules
2. 目标 marketplace 的类目 Style Guide / Listing requirements
3. Amazon Product Image Requirements
4. Restricted Products / Compliance / category-specific requirements
5. Amazon Brand Registry / A+ / Brand Story policies
6. Amazon Ads creative and claims policies
7. 适用法律法规与监管机构页面

## 抓取方式

使用 `ego-browser`。在开始浏览器任务前先运行 `ego-browser skill` 并遵循当前指南。必须保存：

- 官方 URL
- 页面标题
- marketplace
- 类目/适用范围
- 抓取时间
- 相关原文
- 页面或原文 SHA-256
- 浏览器通道
- 未能访问/登录失效的原因

## 状态

- `FINAL_POLICY_VERIFIED`：官方快照有效且 Listing 未违反快照规则。
- `DRAFT_POLICY_VIOLATION`：有有效快照，但 Listing 违反规则。
- `DRAFT_POLICY_STALE`：快照超过 168 小时。
- `DRAFT_POLICY_UNVERIFIED`：没有官方快照或快照不合法。

## 禁止

- 未查官方页面就把模型记忆写成“官方最新规则”。
- 把旧版 `≤75`、`5点` 等示例规则覆盖官方快照。
- 用竞品 Listing 替代官方规则。
- 把 `imagegen` 概念图当正式商品图。
