"""Contract tests for workflow MCP and adapter entrypoints (Python 3.9+ stdlib)."""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()
RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
RAG_CLI_SCRIPT = os.path.join(RAG_LIB_DIR, "rag.py")
RAG_MCP_SCRIPT = os.path.join(RAG_LIB_DIR, "rag_mcp.py")
TW_ADAPTER_SCRIPT = os.path.join(RAG_LIB_DIR, "teamwork", "tw_adapter.py")


class TestRagWorkflowContract(unittest.TestCase):
    """Verify wf_rag_harness_ok file contract and starter MCP stdio contract."""

    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-workflow-contract"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        self.fake_home = os.path.join(self.work_dir, "home")
        os.makedirs(self.fake_home, exist_ok=True)
        self.db_path = os.path.join(self.work_dir, "starter.sqlite")

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_workflow_entrypoint_files_exist_and_readable(self) -> None:
        for path in (RAG_MCP_SCRIPT, TW_ADAPTER_SCRIPT):
            self.assertTrue(os.path.isfile(path), f"missing file: {path}")
            self.assertTrue(os.access(path, os.R_OK), f"unreadable file: {path}")

    def test_starter_mcp_stdio_contract(self) -> None:
        idx_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI_SCRIPT,
                "index",
                "--db",
                self.db_path,
                "--corpus",
                "starter:examples/knowledge",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
            timeout=20,
        )
        self.assertEqual(
            idx_proc.returncode,
            0,
            msg=f"rag.py index failed: {idx_proc.stderr!r}",
        )
        idx_summary = json.loads(idx_proc.stdout)
        self.assertEqual(idx_summary.get("projects"), ["starter"])

        requests = [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "workflow-contract-test", "version": "1.0"},
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/list",
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 3,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_query",
                        "arguments": {"text": "FTS5"},
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_verify",
                        "arguments": {"doc_id": "starter-001", "project": "starter"},
                    },
                }
            ),
        ]

        env = dict(os.environ)
        env["HOME"] = self.fake_home
        env["USERPROFILE"] = self.fake_home

        proc = subprocess.Popen(
            [sys.executable, RAG_MCP_SCRIPT, "--db", self.db_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=REPO_ROOT,
            env=env,
        )
        stdout_text, stderr_text = proc.communicate(
            input="".join(line + "\n" for line in requests),
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, msg=f"stderr={stderr_text!r}")
        self.assertEqual(stderr_text, "")

        lines = [line for line in stdout_text.splitlines() if line != ""]
        self.assertEqual(len(lines), 4)
        responses = [json.loads(line) for line in lines]
        self.assertEqual([r.get("id") for r in responses], [1, 2, 3, 4])

        # 1. initialize
        init_resp = responses[0]
        self.assertNotIn("error", init_resp)
        self.assertEqual(
            init_resp["result"]["serverInfo"]["name"],
            "rag-harness",
        )

        # 2. tools/list
        list_resp = responses[1]
        self.assertNotIn("error", list_resp)
        tools = list_resp["result"]["tools"]
        self.assertEqual(
            {tool["name"] for tool in tools},
            {"rag_query", "rag_verify"},
        )
        for tool in tools:
            self.assertIs(
                tool.get("annotations", {}).get("readOnlyHint"),
                True,
                msg=f"tool {tool.get('name')} missing readOnlyHint=True",
            )

        # 3. tools/call rag_query("FTS5")
        query_resp = responses[2]
        self.assertNotIn("error", query_resp)
        self.assertIs(query_resp["result"]["isError"], False)
        query_payload = json.loads(query_resp["result"]["content"][0]["text"])
        self.assertEqual(query_payload["result"], "HITS")
        hit_doc_ids = [hit.get("doc_id") for hit in query_payload.get("hits", [])]
        self.assertIn("starter-001", hit_doc_ids)

        # 4. tools/call rag_verify(doc_id="starter-001", project="starter")
        verify_resp = responses[3]
        self.assertNotIn("error", verify_resp)
        self.assertIs(verify_resp["result"]["isError"], False)
        verify_payload = json.loads(verify_resp["result"]["content"][0]["text"])
        self.assertFalse(verify_payload["has_violation"])
        docs = verify_payload.get("documents", [])
        self.assertTrue(
            any(
                doc.get("doc_id") == "starter-001" and doc.get("project") == "starter"
                for doc in docs
            ),
            msg=f"starter-001 not found in verify documents: {docs!r}",
        )


if __name__ == "__main__":
    unittest.main()
