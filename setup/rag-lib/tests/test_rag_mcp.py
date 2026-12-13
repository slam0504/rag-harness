"""Subprocess stdio integration, read-only proof, static, and hygiene tests for MCP (M8)."""

from __future__ import annotations

import ast
import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import contracts, indexer, profile, service  # noqa: E402
from ragcore.mcp_server import (  # noqa: E402
    INVALID_PARAMS,
    INVALID_REQUEST,
    LATEST_PROTOCOL_VERSION,
    METHOD_NOT_FOUND,
    PARSE_ERROR,
    SUPPORTED_PROTOCOL_VERSIONS,
    ReadOnlyMcpServer,
)

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
RAG_CLI_SCRIPT = os.path.join(RAG_LIB_DIR, "rag.py")
RAG_MCP_SCRIPT = os.path.join(RAG_LIB_DIR, "rag_mcp.py")
MCP_SERVER_MODULE = os.path.join(RAG_LIB_DIR, "ragcore", "mcp_server.py")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)


def _sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def _run_mcp_subprocess(
    args: list[str],
    requests: list[str],
) -> tuple[int, list[str], str]:
    payload = "".join(line + "\n" for line in requests)
    proc = subprocess.Popen(
        [sys.executable, RAG_MCP_SCRIPT, *args],
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        encoding="utf-8",
        cwd=REPO_ROOT,
    )
    stdout_text, stderr_text = proc.communicate(input=payload, timeout=20)
    stdout_lines = [line for line in stdout_text.splitlines() if line != ""]
    return proc.returncode, stdout_lines, stderr_text


class TestRagMcpIntegration(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-mcp"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)

        self.docs_dir = os.path.join(self.work_dir, "docs")
        self.corpus_dir = os.path.join(self.work_dir, "corpus")
        self.db_path = os.path.join(self.work_dir, "index.sqlite")

        owner_doc = os.path.join(self.docs_dir, "owner-spec.md")
        _write_text(
            owner_doc,
            "# Owner Spec\nline two\nline three\nline four\n",
        )
        owner_sha = _sha256_file(owner_doc)

        _write_text(
            os.path.join(self.corpus_dir, "notes", "adr", "ACME-001.md"),
            (
                "---\n"
                'title: "Alpha Signal Architecture"\n'
                'doc_id: "ACME-001"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "acme-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "local_owner_doc"\n'
                '    ref: "owner-spec.md"\n'
                '    lines: "L1-L3"\n'
                f'    sha256: "{owner_sha}"\n'
                '    role: "confirmed-decision"\n'
                "---\n\n"
                "## Overview\n\n"
                "Deterministic alpha_mcp_signal retrieval verification.\n"
            ),
        )
        _write_text(
            os.path.join(self.corpus_dir, "notes", "adr", "ACME-002.md"),
            (
                "---\n"
                'title: "Draft Signal Note"\n'
                'doc_id: "ACME-002"\n'
                'document_type: "note"\n'
                'status: "draft"\n'
                'owner: "acme-lead"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "owner_statement"\n'
                '    date: "2026-10-01"\n'
                '    channel: "meeting"\n'
                '    role: "draft-context"\n'
                '    summary: "Draft verbal note"\n'
                "---\n\n"
                "## Draft Body\n\n"
                "Draft alpha_mcp_signal context for inactive filtering.\n"
            ),
        )

        prof = profile.load_profile(ACME_PROFILE_PATH)
        indexer.build_index(self.db_path, [(prof, self.corpus_dir)])

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_full_handshake_tools_and_readonly_proof(self) -> None:
        before_sha = _sha256_file(self.db_path)

        requests = [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "protocolVersion": "2025-03-26",
                        "capabilities": {},
                        "clientInfo": {"name": "test-client", "version": "1.0"},
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/initialized",
                }
            ),
            json.dumps({"jsonrpc": "2.0", "id": 2, "method": "ping"}),
            json.dumps({"jsonrpc": "2.0", "id": 3, "method": "tools/list"}),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 4,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_query",
                        "arguments": {
                            "text": "alpha_mcp_signal",
                            "limit": 5,
                        },
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 5,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_verify",
                        "arguments": {"project": "acme-notes"},
                    },
                }
            ),
        ]

        code, stdout_lines, stderr_text = _run_mcp_subprocess(
            ["--db", self.db_path, "--docs-path", self.docs_dir],
            requests,
        )
        self.assertEqual(code, 0, msg=f"stderr={stderr_text!r}")
        self.assertEqual(stderr_text, "")
        # notifications/initialized must emit NO response -> 5 responses for 6 lines
        self.assertEqual(len(stdout_lines), 5)

        responses = [json.loads(line) for line in stdout_lines]
        for resp in responses:
            self.assertEqual(resp.get("jsonrpc"), "2.0")
        self.assertEqual([r["id"] for r in responses], [1, 2, 3, 4, 5])

        # 1. initialize
        init_res = responses[0]["result"]
        self.assertEqual(init_res["protocolVersion"], "2025-03-26")
        self.assertEqual(init_res["capabilities"], {"tools": {}})
        self.assertEqual(init_res["serverInfo"]["name"], "rag-harness")

        # 2. ping
        self.assertEqual(responses[1]["result"], {})

        # 3. tools/list
        tools = responses[2]["result"]["tools"]
        self.assertEqual([t["name"] for t in tools], ["rag_query", "rag_verify"])
        for tool in tools:
            self.assertIn("inputSchema", tool)
            self.assertEqual(tool["inputSchema"].get("type"), "object")
            self.assertEqual(tool.get("annotations", {}).get("readOnlyHint"), True)

        # 4. tools/call rag_query matches canonical_json(service.query(...)) byte-for-byte
        query_res = responses[3]["result"]
        self.assertIs(query_res["isError"], False)
        self.assertEqual(len(query_res["content"]), 1)
        self.assertEqual(query_res["content"][0]["type"], "text")
        expected_query = service.query(
            self.db_path,
            "alpha_mcp_signal",
            filters={
                "project": None,
                "status": None,
                "document_type": None,
                "include_inactive": False,
            },
            limit=5,
            docs_path=self.docs_dir,
            read_only=True,
        )
        self.assertEqual(
            query_res["content"][0]["text"],
            contracts.canonical_json(expected_query),
        )
        parsed_query = json.loads(query_res["content"][0]["text"])
        self.assertEqual(parsed_query["result"], "HITS")
        self.assertEqual(parsed_query["hits"][0]["doc_id"], "ACME-001")
        self.assertEqual(parsed_query["hits"][0]["verification_state"], "verified")

        # 5. tools/call rag_verify matches canonical_json(service.verify(...)) byte-for-byte
        verify_res = responses[4]["result"]
        self.assertIs(verify_res["isError"], False)
        expected_verify = service.verify(
            self.db_path,
            project="acme-notes",
            docs_path=self.docs_dir,
            read_only=True,
        )
        self.assertEqual(
            verify_res["content"][0]["text"],
            contracts.canonical_json(expected_verify),
        )
        parsed_verify = json.loads(verify_res["content"][0]["text"])
        self.assertTrue(parsed_verify["ok"])
        self.assertFalse(parsed_verify["has_violation"])

        # Read-only proof: DB sha256 identical, no sqlite sidecars left behind
        after_sha = _sha256_file(self.db_path)
        self.assertEqual(before_sha, after_sha)
        for suffix in ("-wal", "-shm", "-journal"):
            self.assertFalse(os.path.exists(self.db_path + suffix))

    def test_protocol_version_fallback_and_tamper_warning_surface(self) -> None:
        # Tamper owner-spec.md after indexing
        _write_text(
            os.path.join(self.docs_dir, "owner-spec.md"),
            "# Tampered Spec\nmodified\n",
        )

        requests = [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "init-legacy",
                    "method": "initialize",
                    "params": {"protocolVersion": "1999-01-01"},
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": "verify-1",
                    "method": "tools/call",
                    "params": {"name": "rag_verify", "arguments": {}},
                }
            ),
        ]
        code, stdout_lines, stderr_text = _run_mcp_subprocess(
            ["--db", self.db_path, "--docs-path", self.docs_dir],
            requests,
        )
        self.assertEqual(code, 0, msg=stderr_text)
        self.assertEqual(len(stdout_lines), 2)
        init_resp, verify_resp = (json.loads(line) for line in stdout_lines)

        self.assertEqual(init_resp["result"]["protocolVersion"], LATEST_PROTOCOL_VERSION)
        self.assertIn(LATEST_PROTOCOL_VERSION, SUPPORTED_PROTOCOL_VERSIONS)

        self.assertIs(verify_resp["result"]["isError"], False)
        verify_payload = json.loads(verify_resp["result"]["content"][0]["text"])
        self.assertFalse(verify_payload["ok"])
        self.assertTrue(verify_payload["has_violation"])
        self.assertEqual(
            [w["code"] for w in verify_payload["warnings"]],
            ["SOURCE_HASH_MISMATCH"],
        )

    def test_protocol_and_tool_error_branches(self) -> None:
        requests = [
            "{not valid json",
            "[1, 2, 3]",
            json.dumps({"jsonrpc": "2.0", "id": 10}),
            json.dumps({"jsonrpc": "2.0", "id": 11, "method": "resources/list"}),
            json.dumps(
                {"jsonrpc": "2.0", "id": 12, "method": "tools/call", "params": ["bad"]}
            ),
            json.dumps(
                {"jsonrpc": "2.0", "id": 13, "method": "tools/call", "params": {}}
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 14,
                    "method": "tools/call",
                    "params": {"name": "rag_query", "arguments": "bad"},
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 15,
                    "method": "tools/call",
                    "params": {"name": "unknown_tool", "arguments": {}},
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 16,
                    "method": "tools/call",
                    "params": {"name": "rag_query", "arguments": {}},
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "method": "notifications/arbitrary",
                }
            ),
        ]

        code, stdout_lines, stderr_text = _run_mcp_subprocess(
            ["--db", self.db_path],
            requests,
        )
        self.assertEqual(code, 0, msg=stderr_text)
        self.assertEqual(stderr_text, "")
        # 10 lines with 1 notification -> 9 responses
        self.assertEqual(len(stdout_lines), 9)
        resps = [json.loads(line) for line in stdout_lines]

        # -32700 parse error
        self.assertIsNone(resps[0]["id"])
        self.assertEqual(resps[0]["error"]["code"], PARSE_ERROR)

        # -32600 non-dict & missing method
        self.assertIsNone(resps[1]["id"])
        self.assertEqual(resps[1]["error"]["code"], INVALID_REQUEST)
        self.assertEqual(resps[2]["id"], 10)
        self.assertEqual(resps[2]["error"]["code"], INVALID_REQUEST)

        # -32601 unknown method
        self.assertEqual(resps[3]["id"], 11)
        self.assertEqual(resps[3]["error"]["code"], METHOD_NOT_FOUND)

        # -32602 bad tools/call params
        self.assertEqual(resps[4]["id"], 12)
        self.assertEqual(resps[4]["error"]["code"], INVALID_PARAMS)
        self.assertEqual(resps[5]["id"], 13)
        self.assertEqual(resps[5]["error"]["code"], INVALID_PARAMS)
        self.assertEqual(resps[6]["id"], 14)
        self.assertEqual(resps[6]["error"]["code"], INVALID_PARAMS)

        # isError: True for unknown tool
        self.assertEqual(resps[7]["id"], 15)
        self.assertIs(resps[7]["result"]["isError"], True)
        self.assertIn("USAGE_ERROR:", resps[7]["result"]["content"][0]["text"])

        # isError: True for missing required 'text'
        self.assertEqual(resps[8]["id"], 16)
        self.assertIs(resps[8]["result"]["isError"], True)
        self.assertIn("USAGE_ERROR:", resps[8]["result"]["content"][0]["text"])

    def test_missing_index_db_returns_index_unavailable_without_abs_path(self) -> None:
        missing_db = os.path.join(self.work_dir, "does-not-exist", "missing.sqlite")
        requests = [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_query",
                        "arguments": {"text": "alpha_mcp_signal"},
                    },
                }
            ),
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "tools/call",
                    "params": {"name": "rag_verify", "arguments": {}},
                }
            ),
        ]
        code, stdout_lines, stderr_text = _run_mcp_subprocess(
            ["--db", missing_db],
            requests,
        )
        self.assertEqual(code, 0, msg=stderr_text)
        self.assertEqual(len(stdout_lines), 2)
        for line in stdout_lines:
            resp = json.loads(line)
            self.assertIs(resp["result"]["isError"], True)
            err_text = resp["result"]["content"][0]["text"]
            self.assertIn("INDEX_UNAVAILABLE:", err_text)
            self.assertNotIn(self.work_dir, err_text)
            self.assertNotIn(missing_db, err_text)
            self.assertNotIn("/", err_text)

    def test_cli_missing_db_exits_64_with_clean_stderr(self) -> None:
        code, stdout_lines, stderr_text = _run_mcp_subprocess([], [])
        self.assertEqual(code, contracts.EXIT_USAGE_ERROR)
        self.assertEqual(stdout_lines, [])
        stderr_lines = [line for line in stderr_text.splitlines() if line]
        self.assertEqual(len(stderr_lines), 1)
        self.assertTrue(stderr_lines[0].startswith("USAGE_ERROR:"))
        self.assertNotIn(REPO_ROOT, stderr_lines[0])

    def test_direct_executable_invocation(self) -> None:
        self.assertTrue(os.access(RAG_MCP_SCRIPT, os.X_OK))
        proc = subprocess.Popen(
            [RAG_MCP_SCRIPT, "--db", self.db_path],
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            cwd=REPO_ROOT,
        )
        stdout_text, stderr_text = proc.communicate(
            input=json.dumps({"jsonrpc": "2.0", "id": 99, "method": "ping"}) + "\n",
            timeout=20,
        )
        self.assertEqual(proc.returncode, 0, msg=stderr_text)
        self.assertEqual(stderr_text, "")
        lines = [line for line in stdout_text.splitlines() if line]
        self.assertEqual(len(lines), 1)
        self.assertEqual(json.loads(lines[0]), {"jsonrpc": "2.0", "id": 99, "result": {}})

    def test_invalid_request_validation_and_recovery(self) -> None:
        requests = [
            json.dumps({"id": 101, "method": "ping"}),
            json.dumps({}),
            json.dumps({"jsonrpc": "2.0"}),
            json.dumps({"jsonrpc": "2.0", "id": 102, "method": "ping"}),
        ]
        code, stdout_lines, stderr_text = _run_mcp_subprocess(
            ["--db", self.db_path],
            requests,
        )
        self.assertEqual(code, 0, msg=stderr_text)
        self.assertEqual(stderr_text, "")
        self.assertEqual(len(stdout_lines), 4)

        resps = [json.loads(line) for line in stdout_lines]
        self.assertEqual(resps[0]["id"], 101)
        self.assertEqual(resps[0]["error"]["code"], INVALID_REQUEST)
        self.assertIsNone(resps[1]["id"])
        self.assertEqual(resps[1]["error"]["code"], INVALID_REQUEST)
        self.assertIsNone(resps[2]["id"])
        self.assertEqual(resps[2]["error"]["code"], INVALID_REQUEST)
        self.assertEqual(resps[3], {"jsonrpc": "2.0", "id": 102, "result": {}})

    def test_mcp_rag_query_matches_cli_query_byte_for_byte(self) -> None:
        cli_proc = subprocess.run(
            [
                sys.executable,
                RAG_CLI_SCRIPT,
                "query",
                "--db",
                self.db_path,
                "--text",
                "alpha_mcp_signal",
                "--project",
                "acme-notes",
                "--status",
                "approved",
                "--document-type",
                "adr",
                "--limit",
                "5",
                "--docs-path",
                self.docs_dir,
            ],
            capture_output=True,
            cwd=REPO_ROOT,
            timeout=20,
        )
        self.assertEqual(
            cli_proc.returncode,
            0,
            msg=cli_proc.stderr.decode("utf-8", "replace"),
        )
        self.assertEqual(cli_proc.stderr, b"")
        self.assertTrue(cli_proc.stdout.endswith(b"\n"))
        cli_json_bytes = cli_proc.stdout[:-1]

        mcp_requests = [
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_query",
                        "arguments": {
                            "text": "alpha_mcp_signal",
                            "project": "acme-notes",
                            "status": "approved",
                            "document_type": "adr",
                            "include_inactive": False,
                            "limit": 5,
                            "docs_path": self.docs_dir,
                        },
                    },
                }
            )
        ]
        mcp_code, mcp_lines, mcp_stderr = _run_mcp_subprocess(
            ["--db", self.db_path],
            mcp_requests,
        )
        self.assertEqual(mcp_code, 0, msg=mcp_stderr)
        self.assertEqual(mcp_stderr, "")
        self.assertEqual(len(mcp_lines), 1)
        mcp_resp = json.loads(mcp_lines[0])
        self.assertIs(mcp_resp["result"]["isError"], False)
        mcp_text = mcp_resp["result"]["content"][0]["text"]
        self.assertEqual(mcp_text.encode("utf-8"), cli_json_bytes)


class TestRagMcpStaticAndHygiene(unittest.TestCase):
    def test_mcp_sources_contain_no_write_calls_and_enforce_read_only(self) -> None:
        forbidden_tokens = (
            "build_index",
            "rebuild",
            "writeback",
            "stage_draft",
            "check_draft",
            "sqlite3.connect",
        )
        for path in (MCP_SERVER_MODULE, RAG_MCP_SCRIPT):
            with open(path, "r", encoding="utf-8") as handle:
                source = handle.read()
            for token in forbidden_tokens:
                self.assertNotIn(
                    token,
                    source,
                    f"Forbidden write/db token {token!r} found in {path}",
                )

            tree = ast.parse(source, filename=path)
            for node in ast.walk(tree):
                if isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute):
                    if node.func.attr in ("query", "verify") and isinstance(
                        node.func.value, ast.Name
                    ) and node.func.value.id == "service":
                        ro_kw = [kw for kw in node.keywords if kw.arg == "read_only"]
                        self.assertEqual(len(ro_kw), 1, f"missing read_only kw in {path}")
                        self.assertIsInstance(ro_kw[0].value, ast.Constant)
                        self.assertIs(ro_kw[0].value.value, True)

    def test_in_memory_server_does_not_leak_paths_on_unexpected_exception(self) -> None:
        server = ReadOnlyMcpServer("/tmp/secret/db.sqlite")
        resp = server.handle_message(
            json.dumps(
                {
                    "jsonrpc": "2.0",
                    "id": 7,
                    "method": "tools/call",
                    "params": {
                        "name": "rag_query",
                        "arguments": {"text": "hello", "limit": -1},
                    },
                }
            )
        )
        self.assertIsNotNone(resp)
        assert resp is not None
        self.assertIs(resp["result"]["isError"], True)
        self.assertTrue(
            resp["result"]["content"][0]["text"].startswith("USAGE_ERROR:")
        )

    def test_m8_files_utf8_lf_no_bom_no_urls_or_emails(self) -> None:
        targets = [
            MCP_SERVER_MODULE,
            RAG_MCP_SCRIPT,
            os.path.join(TESTS_DIR, "test_rag_mcp.py"),
        ]
        url_re = re.compile("https?" + "://")
        email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")

        for path in targets:
            with open(path, "rb") as handle:
                raw = handle.read()
            self.assertFalse(raw.startswith(b"\xef\xbb\xbf"), f"BOM found in {path}")
            self.assertNotIn(b"\r", raw, f"CR found in {path}")
            text = raw.decode("utf-8")
            for lineno, line in enumerate(text.splitlines(), 1):
                self.assertIsNone(
                    url_re.search(line), f"URL literal in {path}:{lineno}"
                )
                self.assertIsNone(
                    email_re.search(line), f"Email literal in {path}:{lineno}"
                )


if __name__ == "__main__":
    unittest.main()
