# Social Insight Output Schema

## `social_evidence.jsonl`

追加写入，不清空已有台账：

```json
{
  "captured_at": "ISO-8601",
  "channel": "sorftime-social",
  "evidence_type": "observed|missing",
  "payload_sha256": "64-char-sha256",
  "run_id": "social-...",
  "item_count": 20,
  "items": []
}
```

## `social_items.json`

```json
{
  "platform": "reddit|quora",
  "content_type": "post|question|comment|answer",
  "id": "t3_xxx | t1_xxx | numeric",
  "parent_id": "",
  "post_id": "t3_xxx",
  "subreddit": "coffee",
  "flair": "",
  "query": "",
  "matched_queries": [],
  "query_types": [],
  "title": "",
  "text": "",
  "author": "",
  "published_at": "",
  "score": 0,
  "comment_count": 0,
  "answer_count": 0,
  "view_count": 0,
  "url": "",
  "depth": 0,
  "is_submitter": false,
  "is_stickied": false,
  "is_deleted": false,
  "media_urls": [],
  "relevance": true,
  "relevance_score": 0,
  "relevance_reasons": [],
  "analysis": {
    "sentiment": "positive|negative|neutral|mixed",
    "positive_aspects": [],
    "negative_aspects": [],
    "wishes": [],
    "workarounds": [],
    "purchase_intent": "strong|positive|neutral|negative"
  }
}
```

## `social_insights.json`

```json
{
  "scenario": "",
  "run_id": "",
  "captured_at": "",
  "quality_status": "INSUFFICIENT|SINGLE_SOURCE_SIGNAL|MULTI_SOURCE_SIGNAL",
  "sample": {
    "total": 0,
    "relevant": 0,
    "reddit": 0,
    "quora": 0,
    "posts": 0,
    "comments_or_answers": 0
  },
  "sentiment_distribution": {},
  "top_positive_aspects": [],
  "top_negative_aspects": [],
  "top_wishes": [],
  "purchase_intent": {},
  "top_subreddits": [],
  "positive_quotes": [],
  "negative_quotes": [],
  "wish_quotes": [],
  "items": [],
  "limitations": []
}
```

## CSV

UTF-8 BOM，一行一个帖子/评论/问题/回答。文本字段正确转义，并对 `= + - @` 开头的值做公式注入防护。

## 禁止

- 不把搜索排序当相关性。
- 不把点赞、浏览或帖子数当销量。
- 不伪造 URL、作者、时间或原话。
- 不把 `missing` 写成“没有痛点”。
- 不自动发帖、回复、投票、私信或绕过登录/验证码。
