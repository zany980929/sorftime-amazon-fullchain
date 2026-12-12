# 行为强度分类法

> 适用于 Amazon 全站点。
> 本文件定义站外需求信号中用户行为的强度分级，用于 [off-platform-evidence-grading.md](../../../09-VOC与竞品/amz-offplatform-demand-radar/references/evidence-grading.md) 的 A/B/C/D 门槛判定。

## 一、为什么需要行为强度分类

JTBD 五个行为信号（放弃/妥协/替代/差异/改造）描述了"用户做了什么"，但没有量化"用户做得有多强烈"。同样是"妥协"信号：
- "这个不太好用"（complaint）——只能证明不满意
- "我现在只能用塑料袋把衣服和地板隔开"（workaround）——暴露了需要替代的动作

后者对产品开发的指引价值远高于前者。

## 二、三级行为强度

### strong（强行为）— 权重 1.0

满足以下任一条件：

| 类型 | 定义 | 识别特征 | 示例 |
|---|---|---|---|
| **明确求助** | 用户主动寻求解决方案 | 疑问句式 + 具体场景 | "Is there anything that actually keeps clothes dry in a public shower?" |
| **自制改装** | 用户自己动手改造现有产品或 DIY 方案 | 描述改造步骤 + 材料 + 结果 | "I rigged up a carabiner with a shower curtain ring to hang my bag" |
| **现有方案抱怨** | 用户对已有产品/方案表达强烈不满并说明原因 | 负面评价 + 具体缺陷 + 使用场景 | "This shower caddy is useless, the hooks don't fit on any shower head I've tried" |

**strong 行为的价值**：直接暴露了用户愿意付出操作成本来解决问题，是产品化的最强信号。

### medium（中等行为）— 权重 0.5

满足以下条件：

| 类型 | 定义 | 识别特征 | 示例 |
|---|---|---|---|
| **明确问题描述** | 用户描述了问题但未主动求助或改装 | 陈述句 + 具体困难 | "I keep having trouble finding a place to put my clean clothes in the gym shower" |
| **经验分享** | 用户分享使用某产品的经验（含正负面） | 描述使用过程 + 结果评价 | "I tried using a hanging organizer but it gets wet from the steam" |

**medium 行为的价值**：确认问题存在，但用户尚未主动寻找替代方案。需要更多样本验证。

### weak（弱行为）— 权重 0.2

满足以下条件：

| 类型 | 定义 | 识别特征 | 示例 |
|---|---|---|---|
| **间接提及** | 在讨论其他话题时间接提到相关困难 | 不以该问题为主话题 | "Yeah shower situations at gyms are always annoying" |
| **一般性讨论** | 对品类/场景的泛泛讨论 | 无具体使用经历 | "Has anyone used those shower caddies?" |

**weak 行为的价值**：仅作为背景信号，不参与需求证据门槛计数。

## 三、compromise 信号的子类拆分

JTBD 五信号中的"妥协"信号需要进一步拆分为两个子类：

### compromise_complaint（抱怨型妥协）

用户表达不满，但未描述补偿行为。

- 特征："这个不好用" / "能用但……" / "凑合着用"
- 价值：只能证明用户不满意，不能暴露需要替代的动作
- 权重：等同于 medium 行为

### compromise_workaround（补偿型妥协）

用户描述了自己用什么方式凑合解决问题。

- 特征："我现在只能……" / "我的办法是……" / "我只好用 X 代替"
- 价值：暴露了产品真正需要替代的动作——这是产品化的核心指引
- 权重：等同于 strong 行为

**核心原则**：用户说"我现在只能这样做"，才暴露了产品真正需要替代的动作。

## 四、作者类型分类

每条站外信号还需标注作者类型，用于 A/B/C/D 门槛中的"主动需求作者"计数：

| 作者类型 | 定义 | 示例 |
|---|---|---|
| **主动需求作者** | 明确表达需要解决方案或寻求推荐 | 发帖求助、询问推荐 |
| **个人经历回复者** | 分享自己使用某产品/方案的个人经历 | 回复中描述自己的使用经验 |
| **建议回复者** | 给他人提供使用建议或推荐 | 回复中推荐某产品或方法 |
| **强行为作者** | 描述了 DIY 改装、自制方案或明确补偿行为 | 描述自己动手解决问题的过程 |

## 五、记录格式

```json
{
  "item_id": "reddit_t3_abc123",
  "platform": "reddit",
  "behavior_strength": "strong",
  "behavior_type": "compromise_workaround",
  "author_type": "strong_behavior_author",
  "user_quote": "I currently just use a plastic bag to keep my stuff off the floor at the gym",
  "action_being_substituted": "placing clean clothes on dirty/wet surfaces",
  "operational_cost_to_user": "medium",
  "scenario": "public shower / gym locker room",
  "published_at": "2026-11-15",
  "subreddit": "r/Fitness"
}
```

## 六、多语言适配

行为强度分类基于用户行为的语义特征，不依赖特定语言。各站点的适配要点：

| 站点 | 语言 | 求助词特征 | 抱怨词特征 | 补偿行为特征 |
|---|---|---|---|---|
| US/GB/AU/CA | 英语 | "Is there...", "Anyone know...", "Looking for..." | "useless", "terrible", "waste of money" | "I just use...", "My workaround is...", "I ended up..." |
| DE | 德语 | "Gibt es...", "Weiß jemand...", "Suche..." | "sinnlos", "schrecklich", "Geldverschwendung" | "Ich benutze einfach...", "Mein Trick ist..." |
| FR | 法语 | "Existe-t-il...", "Quelqu'un sait...", "Je cherche..." | "inutile", "terrible", "gaspillage d'argent" | "J'utilise juste...", "Mon astuce est..." |
| JP | 日语 | 「何か…ないかな」「…教えて」「…探してる」 | 「使えない」「最悪」「お金の無駄」 | 「とりあえず…使ってる」「工夫して…」 |
| ES/MX | 西班牙语 | "¿Hay algo...", "¿Alguien sabe...", "Busco..." | "inútil", "terrible", "desperdicio de dinero" | "Simplemente uso...", "Mi truco es..." |
| IT | 意大利语 | "C'è qualcosa...", "Qualcuno sa...", "Cerco..." | "inutile", "terribile", "spreco di soldi" | "Uso semplicemente...", "Il mio trucco è..." |
| BR | 葡萄牙语 | "Tem algo...", "Alguém sabe...", "Procuro..." | "inútil", "terrível", "desperdício de dinheiro" | "Eu apenas uso...", "Meu truque é..." |
| IN | 英语/印地语 | 英语为主，同 US | 同 US | 同 US |
| AE | 阿拉伯语/英语 | "هل يوجد...", "هل يعرف أحد..." | "عديم الفائدة" | "أستخدم فقط..." |

### 海外平台适配

只使用 Reddit、论坛、YouTube、TikTok、Instagram、Quora 等海外公开内容。行为强度仍按 strong / medium / weak 分类；播放量和点赞数不参与强度判定。

## 七、与 JTBD 五信号的映射

| JTBD 信号 | 可选行为强度 | 备注 |
|---|---|---|
| 放弃 | strong（放弃并寻求替代）/ medium（放弃但未寻求） | 强行为 = 明确表达放弃并求助 |
| 妥协 | compromise_workaround（strong）/ compromise_complaint（medium） | **必须区分**补偿行为和抱怨 |
| 替代 | strong（主动使用替代品）/ medium（被动使用） | 跨品类替代是 strong |
| 差异 | 不适用行为强度 | 差异是场景维度的信号，不按强度分 |
| 改造 | strong（DIY 改装是最高强度信号） | 改造信号几乎总是 strong |

每个信号仍必须落到：`任务 → 现有替代 → 未完成点 → 可验证产品假设 → 证据`。
