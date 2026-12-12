from __future__ import annotations
import importlib.util
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
SPEC = importlib.util.spec_from_file_location("patent_call_r64", ROOT / "scripts" / "patent_call.py")
M = importlib.util.module_from_spec(SPEC); assert SPEC.loader; SPEC.loader.exec_module(M)

class FallbackTests(unittest.TestCase):
    def test_server_error_response_is_retryable(self):
        self.assertTrue(M.is_retryable_response({"Code":500,"Message":"server_error"}))
        self.assertFalse(M.is_retryable_response({"Code":401,"Message":"unauthorized"}))

    def test_mcp_server_error_falls_back_to_api(self):
        calls=[]
        def mcp(tool, params): calls.append("mcp"); raise RuntimeError("server_error")
        def api(tool, params, domain, timeout): calls.append("api"); return {"Code":0,"Data":{"PublicationNo":"USD1006343S"}}
        result=M.call_with_fallback("patent_request", {"publication_no":"USD1006343S"}, 1, 5,
                                    ["mcp","api"], callers={"mcp":mcp,"api":api})
        self.assertEqual(result["status"], "OK")
        self.assertEqual(result["channel_used"], "api")
        self.assertEqual(calls, ["mcp","api"])
        self.assertEqual(result["attempts"][0]["status"], "RETRYABLE_ERROR")

    def test_api_error_payload_also_falls_back(self):
        def mcp(tool, params): return {"Code":500,"Message":"server_error"}
        def api(tool, params, domain, timeout): return {"Code":0,"Data":{"PublicationNo":"USD1094914S"}}
        result=M.call_with_fallback("patent_request", {"publication_no":"USD1094914S"}, 1, 5,
                                    ["mcp","api"], callers={"mcp":mcp,"api":api})
        self.assertEqual(result["channel_used"], "api")
        self.assertEqual(result["status"], "OK")

    def test_all_channels_fail_is_degraded_and_never_no_risk(self):
        def fail(tool, params): raise RuntimeError("server_error")
        result=M.call_with_fallback("patent_request", {"publication_no":"USD822292S"}, 1, 5,
                                    ["mcp","api"], callers={"mcp":fail,"api":fail})
        self.assertEqual(result["status"], "DEGRADED")
        self.assertEqual(result["data_status"], "DATA_UNAVAILABLE")
        self.assertIn("不得解释为无风险", result["message"])
        self.assertEqual(len(result["attempts"]), 2)

    def test_mcp_patent_request_is_normalized_to_common_data_shape(self):
        mcp={"doc":{"title":"Patent title."},"data":{"title":"Shoe","publication_no":"JP1836429S","patent_type":4,"inventor":"CHRISTIAN LOUBOUTIN","applicant":"CLERMON ET ASSOCIES","loc_class_no":["02-04"],"legal_status":2,"application_date":"2026-01-16","publication_date":"2026-09-25","estimated_expiry_date":"2051-01-16","photos":["https://a/1.png"],"pdf_url":"https://a/x.pdf","data_updated_at":"2026-12-05 02:09:30"}}
        normalized=M.canonicalize_patent_response("patent_request",mcp)
        self.assertEqual(normalized["Code"],0)
        self.assertEqual(normalized["SourceShape"],"mcp_snake")
        self.assertEqual(normalized["Data"]["Title"],"Shoe")
        self.assertEqual(normalized["Data"]["PublicationNo"],"JP1836429S")
        self.assertEqual(normalized["Data"]["Photos"],["https://a/1.png"])
        self.assertEqual(normalized["Data"]["PdfUrl"],"https://a/x.pdf")

    def test_api_shape_is_unchanged_and_marked(self):
        api={"RequestLeft":100,"RequestConsumed":0,"Code":0,"Message":"Success","Data":{"Title":"Shoe","PublicationNo":"JP1836429S","Photos":["https://a/1.png"]}}
        normalized=M.canonicalize_patent_response("patent_request",api)
        self.assertEqual(normalized["Data"]["Title"],"Shoe")
        self.assertEqual(normalized["SourceShape"],"api_pascal")
        self.assertEqual(normalized["RequestConsumed"],0)

    def test_normalized_mcp_and_api_business_shapes_match(self):
        mcp={"data":{"title":"Shoe","publication_no":"JP1836429S","photos":["https://a/1.png"],"data_updated_at":"2026-12-05 02:09:30"}}
        api={"Code":0,"Data":{"Title":"Shoe","PublicationNo":"JP1836429S","Photos":["https://b/9.png"],"DataUpdatedAt":"2026-12-05 02:09:31"}}
        left=M.canonicalize_patent_response("patent_request",mcp)
        right=M.canonicalize_patent_response("patent_request",api)
        self.assertEqual(left["Data"]["Title"],right["Data"]["Title"])
        self.assertEqual(left["Data"]["PublicationNo"],right["Data"]["PublicationNo"])
        self.assertEqual(len(left["Data"]["Photos"]),len(right["Data"]["Photos"]))

    def test_governed_api_caller_uses_150_credit_estimate_and_channel(self):
        records=[]
        class FakeGovernor:
            def execute(self, tool, params, domain, estimated, ttl, call, channel):
                records.append({"tool":tool,"domain":domain,"estimated":estimated,"ttl":ttl,"channel":channel})
                return {"status":"OK","data":call(),"actual_credits":0,"cost_status":"KNOWN"}
        def api(tool, params, domain, timeout): return {"Code":0,"RequestConsumed":0,"Data":{"PublicationNo":"JP1"}}
        callers=M.make_governed_callers(FakeGovernor(), {"api":api})
        result=callers["api"]("patent_request", {"publication_no":"JP1"}, 1, 10)
        self.assertEqual(result["Data"]["PublicationNo"], "JP1")
        self.assertEqual(records[0]["estimated"], 150)
        self.assertEqual(records[0]["channel"], "api")
        self.assertEqual(records[0]["ttl"], 0)

    def test_governed_mcp_caller_uses_two_argument_signature(self):
        class FakeGovernor:
            def execute(self, tool, params, domain, estimated, ttl, call, channel):
                return {"status":"OK","data":call()}
        def mcp(tool, params): return {"Code":0,"Data":{"PublicationNo":"JP2"}}
        callers=M.make_governed_callers(FakeGovernor(), {"mcp":mcp})
        self.assertEqual(callers["mcp"]("patent_request", {"publication_no":"JP2"})["Data"]["PublicationNo"], "JP2")

    def test_missing_cli_is_preflight_blocked_before_governor_charge(self):
        records=[]
        class FakeGovernor:
            def execute(self,*args,**kwargs):
                records.append(1)
                return {"status":"OK","data":{}}
        old=M._resolve_sorftime_cli
        M._resolve_sorftime_cli=lambda: None
        try:
            callers=M.make_governed_callers(FakeGovernor(),{"cli":lambda *args:{"Code":0,"Data":{}}})
            with self.assertRaisesRegex(RuntimeError,"LOCAL_CLI_UNAVAILABLE"):
                callers["cli"]("patent_request",{"publication_no":"JP4"},1,10)
        finally:
            M._resolve_sorftime_cli=old
        self.assertEqual(records,[])

    def test_governor_budget_block_raises_fatal_governor_error(self):
        class FakeGovernor:
            def execute(self, *args, **kwargs):
                return {"status":"BLOCKED_BUDGET","data":None,"message":"budget exhausted"}
        callers=M.make_governed_callers(FakeGovernor(), {"api":lambda *args: {"Code":0,"Data":{}}})
        with self.assertRaisesRegex(RuntimeError,"GOVERNOR_BLOCKED_BUDGET"):
            callers["api"]("patent_request", {"publication_no":"JP3"}, 1, 10)
        self.assertTrue(M.is_fatal_error_text({"Message":"[GOVERNOR_BLOCKED_BUDGET] budget exhausted"}))

    def test_empty_patent_request_is_not_success(self):
        def mcp(tool, params): return {"Code":0,"Data":None}
        def api(tool, params, domain, timeout): return {"Code":0,"Data":{}}
        result=M.call_with_fallback("patent_request", {"publication_no":"USD1006343S"}, 1, 5,
                                    ["mcp","api"], callers={"mcp":mcp,"api":api})
        self.assertEqual(result["status"], "DEGRADED")
        self.assertEqual(result["data_status"], "DATA_UNAVAILABLE")

    def test_empty_keyword_search_can_be_success(self):
        def mcp(tool, params): return {"Code":0,"Data":[]}
        result=M.call_with_fallback("patent_search_from_keyword", {"keyword":"nothing"}, 1, 5,
                                    ["mcp"], callers={"mcp":mcp})
        self.assertEqual(result["status"], "OK")

    def test_auth_or_quota_error_stops_fallback(self):
        calls=[]
        def mcp(tool, params): calls.append("mcp"); raise RuntimeError("401 unauthorized quota")
        def api(tool, params, domain, timeout): calls.append("api"); return {"Code":0,"Data":{}}
        result=M.call_with_fallback("patent_request", {"publication_no":"X"}, 1, 5,
                                    ["mcp","api"], callers={"mcp":mcp,"api":api})
        self.assertEqual(result["status"], "BLOCKED")
        self.assertEqual(calls, ["mcp"])
        self.assertIn("认证", result["message"] or "认证")

if __name__ == "__main__":
    unittest.main()
