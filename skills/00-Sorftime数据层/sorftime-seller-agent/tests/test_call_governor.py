from __future__ import annotations
import importlib.util
import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("call_governor_r65", ROOT / "scripts" / "utils" / "call_governor.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)


class CostEstimateTests(unittest.TestCase):
    def test_known_tools_have_explicit_estimates(self):
        self.assertEqual(M.estimate_tool_credits("patent_request"), 150)
        self.assertEqual(M.estimate_tool_credits("patent_search_from_image"), 450)
        self.assertEqual(M.estimate_tool_credits("product_detail"), 1)

    def test_raw_call_infers_inner_tool_cost(self):
        self.assertEqual(M.estimate_tool_credits("sorftime_raw_call", {"tool_name":"patent_request"}), 150)

    def test_unknown_tool_has_no_invented_cost(self):
        self.assertIsNone(M.estimate_tool_credits("totally_unknown_tool"))


class CacheAndBudgetTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "governor.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_second_identical_request_is_cache_hit(self):
        g = M.CallGovernor(self.db, max_credits=20)
        calls = []
        def call():
            calls.append(1)
            return {"Code":0,"RequestConsumed":2,"Data":{"asin":"B0TEST"}}
        first = g.execute("product_detail", {"asin":"B0TEST"}, 1, 2, 3600, call)
        second = g.execute("product_detail", {"asin":"B0TEST"}, 1, 2, 3600, call)
        self.assertEqual(first["status"], "OK")
        self.assertEqual(second["status"], "CACHED")
        self.assertEqual(len(calls), 1)
        self.assertEqual(second["data"]["Data"]["asin"], "B0TEST")
        self.assertEqual(second["actual_credits"], 0)

    def test_budget_stops_before_expensive_call(self):
        g = M.CallGovernor(self.db, max_credits=3)
        def call():
            return {"Code":0,"RequestConsumed":2,"Data":{"ok":True}}
        self.assertEqual(g.execute("product_detail", {"asin":"A"}, 1, 2, 3600, call)["status"], "OK")
        called = []
        blocked = g.execute("product_detail", {"asin":"B"}, 1, 2, 3600, lambda: called.append(1))
        self.assertEqual(blocked["status"], "BLOCKED_BUDGET")
        self.assertEqual(called, [])
        self.assertIn("预算", blocked["message"])

    def test_actual_request_consumed_overrides_estimate(self):
        g = M.CallGovernor(self.db, max_credits=10)
        r = g.execute("patent_request", {"publication_no":"X"}, 1, 5, 3600,
                      lambda: {"Code":0,"RequestConsumed":1,"Data":{"ok":True}})
        self.assertEqual(r["actual_credits"], 1)
        self.assertEqual(g.daily_spend(), 1)

    def test_failure_is_not_cached_and_retry_is_allowed(self):
        g = M.CallGovernor(self.db, max_credits=10)
        def fail():
            raise RuntimeError("server_error")
        r1 = g.execute("product_detail", {"asin":"A"}, 1, 1, 3600, fail)
        self.assertEqual(r1["status"], "FAILED_COST_UNKNOWN")
        r2 = g.execute("product_detail", {"asin":"A"}, 1, 1, 3600,
                       lambda: {"Code":0,"Data":{"asin":"A"}})
        self.assertEqual(r2["status"], "OK")
        self.assertTrue(r2["data"]["Data"]["asin"] == "A")

    def test_malformed_result_is_failed_and_not_cached(self):
        g = M.CallGovernor(self.db, max_credits=10)
        r = g.execute("product_detail", {"asin":"A"}, 1, 1, 3600, lambda: "not-json")
        self.assertEqual(r["status"], "FAILED_COST_UNKNOWN")
        self.assertIn("JSON", r["message"])


class ConcurrencyTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "governor.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_inflight_duplicate_waits_for_result_instead_of_second_call(self):
        g = M.CallGovernor(self.db, max_credits=20, max_concurrency=2, wait_timeout=2)
        calls = []
        barrier = threading.Barrier(2)
        result = {}
        def call():
            calls.append(1)
            time.sleep(0.25)
            return {"Code":0,"RequestConsumed":1,"Data":{"asin":"B0DUP"}}
        def worker(name):
            barrier.wait()
            result[name] = g.execute("product_detail", {"asin":"B0DUP"}, 1, 1, 3600, call)
        t1 = threading.Thread(target=worker, args=("a",)); t2 = threading.Thread(target=worker, args=("b",))
        t1.start(); t2.start(); t1.join(); t2.join()
        self.assertEqual(len(calls), 1)
        statuses = sorted([result["a"]["status"], result["b"]["status"]])
        self.assertEqual(statuses, ["CACHED", "OK"])

    def test_concurrency_limit_blocks_without_waiting(self):
        g = M.CallGovernor(self.db, max_credits=20, max_concurrency=1, wait_timeout=0)
        started = threading.Event(); release = threading.Event(); first = {}
        def slow():
            started.set(); release.wait(1)
            return {"Code":0,"Data":{"ok":True}}
        t = threading.Thread(target=lambda: first.setdefault("r", g.execute("product_detail", {"asin":"A"}, 1, 1, 3600, slow)))
        t.start(); self.assertTrue(started.wait(1))
        blocked = g.execute("product_detail", {"asin":"B"}, 1, 1, 3600, lambda: {"Code":0,"Data":{"ok":True}})
        self.assertEqual(blocked["status"], "BLOCKED_CONCURRENCY")
        release.set(); t.join()
        self.assertEqual(first["r"]["status"], "OK")


class ConsistencyTests(unittest.TestCase):
    def test_envelopes_ignore_credit_counters_but_compare_data(self):
        mcp = {"Code":0,"RequestLeft":100,"RequestConsumed":3,"Data":{"asin":"A","price":10}}
        cli = {"Code":0,"RequestLeft":97,"RequestConsumed":1,"Data":{"asin":"A","price":10}}
        result = M.compare_channel_payloads(mcp, cli)
        self.assertEqual(result["status"], "MATCH")
        self.assertEqual(result["differences"], [])

    def test_data_mismatch_is_reported(self):
        result = M.compare_channel_payloads(
            {"Code":0,"Data":{"asin":"A","price":10}},
            {"Code":0,"Data":{"asin":"A","price":11}},
        )
        self.assertEqual(result["status"], "MISMATCH")
        self.assertTrue(any("price" in x["path"] for x in result["differences"]))

    def test_volatile_photo_urls_and_update_time_do_not_cause_mismatch(self):
        api={"Code":0,"Data":{"Title":"Shoe","Photos":["https://a.example/1.png?sig=1","https://a.example/2.png?sig=2"],"DataUpdatedAt":"2026-12-05 02:09:31"}}
        cli={"Code":0,"Data":{"Title":"Shoe","Photos":["https://b.example/x.png","https://b.example/y.png"],"DataUpdatedAt":"2026-12-05 02:09:30"}}
        result=M.compare_channel_payloads(api,cli)
        self.assertEqual(result["status"],"MATCH")
        self.assertEqual(result["differences"],[])
        self.assertIn("DataUpdatedAt",result["volatile_fields_ignored"])
        self.assertIn("Photos",result["volatile_fields_ignored"])

    def test_optional_pdf_url_missing_is_warning_not_business_mismatch(self):
        mcp={"Code":0,"Data":{"Title":"Shoe","PdfUrl":"https://a/x.pdf"}}
        api={"Code":0,"Data":{"Title":"Shoe"}}
        result=M.compare_channel_payloads(mcp,api)
        self.assertEqual(result["status"],"MATCH_WITH_WARNINGS")
        self.assertTrue(any("PdfUrl" in w["path"] for w in result["warnings"]))

    def test_source_shape_and_channel_metadata_are_ignored(self):
        api={"Channel":"api","SourceShape":"api_pascal","Code":0,"Data":{"Title":"Shoe"}}
        cli={"Channel":"cli","SourceShape":"mcp_snake","Code":0,"Data":{"Title":"Shoe"}}
        result=M.compare_channel_payloads(api,cli)
        self.assertEqual(result["status"],"MATCH")

    def test_photo_count_mismatch_is_still_reported(self):
        api={"Code":0,"Data":{"Title":"Shoe","Photos":["https://a/1.png","https://a/2.png"]}}
        cli={"Code":0,"Data":{"Title":"Shoe","Photos":["https://b/1.png"]}}
        result=M.compare_channel_payloads(api,cli)
        self.assertEqual(result["status"],"MISMATCH")
        self.assertTrue(any("Photos" in x["path"] for x in result["differences"]))

    def test_business_title_mismatch_is_not_masked_by_url_normalization(self):
        api={"Code":0,"Data":{"Title":"Shoe","Photos":["https://a/1.png"]}}
        cli={"Code":0,"Data":{"Title":"Boot","Photos":["https://b/9.png"]}}
        result=M.compare_channel_payloads(api,cli)
        self.assertEqual(result["status"],"MISMATCH")
        self.assertTrue(any("Title" in x["path"] for x in result["differences"]))

    def test_error_payload_is_data_unavailable(self):
        result = M.compare_channel_payloads({"error":True,"status":"server_error"}, {"Code":0,"Data":{}})
        self.assertEqual(result["status"], "DATA_UNAVAILABLE")


class FailedAccountingTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.db = Path(self.tmp.name) / "governor.db"

    def tearDown(self):
        self.tmp.cleanup()

    def test_error_payload_with_request_consumed_is_recorded(self):
        g = M.CallGovernor(self.db, max_credits=10)
        result = g.execute(
            "product_detail", {"asin":"ERR"}, 1, 1, 3600,
            lambda: {"Code":1,"RequestConsumed":4,"Data":None},
        )
        self.assertEqual(result["status"], "FAILED")
        self.assertEqual(result["actual_credits"], 4)
        self.assertEqual(result["cost_status"], "KNOWN")
        self.assertEqual(result["reserved_credits"], 0)
        self.assertEqual(g.daily_spend(), 4)

    def test_known_error_consumed_four_blocks_next_budget_call(self):
        g = M.CallGovernor(self.db, max_credits=5)
        first = g.execute("product_detail", {"asin":"ERR4"}, 1, 1, 3600,
                          lambda: {"Code":1,"RequestConsumed":4,"Data":None})
        self.assertEqual(first["actual_credits"], 4)
        called = []
        second = g.execute("product_detail", {"asin":"NEXT"}, 1, 2, 3600,
                           lambda: called.append(1) or {"Code":0,"Data":{}})
        self.assertEqual(second["status"], "BLOCKED_BUDGET")
        self.assertEqual(called, [])
        self.assertEqual(g.daily_spend(), 4)

    def test_error_without_consumed_retains_estimated_reserve(self):
        g = M.CallGovernor(self.db, max_credits=5)
        result = g.execute(
            "product_detail", {"asin":"UNKNOWN"}, 1, 4, 3600,
            lambda: {"error":True,"status":"server_error","message":"failed without cost"},
        )
        self.assertEqual(result["status"], "FAILED_COST_UNKNOWN")
        self.assertIsNone(result["actual_credits"])
        self.assertEqual(result["reserved_credits"], 4)
        self.assertEqual(result["cost_status"], "UNKNOWN")
        self.assertEqual(g.daily_spend(), 4)
        blocked = g.execute("product_detail", {"asin":"NEXT"}, 1, 2, 3600, lambda: {"Code":0,"Data":{}})
        self.assertEqual(blocked["status"], "BLOCKED_BUDGET")

    def test_ledger_exposes_unknown_cost_and_charged_estimate(self):
        g = M.CallGovernor(self.db, max_credits=5)
        g.execute("product_detail", {"asin":"LEDGER"}, 1, 4, 3600,
                  lambda: (_ for _ in ()).throw(TimeoutError("timed out")))
        ledger = g.ledger_summary()
        self.assertEqual(ledger["daily_spend"], 4)
        self.assertEqual(ledger["unknown_cost_rows"], 1)
        latest = ledger["recent_requests"][0]
        self.assertEqual(latest["cost_status"], "UNKNOWN")
        self.assertEqual(latest["charged_credits"], 4)
        self.assertIsNone(latest["actual_credits"])

    def test_timeout_is_cost_unknown_and_keeps_budget_reserved(self):
        g = M.CallGovernor(self.db, max_credits=5)
        result = g.execute(
            "product_detail", {"asin":"TIMEOUT"}, 1, 4, 3600,
            lambda: (_ for _ in ()).throw(TimeoutError("timed out")),
        )
        self.assertEqual(result["status"], "FAILED_COST_UNKNOWN")
        self.assertEqual(result["cost_status"], "UNKNOWN")
        self.assertEqual(g.daily_spend(), 4)

    def test_known_failure_then_retry_accounts_both_requests(self):
        g = M.CallGovernor(self.db, max_credits=10)
        first = g.execute(
            "product_detail", {"asin":"RETRY"}, 1, 1, 3600,
            lambda: {"Code":1,"RequestConsumed":4,"Data":None},
        )
        second = g.execute(
            "product_detail", {"asin":"RETRY"}, 1, 1, 3600,
            lambda: {"Code":0,"RequestConsumed":1,"Data":{"asin":"RETRY"}},
        )
        self.assertEqual(first["status"], "FAILED")
        self.assertEqual(second["status"], "OK")
        self.assertEqual(g.daily_spend(), 5)

    def test_unknown_failure_then_retry_keeps_unknown_reservation(self):
        g = M.CallGovernor(self.db, max_credits=10)
        first = g.execute(
            "product_detail", {"asin":"RETRY2"}, 1, 3, 3600,
            lambda: (_ for _ in ()).throw(TimeoutError("timed out")),
        )
        second = g.execute(
            "product_detail", {"asin":"RETRY2"}, 1, 2, 3600,
            lambda: {"Code":0,"RequestConsumed":2,"Data":{"asin":"RETRY2"}},
        )
        self.assertEqual(first["status"], "FAILED_COST_UNKNOWN")
        self.assertEqual(second["status"], "OK")
        self.assertEqual(g.daily_spend(), 5)


class ClockTests(unittest.TestCase):
    def test_budget_resets_on_next_utc_day(self):
        with tempfile.TemporaryDirectory() as tmp:
            now = [1_765_000_000.0]
            g = M.CallGovernor(Path(tmp)/"g.db", max_credits=5, clock=lambda: now[0])
            first = g.execute("product_detail", {"asin":"DAY1"}, 1, 4, 60,
                              lambda: {"Code":0,"RequestConsumed":4,"Data":{}})
            self.assertEqual(first["status"], "OK")
            self.assertEqual(g.daily_spend(), 4)
            now[0] += 86400
            g2 = M.CallGovernor(Path(tmp)/"g.db", max_credits=5, clock=lambda: now[0])
            self.assertEqual(g2.daily_spend(), 0)
            second = g2.execute("product_detail", {"asin":"DAY2"}, 1, 4, 60,
                                lambda: {"Code":0,"RequestConsumed":4,"Data":{}})
            self.assertEqual(second["status"], "OK")


def _process_duplicate_worker(db_path, barrier, queue):
    import importlib.util
    from pathlib import Path as _Path
    module_path = _Path(__file__).resolve().parents[1] / "scripts" / "utils" / "call_governor.py"
    spec = importlib.util.spec_from_file_location("governor_process_worker", module_path)
    module = importlib.util.module_from_spec(spec); assert spec.loader; spec.loader.exec_module(module)
    governor = module.CallGovernor(db_path, max_credits=10, max_concurrency=2, wait_timeout=4)
    def call():
        time.sleep(0.4)
        return {"Code":0,"RequestConsumed":1,"Data":{"asin":"PROCESS-DUP"}}
    barrier.wait()
    result = governor.execute("product_detail", {"asin":"PROCESS-DUP"}, 1, 1, 3600, call)
    queue.put(result["status"])


class ProcessConcurrencyTests(unittest.TestCase):
    def test_same_request_is_deduplicated_across_processes(self):
        import multiprocessing as mp
        ctx = mp.get_context("fork") if "fork" in mp.get_all_start_methods() else mp.get_context("spawn")
        with tempfile.TemporaryDirectory() as tmp:
            db = str(Path(tmp)/"process.db")
            barrier = ctx.Barrier(2); queue = ctx.Queue()
            p1 = ctx.Process(target=_process_duplicate_worker, args=(db, barrier, queue))
            p2 = ctx.Process(target=_process_duplicate_worker, args=(db, barrier, queue))
            p1.start(); p2.start(); p1.join(15); p2.join(15)
            self.assertEqual((p1.exitcode, p2.exitcode), (0, 0))
            statuses = sorted([queue.get(timeout=2), queue.get(timeout=2)])
            self.assertEqual(statuses, ["CACHED", "OK"])

if __name__ == "__main__":
    unittest.main()
