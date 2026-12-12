#!/usr/bin/env python3
# -*- coding: utf-8 -*-
"""Render a self-contained Chinese seller report for overseas demand radar."""
from __future__ import annotations

import argparse
import html
import json
import sys
from datetime import date
from pathlib import Path
from typing import Any

CSS = """
:root{--ink:#172237;--muted:#657184;--paper:#f7f4ee;--card:#fffdf8;--line:#ddd3c5;--accent:#0f766e;--warn:#a55b16;--bad:#a33a3a}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);font:15px/1.7 -apple-system,BlinkMacSystemFont,"PingFang SC","Microsoft YaHei",sans-serif}main{max-width:1180px;margin:0 auto;padding:28px 20px 70px}h1{font-size:34px;line-height:1.2;margin:0 0 8px}h2{font-size:23px;margin:34px 0 14px}h3{font-size:18px;margin:20px 0 8px}p{margin:8px 0}.muted{color:var(--muted)}.hero{background:#15243b;color:#fff;padding:28px;border-radius:20px}.hero .muted{color:#d7e3f2}.kpis{display:grid;grid-template-columns:repeat(4,1fr);gap:12px;margin-top:18px}.kpi{background:rgba(255,255,255,.1);border:1px solid rgba(255,255,255,.2);border-radius:12px;padding:12px}.kpi b{display:block;font-size:22px}.grid{display:grid;grid-template-columns:repeat(2,1fr);gap:16px}.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:18px;box-shadow:0 5px 20px rgba(23,34,55,.05)}.lead{margin:18px 0 26px}.lead-header{display:flex;justify-content:space-between;gap:16px;align-items:flex-start}.badge{display:inline-block;padding:3px 9px;border-radius:99px;font-size:12px;font-weight:700;background:#e6f5ef;color:var(--accent)}.badge.warn{background:#fff0dd;color:var(--warn)}.badge.bad{background:#fbe7e7;color:var(--bad)}.pill{display:inline-block;background:#eef1f5;border-radius:99px;padding:2px 8px;margin:2px 4px 2px 0;font-size:12px}.table-wrap{overflow:auto}.table{width:100%;border-collapse:collapse;background:var(--card);font-size:14px}.table th,.table td{border-bottom:1px solid var(--line);padding:10px;text-align:left;vertical-align:top}.table th{background:#ece5da}.evidence{border-left:3px solid var(--accent);padding:8px 12px;margin:10px 0;background:#f2f8f6}.evidence a{word-break:break-all}.tag{font-size:12px;color:var(--muted)}ul{margin:6px 0 6px 20px;padding:0}li{margin:4px 0}pre{white-space:pre-wrap;word-break:break-word}.footer{margin-top:44px;border-top:1px solid var(--line);padding-top:16px;color:var(--muted);font-size:13px}.empty{border:1px dashed var(--line);padding:22px;border-radius:16px;background:var(--card)}@media(max-width:760px){h1{font-size:28px}.kpis,.grid{grid-template-columns:1fr}.hero{padding:22px}.lead-header{display:block}.table{min-width:760px}}
"""


def _e(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def _list_html(items: Any) -> str:
    if not items:
        return '<p class="muted">暂无</p>'
    if not isinstance(items, list):
        items = [items]
    parts: list[str] = []
    for item in items:
        if isinstance(item, dict):
            name = _e(item.get("name") or item.get("title") or item.get("label") or "未命名")
            detail = _e(item.get("evidence") or item.get("detail") or item.get("description") or "")
            count = item.get("count")
            extra = f' <span class="tag">({_e(count)})</span>' if count is not None else ""
            parts.append(f"<li><b>{name}</b>{extra}{('：' + detail) if detail else ''}</li>")
        else:
            parts.append(f"<li>{_e(item)}</li>")
    return "<ul>" + "".join(parts) + "</ul>"


def _source_links(expressions: Any, limit: int = 8) -> str:
    if not isinstance(expressions, list) or not expressions:
        return '<p class="muted">暂无原始证据链接</p>'
    parts: list[str] = []
    for item in expressions[:limit]:
        if not isinstance(item, dict):
            continue
        body = _e(item.get("body") or item.get("text") or item.get("title") or "")
        url = _e(item.get("source_url") or item.get("url") or "")
        platform = _e(item.get("platform") or "")
        hash_value = _e(item.get("evidence_hash") or "")
        link = f'<a href="{url}" target="_blank" rel="noopener">{url or "原始证据"}</a>' if url else "无原始链接"
        parts.append(f'<div class="evidence"><div class="tag">{platform} · {hash_value[:12]}</div><div>{body}</div><div>{link}</div></div>')
    return "".join(parts) or '<p class="muted">暂无可展示原话</p>'


def _candidate_table(leads: list[dict[str, Any]]) -> str:
    if not leads:
        return '<div class="empty">今日没有达到进入正式页门槛的候选。</div>'
    rows: list[str] = []
    for index, lead in enumerate(leads, 1):
        metrics = lead.get("metrics") or {}
        grade = lead.get("grade") or "D"
        badge = "warn" if grade in {"B", "C"} else "bad" if grade == "D" else ""
        rows.append(
            "<tr>"
            f"<td>{index}</td><td><b>{_e(lead.get('lead_name'))}</b><br><span class=\"tag\">{_e(lead.get('demand_statement'))}</span></td>"
            f"<td><span class=\"badge {badge}\">{_e(grade)}</span><br>{_e(metrics.get('cross_source_confirmed'))}</td>"
            f"<td>{_e(metrics.get('independent_authors', 0))}</td><td>{_e(metrics.get('independent_root_discussions', 0))}</td>"
            f"<td>{_e('、'.join(metrics.get('platforms') or []))}</td>"
            f"<td>{_e(lead.get('decision_gate', 'archive_only'))}</td>"
            "</tr>"
        )
    return (
        '<div class="table-wrap"><table class="table"><thead><tr><th>#</th><th>线索</th><th>等级 / 跨来源</th><th>作者</th><th>根讨论</th><th>平台</th><th>调用门</th></tr></thead><tbody>'
        + "".join(rows) + "</tbody></table></div>"
    )


def _signal_counts_html(metrics: dict[str, Any]) -> str:
    counts = metrics.get("signal_type_counts") or {}
    if not counts:
        return '<p class="muted">暂无信号分类</p>'
    return "".join(f'<span class="pill">{_e(k)}: {_e(v)}</span>' for k, v in sorted(counts.items()))


def _integrity_html(metrics: dict[str, Any]) -> str:
    integrity = metrics.get("evidence_integrity") or {}
    if not integrity:
        return '<p class="muted">暂无完整性统计</p>'
    labels = {
        "missing_url_pct": "缺 URL",
        "missing_author_pct": "缺作者",
        "missing_root_pct": "缺根讨论",
        "missing_published_at_pct": "缺时间",
        "unverifiable_pct": "不可复核",
    }
    return "".join(f'<span class="pill">{labels.get(k, k)}: {_e(v)}%</span>' for k, v in integrity.items())


def _opportunity_html(lead: dict[str, Any]) -> str:
    rows = lead.get("opportunity_scores") or []
    if not rows:
        return ""
    body = "".join(
        f'<tr><td>{_e(x.get("step_name"))}</td><td>{_e(x.get("outcome_statement"))}</td><td>{_e(x.get("opportunity_score"))}</td><td>{_e(x.get("classification"))}</td></tr>'
        for x in rows[:8] if isinstance(x, dict)
    )
    return '<h3>Opportunity Score</h3><div class="table-wrap"><table class="table"><thead><tr><th>步骤</th><th>Outcome</th><th>opportunity_score</th><th>分类</th></tr></thead><tbody>' + body + '</tbody></table></div>'


def _lead_card(lead: dict[str, Any], index: int) -> str:
    metrics = lead.get("metrics") or {}
    grade = lead.get("grade") or "D"
    badge = "warn" if grade in {"B", "C"} else "bad" if grade == "D" else ""
    constraints = lead.get("constraints") or []
    actions = lead.get("task_actions") or []
    compensations = lead.get("compensation_actions") or []
    return f"""
    <article class="lead card" id="lead-{index}">
      <div class="lead-header">
        <div><div class="tag">线索 {index:02d} · {_e(lead.get('lead_id'))}</div><h2 style="margin:4px 0 8px">{_e(lead.get('lead_name'))}</h2><p>{_e(lead.get('demand_statement'))}</p></div>
        <div><span class="badge {badge}">{_e(grade)}</span><div class="tag">cross_source_confirmed: {_e(metrics.get('cross_source_confirmed'))}</div><div class="tag">{_e(lead.get('decision_gate', 'archive_only'))}</div></div>
      </div>
      <div class="grid">
        <div><h3>需求身份卡</h3><p><b>人群：</b>{_e(lead.get('audience'))}</p><p><b>场景：</b>{_e(lead.get('scene'))}</p><p><b>限制：</b>{_e('、'.join(constraints) if isinstance(constraints, list) else constraints)}</p><p><b>动作：</b>{_e(' → '.join(actions) if isinstance(actions, list) else actions)}</p></div>
        <div><h3>指标</h3><p>有效表达：{_e(metrics.get('valid_expressions', 0))} · 独立作者：{_e(metrics.get('independent_authors', 0))} · 根讨论：{_e(metrics.get('independent_root_discussions', 0))}</p><p>平台：{_e('、'.join(metrics.get('platforms') or []))}</p><p>最大根帖贡献：{_e(metrics.get('max_root_post_contribution_pct', 0))}% · 商业内容：{_e(metrics.get('commercial_content_pct', 0))}%</p></div>
      </div>
      <div class="grid">
        <div><h3>信号类型</h3>{_signal_counts_html(metrics)}</div>
        <div><h3>证据完整性</h3>{_integrity_html(metrics)}</div>
      </div>
      {_opportunity_html(lead)}
      <div class="grid">
        <div><h3>已确认事实</h3>{_list_html(lead.get('facts'))}<h3>推断</h3>{_list_html(lead.get('inferences'))}</div>
        <div><h3>待验证假设</h3>{_list_html(lead.get('hypotheses'))}<h3>反方证据</h3>{_list_html(lead.get('counter_evidence'))}</div>
      </div>
      <div class="grid">
        <div><h3>补偿行为</h3>{_list_html(compensations)}<h3>痛点聚类</h3>{_list_html(lead.get('pain_clusters'))}</div>
        <div><h3>下一步</h3>{_list_html(lead.get('next_actions'))}<h3>停止条件</h3>{_list_html(lead.get('stop_conditions'))}</div>
      </div>
      <h3>证据卡</h3>{_source_links(lead.get('expressions'))}
    </article>
    """


def build_report(leads: list[dict[str, Any]], meta: dict[str, Any]) -> str:
    title = _e(meta.get("title") or "海外需求雷达日报")
    report_date = _e(meta.get("date") or date.today().isoformat())
    source_summary = _e(meta.get("source_summary") or "Brave / Reddit / 公开网页导入")
    health = meta.get("source_health") or {}
    health_status = _e(health.get("overall") or "UNKNOWN")
    health_reasons = "；".join(_e(x) for x in (health.get("reasons") or [])) or "无阻断原因"
    total_authors = sum(int((x.get("metrics") or {}).get("independent_authors", 0) or 0) for x in leads)
    total_roots = sum(int((x.get("metrics") or {}).get("independent_root_discussions", 0) or 0) for x in leads)
    total_valid = sum(int((x.get("metrics") or {}).get("valid_expressions", 0) or 0) for x in leads)
    cross_count = sum(1 for x in leads if (x.get("metrics") or {}).get("cross_source_confirmed"))
    cards = "".join(_lead_card(x, i) for i, x in enumerate(leads, 1)) if leads else '<div class="empty">今日没有达到进入正式页门槛的候选。请继续补样或检查导入数据。</div>'
    return f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>{title}</title><style>{CSS}</style></head>
<body><main>
<section class="hero"><div class="tag">AMAZON OVERSEAS DEMAND RADAR · {report_date}</div><h1>{title}</h1><p>先验证用户任务，再决定是否花 Sorftime 点数做 Amazon/1688 深挖。传播不等于需求，Amazon 销量不能抬高站外等级。</p>
<div class="kpis"><div class="kpi"><span>候选</span><b>{len(leads)}</b></div><div class="kpi"><span>有效表达</span><b>{total_valid}</b></div><div class="kpi"><span>独立作者</span><b>{total_authors}</b></div><div class="kpi"><span>跨来源确认</span><b>{cross_count}</b></div></div>
<p class="muted">数据源：{source_summary} · 根讨论：{total_roots}</p><p class="muted">SOURCE HEALTH: <b>{health_status}</b> · {health_reasons}</p></section>
<h2>候选横向比较</h2>{_candidate_table(leads)}
<h2>证据卡</h2>{cards}
<h2>使用边界</h2><div class="card"><p>本日报回答：哪些线索值得继续验证、当前证据支持到哪一步、下一步验证什么、何时停止。它不回答最终市场容量、稳定利润、完整专利/合规或开品结论。</p><p>站外证据等级：A/B/C/D；Amazon 销量和 1688 有货不参与站外定级。只有 B 级且 cross_source_confirmed=true 才进入深度 Amazon/1688 验证。</p></div>
<div class="footer">生成时间：{_e(meta.get('generated_at') or '')} · 生成器：amz-offplatform-demand-radar · 原始链接与证据哈希保留在上方证据卡中。</div>
</main></body></html>"""


def write_report(leads: list[dict[str, Any]], meta: dict[str, Any], output: Path) -> Path:
    output.parent.mkdir(parents=True, exist_ok=True)
    output.write_text(build_report(leads, meta), encoding="utf-8")
    return output


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser(description="Build a self-contained demand-radar HTML report")
    parser.add_argument("--input", type=Path, required=True, help="leads JSON list")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--title", default="海外需求雷达日报")
    parser.add_argument("--date", default=date.today().isoformat())
    args = parser.parse_args(argv)
    try:
        leads = json.loads(args.input.read_text(encoding="utf-8"))
        if isinstance(leads, dict):
            leads = leads.get("leads") or leads.get("items") or []
        if not isinstance(leads, list):
            raise ValueError("input must be a lead list or contain leads/items")
    except Exception as exc:
        print(f"ERROR: {exc}", file=sys.stderr)
        return 1
    write_report(leads, {"title": args.title, "date": args.date}, args.output)
    print(json.dumps({"leads": len(leads), "output": str(args.output)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
