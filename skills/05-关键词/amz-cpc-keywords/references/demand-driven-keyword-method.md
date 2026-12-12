# 需求驱动关键词生成法

> 适用于 Amazon 全站点（US/GB/DE/FR/IN/CA/JP/ES/IT/MX/AE/AU/BR/SA）。
> 核心原则：**先准确描述用户任务和限制，再看有无购买意图，最后才参考搜索量。**
> 搜索量只能告诉我有多少人在搜索这个词，不能证明这个词就是我要寻找的需求。

## 一、方法论定位

传统关键词研究从产品出发：已知产品名 → 拓展关键词 → 看搜索量。
需求驱动关键词从需求出发：已知站外需求 → 提取需求词 → 映射到 Amazon 关键词 → 验证搜索量。

两种模式的对比：

| 维度 | 传统模式 | 需求驱动模式 |
|---|---|---|
| 起点 | 产品名/竞品 ASIN | 站外需求线索 |
| 关键词生成顺序 | 产品 → 拓展 → 搜索量 | 需求语境 → 购买意图 → 搜索量 |
| 核心维度 | 搜索量为主 | 语义契合度为主 |
| 适用场景 | 已有明确产品方向 | 从需求发现产品方向 |

## 二、三类关键词

### 1. 直接需求词（Direct Demand）

描述用户要解决的问题，不含具体产品形态。

- 生成方式：从站外需求的 demand_statement 和痛点聚类中提取
- 特征：描述问题而非解决方案
- 示例：
  - "temporary clothes storage shower"（不是 "shower caddy"）
  - "keep drinks cold in car"（不是 "car cooler"）
  - "organize craft supplies small space"（不是 "craft storage box"）

### 2. 功能描述词（Functional Description）

描述解决方案需具备的功能，但仍不锁定具体产品形态。

- 生成方式：从站外需求的产品假设 requirements 中提取
- 特征：描述功能而非产品
- 示例：
  - "waterproof hanging organizer"（描述功能：防水+悬挂+收纳）
  - "insulated cup holder car"（描述功能：保温+杯架+车载）
  - "vertical vinyl roll storage"（描述功能：竖直+卷材+收纳）

### 3. 相邻品类词（Adjacent Category）

仅作背景参考，不作为主攻词。

- 生成方式：从 Amazon 类目搜索中获取相关品类词
- 特征：现有品类名，但可能不完全匹配需求
- 示例：
  - "shower caddy"（相邻品类，但不一定是最终产品形态）
  - "car cup holder"（相邻品类）
  - "craft storage"（相邻品类）
- **使用规则**：相邻品类词仅用于 Amazon 搜索结果的覆盖度检查，不作为广告主攻词

## 三、关键词评分公式

```
综合评分 = relevance × 0.45 + heat × 0.35 + verifiability × 0.20
```

### relevance（语义契合度，权重 0.45）

衡量关键词与站外需求的语义匹配程度。

- 来源：站外需求线索的痛点聚类 + 触发词 + demand_statement
- 计算方式：base_queries 中的需求词在关键词中的 token 命中率
- 取值范围：0-1
- 示例：
  - 需求词 = ["temporary", "clothes", "storage", "shower"]
  - 关键词 = "temporary clothes storage shower" → 4/4 = 1.0
  - 关键词 = "shower caddy hanging" → 1/4 = 0.25
  - 关键词 = "waterproof hanging organizer" → 0/4 = 0.0（但功能匹配，人工调至 0.6）

**注意**：relevance 不等于字面匹配。功能描述词即使不含需求原文，只要语义匹配也应给分。

### heat（搜索热度，权重 0.35）

衡量关键词在 Amazon 上的搜索量。

- 来源：Sorftime `keyword_detail`（MCP）或 `KeywordRequest`（CLI）
- 取值范围：0-1，归一化到基准值
- **缺失时显示 0 或偏低，不代表真实搜索量为 0**
- 计算方式：`min(1, monthly_search_volume / baseline)`，baseline 取品类均值

### verifiability（可验证性，权重 0.20）

衡量关键词在 Amazon 上是否有足够的商品供给来验证需求。

- 来源：Sorftime `keyword_search_results`（MCP）或 `KeywordSearchResults`（CLI）
- 取值范围：0-1，归一化到基准值 10
- 计算方式：`min(1, related_product_count / 10)`
- 含义：关联商品数太少 → 可能是太新或太小众；关联商品数适中 → 需求可验证

## 四、生成流程

```
Step 1: 从站外需求线索提取需求语境
   ├── demand_statement
   ├── 痛点聚类 + 触发词
   ├── 补偿行为描述
   └── 产品假设 requirements

Step 2: 生成三类关键词
   ├── 直接需求词（3-5 个）
   ├── 功能描述词（3-5 个）
   └── 相邻品类词（2-3 个，仅背景）

Step 3: Sorftime 验证
   ├── keyword_detail → 搜索量 + CPC（heat 维度）
   ├── keyword_extends → 拓展词
   └── keyword_search_results → 关联商品数（verifiability 维度）

Step 4: 评分排序
   └── 综合评分 = relevance×0.45 + heat×0.35 + verifiability×0.20

Step 5: 输出
   ├── Top 5 需求驱动关键词
   ├── Amazon 搜索结果验证
   └── 接入 amz-listing-creator 的关键词覆盖清单
```

## 五、Sorftime 工具映射

### MCP 通道

| 工具 | 用途 | 评分维度 |
|------|------|---------|
| `keyword_detail` | 关键词搜索量/CPC/转化 | heat |
| `keyword_extends` | 拓展关键词 | 扩大候选池 |
| `keyword_search_results` | SERP 产品分布 | verifiability |
| `keyword_trend` | 趋势 | 辅助判断 |
| `keyword_search_from_name` | 自然语言搜索关键词 | 扩大候选池 |

### CLI 通道

```bash
# 关键词详情（搜索量/CPC）
scripts/cli_call.sh KeywordRequest '{"keyword": "temporary clothes storage"}' --domain 1

# 关键词拓展
scripts/cli_call.sh KeywordExtends '{"keyword": "waterproof hanging organizer", "pageIndex": 1, "pageSize": 100}' --domain 1

# 搜索结果产品分布
scripts/cli_call.sh KeywordSearchResults '{"keyword": "temporary clothes storage", "pageIndex": 1, "pageSize": 50}' --domain 1

# 自然语言搜索关键词
scripts/cli_call.sh KeywordSearchFromName '{"name": "keep clothes dry in shower"}' --domain 1
```

非 US 站点加 `--domain <N>`。

## 六、多站点适配

| 站点 | domain | 语言 | 需求词语言 | 注意事项 |
|---|---|---|---|---|
| US | 1 | 英语 | 英语 | 默认 |
| GB | 2 | 英语 | 英语 | 英式用词（boot vs trunk） |
| DE | 3 | 德语 | 德语 | 需求词和 Amazon 关键词都用德语 |
| FR | 5 | 法语 | 法语 | 同上 |
| IN | 4 | 英语/印地语 | 英语为主 | 部分品类需印地语 |
| CA | 6 | 英语/法语 | 英语为主 | 魁北克区需法语 |
| JP | 7 | 日语 | 日语 | 日语需求词 |
| ES | 8 | 西班牙语 | 西班牙语 | 西班牙语（欧洲） |
| IT | 9 | 意大利语 | 意大利语 | 意大利语 |
| MX | 11 | 西班牙语 | 西班牙语 | 西班牙语（拉美） |
| AE | 12 | 阿拉伯语/英语 | 双语 | 英语+阿拉伯语 |
| AU | 13 | 英语 | 英语 | 澳式英语 |
| BR | 14 | 葡萄牙语 | 葡萄牙语 | 葡萄牙语 |
| SA | 15 | 阿拉伯语 | 阿拉伯语 | 阿拉伯语 |

**关键**：站外需求线索的语言必须与目标 Amazon 站点的语言一致。英语站点的需求线索用英语生成关键词；德语站点的需求线索用德语生成关键词。

## 七、输出格式

```json
{
  "demand_driven_keywords": {
    "demand_source": {
      "lead_id": "unique-lead-id",
      "demand_statement": "公共洗浴环境中，用户缺少可控、洁净、随身的临时置物空间",
      "evidence_grade": "B"
    },
    "keywords": [
      {
        "keyword": "temporary clothes storage shower",
        "type": "direct_demand",
        "relevance": 1.0,
        "heat": 0.4,
        "verifiability": 0.6,
        "composite_score": 0.71,
        "monthly_search_volume": 1200,
        "cpc": 0.85,
        "related_product_count": 6,
        "amazon_search_url": "https://www.amazon.com/s?k=temporary+clothes+storage+shower"
      },
      {
        "keyword": "waterproof hanging organizer",
        "type": "functional_description",
        "relevance": 0.6,
        "heat": 0.8,
        "verifiability": 0.9,
        "composite_score": 0.75,
        "monthly_search_volume": 5400,
        "cpc": 1.20,
        "related_product_count": 12
      },
      {
        "keyword": "shower caddy",
        "type": "adjacent_category",
        "relevance": 0.3,
        "heat": 1.0,
        "verifiability": 1.0,
        "composite_score": 0.69,
        "monthly_search_volume": 27000,
        "cpc": 2.10,
        "related_product_count": 50,
        "note": "相邻品类词，仅作背景参考，不建议作为主攻词"
      }
    ],
    "top_5": [...],
    "coverage_notes": "第 4-5 个关键词等待真实查询结果，不用泛词补位"
  }
}
```

## 八、禁止规则

1. **不用泛词补位**：第 4-5 个关键词如果搜索量或可验证性数据缺失，等待真实查询结果，不用 "storage" "organizer" 等泛词填充
2. **不把相邻品类词当主攻**：相邻品类词的 heat 可能很高，但 relevance 低，综合评分不应排第一
3. **不脱离需求语境**：所有关键词必须能追溯到一个站外需求线索
4. **不混淆需求来源**：直接需求词来自站外需求；Amazon ABA 词来自站内搜索——两者不在同一维度

## 九、与现有关键词工作流的衔接

需求驱动关键词模式不替代现有的 4 分类（核心词/长尾词/场景词/痛点词）体系，而是作为其上游输入：

```
站外需求线索
   │
   ▼
需求驱动关键词生成（本文件）
   │ 输出：Top 5 需求驱动关键词 + 三类词
   ▼
现有 4 分类词库构建
   │ 直接需求词 → 痛点词分类
   │ 功能描述词 → 场景词/长尾词分类
   │ 相邻品类词 → 核心词分类（仅参考）
   ▼
amz-listing-creator（埋词）+ amz-ad-planning（投放）
```

当用户从站外需求发现模式进入时，优先使用需求驱动关键词作为种子词，再走现有的 keyword_extends / product_traffic_terms / competitor_product_keywords 拓展流程。
