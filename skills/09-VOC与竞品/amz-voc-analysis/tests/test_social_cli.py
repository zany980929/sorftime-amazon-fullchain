from __future__ import annotations

import importlib.util
import os
import sys
import tempfile
import unittest
from pathlib import Path
from unittest import mock


MODULE_PATH = Path(__file__).resolve().parents[1] / "scripts" / "social_insights.py"
SPEC = importlib.util.spec_from_file_location("social_insights_cli", MODULE_PATH)
MODULE = importlib.util.module_from_spec(SPEC)
assert SPEC.loader is not None
SPEC.loader.exec_module(MODULE)


class SocialRequestTests(unittest.TestCase):
    def test_reddit_search_uses_domain_801_and_search_name(self):
        endpoint, domain, params = MODULE.build_request(
            "reddit", "search", query="water splash"
        )
        self.assertEqual(endpoint, "RedditPostSearch")
        self.assertEqual(domain, 801)
        self.assertEqual(params, {"SearchName": "water splash"})

    def test_quora_answers_uses_domain_802_and_numeric_id(self):
        endpoint, domain, params = MODULE.build_request(
            "quora", "answers", item_id="225097861", page=2
        )
        self.assertEqual(endpoint, "QuoraAnswerRequest")
        self.assertEqual(domain, 802)
        self.assertEqual(params, {"QuoraId": "225097861", "Page": 2})

    def test_reddit_id_requires_t3_prefix(self):
        with self.assertRaises(ValueError):
            MODULE.build_request("reddit", "post", item_id="abc")


class SocialCliTests(unittest.TestCase):
    @mock.patch.dict(os.environ, {"SORFTIME_MCP_KEY": "test-key"})
    @mock.patch("subprocess.run")
    def test_call_mcp_uses_scripts_root_for_utils_import(self, run):
        with tempfile.TemporaryDirectory() as tmp:
            scripts = Path(tmp) / "scripts"
            utils = scripts / "utils"
            utils.mkdir(parents=True)
            (utils / "mcp_client.py").write_text("", encoding="utf-8")
            os.environ["SORFTIME_SELLER_AGENT_ROOT"] = tmp
            run.return_value = mock.Mock(
                returncode=0,
                stdout='{"Code":0,"Data":[{"RedditId":"t3_mcp"}]}',
                stderr="",
            )
            result = MODULE.call_mcp("reddit_post_search", {"search_name": "x"})
            self.assertEqual(result["Code"], 0)
            cmd = run.call_args.args[0]
            self.assertEqual(cmd[3], str(scripts))

    @mock.patch.dict(os.environ, {"SORFTIME_BIN": sys.executable})
    @mock.patch("subprocess.run")
    def test_call_cli_extracts_json_from_progress_output(self, run):
        run.return_value = mock.Mock(
            returncode=0,
            stdout='- 正在调用API...\n✔\n{"Code":0,"Data":[{"RedditId":"t3_1"}]}\n',
            stderr="",
        )
        result = MODULE.call_cli("RedditPostSearch", 801, {"SearchName": "x"}, 30)
        self.assertEqual(result["Code"], 0)
        self.assertEqual(result["Data"][0]["RedditId"], "t3_1")

    @mock.patch.dict(os.environ, {"SORFTIME_BIN": sys.executable})
    @mock.patch("subprocess.run")
    def test_call_cli_raises_on_command_failure(self, run):
        run.return_value = mock.Mock(returncode=4, stdout="", stderr="ECONNRESET")
        with self.assertRaises(RuntimeError):
            MODULE.call_cli("RedditPostSearch", 801, {"SearchName": "x"}, 30)

    @mock.patch.object(MODULE, "call_cli")
    def test_search_platform_normalizes_response(self, call_cli):
        call_cli.return_value = {
            "Code": 0,
            "Data": [{"QuoraId": "123", "Title": "Q", "Summary": "S"}],
        }
        items = MODULE.search_platform("quora", "water splash", channel="cli")
        self.assertEqual(items[0]["platform"], "quora")
        self.assertEqual(items[0]["id"], "123")

    @mock.patch.object(MODULE, "call_cli")
    @mock.patch.object(MODULE, "call_mcp")
    def test_search_platform_prefers_mcp_for_quora(self, call_mcp, call_cli):
        call_mcp.return_value = {
            "Code": 0,
            "Data": [{"QuoraId": "456", "Title": "MCP question", "Summary": "MCP"}],
        }
        items = MODULE.search_platform("quora", "water splash", channel="auto")
        self.assertEqual(items[0]["id"], "456")
        call_cli.assert_not_called()

    @mock.patch.object(MODULE, "call_cli")
    def test_fetch_details_combines_detail_and_discussion(self, call_cli):
        call_cli.side_effect = [
            {"Code": 0, "Data": [{"QuoraId": "123", "Title": "Q", "Summary": "Detail"}]},
            {"Code": 0, "Data": [{"QuoraId": "123", "Content": "Answer"}]},
        ]
        result = MODULE.fetch_details("quora", ["123"], channel="cli")
        self.assertEqual(result[0]["detail"][0]["id"], "123")
        self.assertEqual(result[0]["discussion"][0]["text"], "Answer")


if __name__ == "__main__":
    unittest.main()
