# Listing Policy Snapshot Schema

```json
{
  "marketplace": "US",
  "category": "Home & Kitchen",
  "captured_at": "2026-11-29T12:00:00+08:00",
  "sources": [
    {
      "url": "https://sellercentral.amazon.com/...",
      "title": "Official page title",
      "retrieved_at": "2026-11-29T12:00:00+08:00",
      "text": "Relevant official text",
      "sha256": "64-char-sha256"
    }
  ],
  "rules": {
    "title": {"max_chars": 200, "forbidden_patterns": []},
    "bullets": {"min_count": 3, "max_count": 5, "max_chars_each": 500},
    "description": {"max_chars": 2000},
    "images": {"min_count": 3, "main_background": "white"},
    "claims": {"forbidden_patterns": []}
  }
}
```

字段值只来自官方快照，不从旧 Skill 文案继承。规则缺失时输出警告/缺口，不默认合规。

## Listing Audit

```json
{
  "status": "FINAL_POLICY_VERIFIED|DRAFT_POLICY_VIOLATION|DRAFT_POLICY_STALE|DRAFT_POLICY_UNVERIFIED",
  "marketplace": "US",
  "category": "",
  "snapshot_captured_at": "",
  "source_urls": [],
  "violations": [{"code": "", "message": "", "rule": ""}],
  "warnings": [],
  "checked_rules": {}
}
```
