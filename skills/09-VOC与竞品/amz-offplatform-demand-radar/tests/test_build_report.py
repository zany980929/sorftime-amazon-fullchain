from __future__ import annotations

import importlib.util
import tempfile
import unittest
from pathlib import Path

MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "build_report.py"
SPEC = importlib.util.spec_from_file_location("build_report", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


def lead():
    return {
        "lead_id": "lead-1",
        "lead_name": "公共浴室临时置物",
        "demand_statement": "公共洗浴环境中缺少可控、洁净、随身的临时置物空间。",
        "audience": "健身房、泳池、营地用户",
        "scene": "公共浴室",
        "constraints": ["不能打孔", "潮湿表面", "需要随身携带"],
        "task_actions": ["进入", "暂存", "取用", "离开"],
        "compensation_actions": ["用塑料袋隔离", "把毛巾搭在门顶"],
        "pain_clusters": [{"name": "无处挂放", "count": 8}],
        "facts": ["多个用户描述了毛巾无处放置的具体场景。"],
        "inferences": ["临时、可携带、非打孔结构可能更匹配任务。"],
        "hypotheses": [
            {"name": "可折叠夹挂隔离袋", "evidence": "用户已经在用塑料袋和门顶凑合"},
            {"name": "随身临时置物架", "evidence": "需要覆盖进入、使用、离开三个阶段"},
        ],
        "counter_evidence": ["部分用户愿意使用固定墙面挂钩。"],
        "next_actions": ["补充 YouTube/TikTok 视觉证据", "在 Amazon 反查临时挂放方案"],
        "stop_conditions": ["7 天后无新增独立作者", "反方证据显示固定方案已满足需求"],
        "grade": "B",
        "metrics": {"valid_expressions": 9, "independent_authors": 6, "independent_root_discussions": 4, "platforms": ["reddit", "youtube"], "cross_source_confirmed": True, "signal_type_counts": {"question": 3, "workaround": 2, "objection": 1}, "evidence_integrity": {"missing_url_pct": 0, "missing_author_pct": 0, "missing_root_pct": 0, "unverifiable_pct": 0}},
        "decision_gate": "deep_amazon_and_1688",
        "opportunity_scores": [{"step_name": "暂存", "outcome_statement": "不接触公共表面", "opportunity_score": 15, "classification": "critical"}],
        "expressions": [{"body": "I use a plastic bag because there is nowhere to hang my towel.", "source_url": "https://reddit.com/r/x", "platform": "reddit"}],
    }


class ReportTests(unittest.TestCase):
    def test_report_contains_candidate_comparison_and_guardrails(self):
        html = MODULE.build_report([lead()], {"title": "海外需求雷达日报", "date": "2026-12-02", "source_health": {"overall": "READY"}})
        for text in ["公共浴室临时置物", "候选横向比较", "证据卡", "已确认事实", "推断", "待验证假设", "B", "cross_source_confirmed", "下一步", "停止条件", "信号类型", "证据完整性", "opportunity_score"]:
            self.assertIn(text, html)
        self.assertIn("https://reddit.com/r/x", html)
        self.assertIn("inline", html.lower())
        self.assertIn("SOURCE HEALTH", html)

    def test_empty_leads_shows_explicit_empty_state(self):
        html = MODULE.build_report([], {"title": "海外需求雷达日报", "date": "2026-12-02", "source_health": {"overall": "BLOCKED", "reasons": ["no_valid_input_dataset"]}})
        self.assertIn("今日没有达到进入正式页门槛", html)
        self.assertIn("BLOCKED", html)

    def test_write_report_creates_file(self):
        with tempfile.TemporaryDirectory() as tmp:
            out = Path(tmp) / "report.html"
            result = MODULE.write_report([lead()], {"title": "海外需求雷达日报", "date": "2026-12-02"}, out)
            self.assertEqual(result, out)
            self.assertTrue(out.exists())
            self.assertIn("海外需求雷达日报", out.read_text(encoding="utf-8"))


if __name__ == "__main__":
    unittest.main()
