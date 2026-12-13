"""Subprocess, parity, tamper, error-code, and hygiene tests for rag.py CLI (M7)."""

from __future__ import annotations

import contextlib
import hashlib
import io
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import cli, contracts, service  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
RAG_CLI = os.path.join(RAG_LIB_DIR, "rag.py")
CLI_MODULE_PATH = os.path.join(RAG_LIB_DIR, "ragcore", "cli.py")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
BETA_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "beta-ops.profile.json"
)
STARTER_PROFILE_PATH = os.path.join(RAG_LIB_DIR, "profiles", "starter.profile.json")
EXAMPLES_CORPUS_ROOT = os.path.join(REPO_ROOT, "examples", "knowledge")
ACME_CORPUS_ROOT = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")
PROVENANCE_FIXTURES_DIR = os.path.join(RAG_LIB_DIR, "fixtures", "provenance")

_ABS_PATH_CHECK_RE = re.compile(
    r"(?:^|(?<=[\s'\"`=:(]))(?:[A-Za-z]:[\\/][^\s'\"`]+|/(?:[^\s/'\"`]+/)+[^\s/'\"`]*)"
)


def _write_text(path: str, content: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return path


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return _sha256_bytes(handle.read())


def _isolated_git_env(home_dir: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_") and k != "RAG_HARNESS_FAILPOINT"
    }
    gitconfig = os.path.join(home_dir, ".gitconfig")
    if not os.path.exists(gitconfig):
        _write_text(gitconfig, "")
    env.update(
        {
            "HOME": home_dir,
            "USERPROFILE": home_dir,
            "GIT_CONFIG_GLOBAL": gitconfig,
            "GIT_CONFIG_NOSYSTEM": "1",
            "RAG_HARNESS_OFFLINE": "1",
            "GIT_CEILING_DIRECTORIES": os.path.dirname(home_dir),
        }
    )
    return env


def _install_provenance_workspace(work_dir: str) -> dict[str, str]:
    home_dir = os.path.join(work_dir, "home")
    os.makedirs(home_dir, exist_ok=True)
    docs_dir = os.path.join(work_dir, "local_docs")
    shutil.copytree(os.path.join(PROVENANCE_FIXTURES_DIR, "docs"), docs_dir)
    local_sha = _sha256_file(os.path.join(docs_dir, "owner-spec.md"))

    repo_dir = os.path.join(work_dir, "synth_repo")
    shutil.copytree(os.path.join(PROVENANCE_FIXTURES_DIR, "repo-files"), repo_dir)
    env = _isolated_git_env(home_dir)
    git_cfg = [
        "-c",
        "user.name=fixture",
        "-c",
        "user.email=fixture-local",
        "-c",
        "commit.gpgsign=false",
        "-c",
        "core.autocrlf=false",
    ]
    subprocess.run(["git", "-C", repo_dir, "init", "-q"], env=env, check=True)
    subprocess.run(["git", "-C", repo_dir, *git_cfg, "add", "-A"], env=env, check=True)
    subprocess.run(
        ["git", "-C", repo_dir, *git_cfg, "commit", "-q", "-m", "synthetic provenance"],
        env=env,
        check=True,
    )
    commit_sha = subprocess.run(
        ["git", "-C", repo_dir, "rev-parse", "HEAD"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()
    blob = subprocess.run(
        ["git", "-C", repo_dir, "show", f"{commit_sha}:mod01/sample.js"],
        env=env,
        capture_output=True,
        check=True,
    ).stdout
    git_sha = _sha256_bytes(blob)

    corpus_dir = os.path.join(work_dir, "corpus")
    shutil.copytree(os.path.join(PROVENANCE_FIXTURES_DIR, "corpus"), corpus_dir)
    subs = {
        "__LOCAL_SHA256__": local_sha,
        "__GIT_COMMIT__": commit_sha,
        "__GIT_SHA256__": git_sha,
    }
    for dirpath, _dirnames, filenames in os.walk(corpus_dir):
        for fname in sorted(filenames):
            if not fname.endswith(".md"):
                continue
            fpath = os.path.join(dirpath, fname)
            with open(fpath, "r", encoding="utf-8") as handle:
                text = handle.read()
            for token, value in subs.items():
                text = text.replace(token, value)
            _write_text(fpath, text)

    return {
        "docs_dir": docs_dir,
        "repo_dir": repo_dir,
        "corpus_dir": corpus_dir,
        "local_sha": local_sha,
        "git_commit": commit_sha,
        "git_sha": git_sha,
    }


def _assert_no_abs_paths(
    testcase: unittest.TestCase, text: str, extra_paths: tuple[str, ...] = ()
) -> None:
    for item in (REPO_ROOT, RAG_LIB_DIR, *extra_paths):
        if item:
            testcase.assertNotIn(item, text)
            testcase.assertNotIn(os.path.realpath(item), text)
    testcase.assertIsNone(
        _ABS_PATH_CHECK_RE.search(text),
        f"unexpected absolute path token in output: {text!r}",
    )


def _assert_error_stderr(
    testcase: unittest.TestCase,
    stderr_text: str,
    expected_code: str,
    extra_paths: tuple[str, ...] = (),
) -> None:
    stripped = stderr_text.strip()
    lines = stripped.splitlines()
    testcase.assertEqual(len(lines), 1, f"expected single-line stderr, got: {stderr_text!r}")
    testcase.assertTrue(
        lines[0].startswith(f"{expected_code}: "),
        f"expected stderr starting with {expected_code!r}, got: {lines[0]!r}",
    )
    _assert_no_abs_paths(testcase, stderr_text, extra_paths)


class TestCorpusSpecParsing(unittest.TestCase):
    def test_parse_corpus_spec_handles_builtin_json_windows_and_colons(self) -> None:
        self.assertEqual(cli.parse_corpus_spec("starter:."), ("starter", "."))
        self.assertEqual(
            cli.parse_corpus_spec("starter:/tmp/dir:with:colon"),
            ("starter", "/tmp/dir:with:colon"),
        )
        self.assertEqual(
            cli.parse_corpus_spec(f"{ACME_PROFILE_PATH}:{ACME_CORPUS_ROOT}"),
            (ACME_PROFILE_PATH, ACME_CORPUS_ROOT),
        )
        self.assertEqual(
            cli.parse_corpus_spec(r"C:\profiles\acme.profile.json:D:\data\corpus"),
            (r"C:\profiles\acme.profile.json", r"D:\data\corpus"),
        )
        self.assertEqual(
            cli.parse_corpus_spec(r"starter:C:\repo\docs"),
            ("starter", r"C:\repo\docs"),
        )
        self.assertEqual(
            cli.parse_corpus_spec("/dir:col/acme.profile.json:/root:col"),
            ("/dir:col/acme.profile.json", "/root:col"),
        )

        for bad in ("nocolon", ":root", "starter:", r"C:\only\windows\path", " : "):
            with self.assertRaises(contracts.RagError) as ctx:
                cli.parse_corpus_spec(bad)
            self.assertEqual(ctx.exception.code, contracts.ERR_USAGE_ERROR)
            self.assertEqual(ctx.exception.exit_code, contracts.EXIT_USAGE_ERROR)


class TestRagCliSubprocess(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-cli"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.db_path = os.path.join(self.work_dir, "rag.sqlite")

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def _run_cli(
        self, *args: str, env: dict[str, str] | None = None
    ) -> subprocess.CompletedProcess[str]:
        return subprocess.run(
            [sys.executable, RAG_CLI, *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            env=env,
        )

    def _run_cli_bytes(self, *args: str) -> subprocess.CompletedProcess[bytes]:
        return subprocess.run(
            [sys.executable, RAG_CLI, *args],
            cwd=REPO_ROOT,
            capture_output=True,
        )

    def test_exit_0_index_query_no_hits_and_verify_json(self) -> None:
        idx_proc = self._run_cli(
            "index",
            "--db",
            self.db_path,
            "--corpus",
            f"{ACME_PROFILE_PATH}:{ACME_CORPUS_ROOT}",
        )
        self.assertEqual(idx_proc.returncode, 0, idx_proc.stderr)
        idx_payload = json.loads(idx_proc.stdout)
        self.assertEqual(idx_payload["projects"], ["acme-notes"])
        self.assertGreater(idx_payload["doc_count"], 0)
        self.assertGreater(idx_payload["chunk_count"], 0)
        self.assertEqual(idx_proc.stderr, "")

        # Query with hits
        q_proc = self._run_cli("query", "--db", self.db_path, "--text", "FTS5")
        self.assertEqual(q_proc.returncode, 0, q_proc.stderr)
        q_payload = json.loads(q_proc.stdout)
        self.assertEqual(q_payload["result"], "HITS")
        self.assertGreater(len(q_payload["hits"]), 0)
        self.assertEqual(q_proc.stderr, "")

        # Query with NO_HITS -> still exit 0
        no_hits_proc = self._run_cli(
            "query",
            "--db",
            self.db_path,
            "--text",
            "nonexistent_token_xyzzy_12345",
        )
        self.assertEqual(no_hits_proc.returncode, 0, no_hits_proc.stderr)
        no_hits_payload = json.loads(no_hits_proc.stdout)
        self.assertEqual(no_hits_payload["result"], "NO_HITS")
        self.assertEqual(no_hits_payload["hits"], [])

        # Verify -> exit 0 and valid JSON
        v_proc = self._run_cli("verify", "--db", self.db_path)
        self.assertEqual(v_proc.returncode, 0, v_proc.stderr)
        v_payload = json.loads(v_proc.stdout)
        self.assertIn("documents", v_payload)
        self.assertIn("warnings", v_payload)
        self.assertFalse(v_payload["has_violation"])

    def test_tamper_fixture_verify_exit_1_and_query_exit_0_warnings(self) -> None:
        prov_dir = os.path.join(self.work_dir, "prov")
        env_data = _install_provenance_workspace(prov_dir)
        docs_dir = env_data["docs_dir"]
        repo_dir = env_data["repo_dir"]
        corpus_dir = env_data["corpus_dir"]

        idx_proc = self._run_cli(
            "index",
            "--db",
            self.db_path,
            "--corpus",
            f"{ACME_PROFILE_PATH}:{corpus_dir}",
        )
        self.assertEqual(idx_proc.returncode, 0, idx_proc.stderr)

        # Clean verify -> exit 0
        clean_v = self._run_cli(
            "verify",
            "--db",
            self.db_path,
            "--docs-path",
            docs_dir,
            "--repo-path",
            repo_dir,
        )
        self.assertEqual(clean_v.returncode, 0, clean_v.stderr)
        clean_payload = json.loads(clean_v.stdout)
        self.assertTrue(clean_payload["ok"])
        self.assertFalse(clean_payload["has_violation"])

        # Tamper local_owner_doc by 1 byte
        local_file = os.path.join(docs_dir, "owner-spec.md")
        with open(local_file, "rb") as handle:
            raw = handle.read()
        with open(local_file, "wb") as handle:
            handle.write(b"Z" + raw[1:])

        # verify -> exit 1, stdout STILL complete valid JSON with SOURCE_HASH_MISMATCH
        bad_v = self._run_cli(
            "verify",
            "--db",
            self.db_path,
            "--docs-path",
            docs_dir,
            "--repo-path",
            repo_dir,
        )
        self.assertEqual(bad_v.returncode, 1)
        bad_v_payload = json.loads(bad_v.stdout)
        self.assertFalse(bad_v_payload["ok"])
        self.assertTrue(bad_v_payload["has_violation"])
        self.assertIn(
            "SOURCE_HASH_MISMATCH",
            {w["code"] for w in bad_v_payload["warnings"]},
        )
        _assert_no_abs_paths(self, bad_v.stdout, (self.work_dir,))
        _assert_no_abs_paths(self, bad_v.stderr, (self.work_dir,))

        # query -> exit 0, warnings includes SOURCE_HASH_MISMATCH
        bad_q = self._run_cli(
            "query",
            "--db",
            self.db_path,
            "--text",
            "provenance_local_only",
            "--docs-path",
            docs_dir,
            "--repo-path",
            repo_dir,
        )
        self.assertEqual(bad_q.returncode, 0, bad_q.stderr)
        bad_q_payload = json.loads(bad_q.stdout)
        self.assertEqual(bad_q_payload["result"], "HITS")
        self.assertIn(
            "SOURCE_HASH_MISMATCH",
            {w["code"] for w in bad_q_payload["warnings"]},
        )
        self.assertEqual(
            bad_q_payload["hits"][0]["verification_state"],
            "SOURCE_HASH_MISMATCH",
        )
        _assert_no_abs_paths(self, bad_q.stdout, (self.work_dir,))

        # Missing docs_path/repo_path -> SOURCE_UNAVAILABLE only, verify exit 0 (has_violation=False)
        unavail_v = self._run_cli("verify", "--db", self.db_path)
        self.assertEqual(unavail_v.returncode, 0, unavail_v.stderr)
        unavail_payload = json.loads(unavail_v.stdout)
        self.assertFalse(unavail_payload["ok"])
        self.assertFalse(unavail_payload["has_violation"])
        self.assertIn(
            "SOURCE_UNAVAILABLE",
            {w["code"] for w in unavail_payload["warnings"]},
        )

        # LINES_OUT_OF_RANGE -> verify exit 1, stdout valid JSON with has_violation=True
        oor_corpus = os.path.join(self.work_dir, "oor-corpus")
        oor_doc = os.path.join(docs_dir, "short-spec.md")
        _write_text(oor_doc, "only one line\n")
        oor_sha = _sha256_file(oor_doc)
        _write_text(
            os.path.join(oor_corpus, "notes", "ACME-910-oor.md"),
            (
                "---\n"
                'title: "OOR Verify Test"\n'
                'doc_id: "ACME-910"\n'
                "document_type: note\n"
                "status: approved\n"
                "owner: acme-team\n"
                "sources:\n"
                "  - id: S01\n"
                "    kind: local_owner_doc\n"
                '    ref: "short-spec.md"\n'
                '    lines: "L1-L99"\n'
                f'    sha256: "{oor_sha}"\n'
                '    role: "confirmed-decision"\n'
                "---\n\n"
                "Line range out of bounds test.\n"
            ),
        )
        oor_db = os.path.join(self.work_dir, "oor.sqlite")
        oor_idx = self._run_cli(
            "index", "--db", oor_db, "--corpus", f"{ACME_PROFILE_PATH}:{oor_corpus}"
        )
        self.assertEqual(oor_idx.returncode, 0, oor_idx.stderr)
        oor_v = self._run_cli("verify", "--db", oor_db, "--docs-path", docs_dir)
        self.assertEqual(oor_v.returncode, 1)
        oor_payload = json.loads(oor_v.stdout)
        self.assertTrue(oor_payload["has_violation"])
        self.assertIn(
            "LINES_OUT_OF_RANGE",
            {w["code"] for w in oor_payload["warnings"]},
        )
        _assert_no_abs_paths(self, oor_v.stdout, (self.work_dir,))
        _assert_no_abs_paths(self, oor_v.stderr, (self.work_dir,))

    def test_cli_query_and_verify_byte_for_byte_parity_with_service(self) -> None:
        prov_dir = os.path.join(self.work_dir, "prov")
        env_data = _install_provenance_workspace(prov_dir)
        docs_dir = env_data["docs_dir"]
        repo_dir = env_data["repo_dir"]
        corpus_dir = env_data["corpus_dir"]

        idx_proc = self._run_cli(
            "index",
            "--db",
            self.db_path,
            "--corpus",
            f"{ACME_PROFILE_PATH}:{corpus_dir}",
        )
        self.assertEqual(idx_proc.returncode, 0, idx_proc.stderr)

        q_proc = self._run_cli_bytes(
            "query",
            "--db",
            self.db_path,
            "--text",
            "ACME",
            "--project",
            "acme-notes",
            "--document-type",
            "adr",
            "--include-inactive",
            "--limit",
            "5",
            "--docs-path",
            docs_dir,
            "--repo-path",
            repo_dir,
        )
        self.assertEqual(q_proc.returncode, 0, q_proc.stderr.decode("utf-8", "replace"))

        svc_query_res = service.query(
            self.db_path,
            "ACME",
            filters={
                "project": "acme-notes",
                "status": None,
                "document_type": "adr",
                "include_inactive": True,
            },
            limit=5,
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        expected_query_bytes = contracts.canonical_json(svc_query_res).encode("utf-8")
        self.assertEqual(q_proc.stdout, expected_query_bytes + b"\n")
        self.assertEqual(q_proc.stdout.rstrip(b"\n"), expected_query_bytes)

        v_proc = self._run_cli_bytes(
            "verify",
            "--db",
            self.db_path,
            "--doc-id",
            "ACME-901",
            "--project",
            "acme-notes",
            "--docs-path",
            docs_dir,
            "--repo-path",
            repo_dir,
        )
        self.assertEqual(v_proc.returncode, 0, v_proc.stderr.decode("utf-8", "replace"))
        svc_verify_res = service.verify(
            self.db_path,
            doc_id="ACME-901",
            project="acme-notes",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        expected_verify_bytes = contracts.canonical_json(svc_verify_res).encode("utf-8")
        self.assertEqual(v_proc.stdout, expected_verify_bytes + b"\n")

    def test_multi_project_repeatable_corpus_and_starter_builtin_vs_json_path(self) -> None:
        beta_root = os.path.join(self.work_dir, "beta-corpus")
        _write_text(
            os.path.join(beta_root, "ops-kb", "BETA-INC-01.md"),
            (
                "---\n"
                'title: "Beta OnCall Failover Runbook"\n'
                'doc_id: "BETA-INC-01"\n'
                "document_type: playbook\n"
                "status: published\n"
                "owner: beta-sre\n"
                "service: payments-api\n"
                "---\n\n"
                "# Failover Procedure\n\n"
                "Switch traffic during beta_unique_failover_token outage.\n"
            ),
        )

        multi_db = os.path.join(self.work_dir, "multi.sqlite")
        multi_idx = self._run_cli(
            "index",
            "--db",
            multi_db,
            "--corpus",
            f"{ACME_PROFILE_PATH}:{ACME_CORPUS_ROOT}",
            "--corpus",
            f"{BETA_PROFILE_PATH}:{beta_root}",
        )
        self.assertEqual(multi_idx.returncode, 0, multi_idx.stderr)
        multi_summary = json.loads(multi_idx.stdout)
        self.assertEqual(multi_summary["projects"], ["acme-notes", "beta-ops"])

        beta_q = self._run_cli(
            "query",
            "--db",
            multi_db,
            "--text",
            "beta_unique_failover_token",
            "--project",
            "beta-ops",
        )
        self.assertEqual(beta_q.returncode, 0, beta_q.stderr)
        beta_payload = json.loads(beta_q.stdout)
        self.assertEqual(beta_payload["result"], "HITS")
        self.assertEqual(beta_payload["hits"][0]["project"], "beta-ops")
        self.assertEqual(beta_payload["hits"][0]["doc_id"], "BETA-INC-01")

        # Built-in `starter` profile vs JSON file path profile produce identical fingerprints
        starter_builtin_db = os.path.join(self.work_dir, "starter-builtin.sqlite")
        starter_json_db = os.path.join(self.work_dir, "starter-json.sqlite")

        starter_builtin_proc = self._run_cli(
            "index",
            "--db",
            starter_builtin_db,
            "--corpus",
            "starter:examples/knowledge",
        )
        self.assertEqual(starter_builtin_proc.returncode, 0, starter_builtin_proc.stderr)
        starter_builtin_summary = json.loads(starter_builtin_proc.stdout)
        self.assertEqual(starter_builtin_summary["projects"], ["starter"])
        self.assertGreaterEqual(starter_builtin_summary["doc_count"], 3)

        starter_json_proc = self._run_cli(
            "index",
            "--db",
            starter_json_db,
            "--corpus",
            f"{STARTER_PROFILE_PATH}:{EXAMPLES_CORPUS_ROOT}",
        )
        self.assertEqual(starter_json_proc.returncode, 0, starter_json_proc.stderr)
        starter_json_summary = json.loads(starter_json_proc.stdout)
        self.assertEqual(
            starter_builtin_summary["fingerprint"], starter_json_summary["fingerprint"]
        )

        starter_q = self._run_cli(
            "query",
            "--db",
            starter_builtin_db,
            "--text",
            "starter",
            "--include-inactive",
        )
        self.assertEqual(starter_q.returncode, 0, starter_q.stderr)
        starter_q_payload = json.loads(starter_q.stdout)
        self.assertEqual(starter_q_payload["index"]["projects"], ["starter"])
        self.assertIn(starter_q_payload["result"], ("HITS", "NO_HITS"))

        starter_v = self._run_cli(
            "verify",
            "--db",
            starter_builtin_db,
        )
        self.assertEqual(starter_v.returncode, 0, starter_v.stderr)
        starter_v_payload = json.loads(starter_v.stdout)
        self.assertEqual(starter_v_payload["index"]["projects"], ["starter"])
        self.assertTrue(
            {"starter-001", "starter-002", "starter-003"}.issubset(
                {d["doc_id"] for d in starter_v_payload["documents"]}
            )
        )

    def test_exit_2_index_unavailable_missing_and_corrupt_db(self) -> None:
        missing_db = os.path.join(self.work_dir, "does-not-exist.sqlite")
        q_missing = self._run_cli("query", "--db", missing_db, "--text", "hello")
        self.assertEqual(q_missing.returncode, 2)
        self.assertEqual(q_missing.stdout, "")
        _assert_error_stderr(
            self, q_missing.stderr, "INDEX_UNAVAILABLE", (self.work_dir,)
        )

        # Corrupt non-SQLite file
        corrupt_db = _write_text(
            os.path.join(self.work_dir, "corrupt.sqlite"), "not a sqlite file\n"
        )
        v_corrupt = self._run_cli("verify", "--db", corrupt_db)
        self.assertEqual(v_corrupt.returncode, 2)
        self.assertEqual(v_corrupt.stdout, "")
        _assert_error_stderr(
            self, v_corrupt.stderr, "INDEX_UNAVAILABLE", (self.work_dir,)
        )

    def test_exit_3_profile_violation_and_corpus_parse_error(self) -> None:
        # 1) PROFILE_VIOLATION (valid YAML frontmatter violating profile owner/doc_id)
        bad_fm_root = os.path.join(self.work_dir, "bad-fm-corpus")
        _write_text(
            os.path.join(bad_fm_root, "notes", "bad-doc.md"),
            (
                "---\n"
                'title: "Bad Owner"\n'
                'doc_id: "ACME-099"\n'
                "document_type: note\n"
                "status: approved\n"
                "owner: rogue-owner\n"
                "---\n\n"
                "# Body\n"
            ),
        )
        viol_proc = self._run_cli(
            "index",
            "--db",
            self.db_path,
            "--corpus",
            f"{ACME_PROFILE_PATH}:{bad_fm_root}",
        )
        self.assertEqual(viol_proc.returncode, 3)
        self.assertEqual(viol_proc.stdout, "")
        self.assertIn("notes/bad-doc.md", viol_proc.stderr)
        _assert_error_stderr(
            self, viol_proc.stderr, "PROFILE_VIOLATION", (self.work_dir,)
        )

        # 2) CORPUS_PARSE_ERROR (unterminated frontmatter)
        parse_err_root = os.path.join(self.work_dir, "parse-err-corpus")
        _write_text(
            os.path.join(parse_err_root, "notes", "broken.md"),
            "---\ntitle: Unterminated\n",
        )
        parse_proc = self._run_cli(
            "index",
            "--db",
            self.db_path,
            "--corpus",
            f"{ACME_PROFILE_PATH}:{parse_err_root}",
        )
        self.assertEqual(parse_proc.returncode, 3)
        self.assertEqual(parse_proc.stdout, "")
        _assert_error_stderr(
            self, parse_proc.stderr, "CORPUS_PARSE_ERROR", (self.work_dir,)
        )

    def test_exit_4_profile_unknown_invalid_and_config_error(self) -> None:
        # 1) PROFILE_UNKNOWN (missing file path with abs path)
        missing_prof = os.path.join(self.work_dir, "missing.profile.json")
        unk_proc = self._run_cli(
            "index",
            "--db",
            self.db_path,
            "--corpus",
            f"{missing_prof}:{ACME_CORPUS_ROOT}",
        )
        self.assertEqual(unk_proc.returncode, 4)
        _assert_error_stderr(
            self, unk_proc.stderr, "PROFILE_UNKNOWN", (self.work_dir,)
        )

        # 2) PROFILE_INVALID (broken JSON profile)
        bad_prof = _write_text(
            os.path.join(self.work_dir, "broken.profile.json"),
            "{not valid json",
        )
        inv_proc = self._run_cli(
            "index",
            "--db",
            self.db_path,
            "--corpus",
            f"{bad_prof}:{ACME_CORPUS_ROOT}",
        )
        self.assertEqual(inv_proc.returncode, 4)
        _assert_error_stderr(
            self, inv_proc.stderr, "PROFILE_INVALID", (self.work_dir,)
        )

        # 3) CONFIG_ERROR (refuse to overwrite foreign SQLite DB)
        foreign_db = os.path.join(self.work_dir, "foreign.sqlite")
        conn = sqlite3.connect(foreign_db)
        conn.execute("CREATE TABLE other (id INTEGER PRIMARY KEY)")
        conn.commit()
        conn.close()

        cfg_proc = self._run_cli(
            "index",
            "--db",
            foreign_db,
            "--corpus",
            f"{ACME_PROFILE_PATH}:{ACME_CORPUS_ROOT}",
        )
        self.assertEqual(cfg_proc.returncode, 4)
        _assert_error_stderr(
            self, cfg_proc.stderr, "CONFIG_ERROR", (self.work_dir,)
        )

    def test_exit_64_usage_errors_single_line_no_abs_paths(self) -> None:
        cases = [
            [],
            ["query", "--text", "hello"],
            ["index", "--db", self.db_path],
            ["index", "--db", self.db_path, "--corpus", os.path.join(self.work_dir, "only")],
            ["query", "--db", self.db_path, "--text", "hello", "--limit", "notanint"],
            ["unknown-cmd", self.db_path],
        ]
        for argv in cases:
            proc = self._run_cli(*argv)
            self.assertEqual(proc.returncode, 64, f"argv={argv} stderr={proc.stderr!r}")
            self.assertEqual(proc.stdout, "")
            _assert_error_stderr(self, proc.stderr, "USAGE_ERROR", (self.work_dir,))

    def test_error_handling_without_writable_tempdir(self) -> None:
        readonly_tmp = "/nonexistent/readonly-tmp"
        missing_db = "/nonexistent/audit.sqlite"
        sub_env = os.environ.copy()
        sub_env["TMPDIR"] = readonly_tmp
        sub_env["TEMP"] = readonly_tmp
        sub_env["TMP"] = readonly_tmp

        usage_proc = self._run_cli("query", "--text", "hello", env=sub_env)
        self.assertEqual(usage_proc.returncode, 64, usage_proc.stderr)
        self.assertEqual(usage_proc.stdout, "")
        self.assertNotIn("Traceback", usage_proc.stderr)
        _assert_error_stderr(
            self, usage_proc.stderr, "USAGE_ERROR", (readonly_tmp,)
        )

        idx_proc = self._run_cli(
            "query", "--db", missing_db, "--text", "hello", env=sub_env
        )
        self.assertEqual(idx_proc.returncode, 2, idx_proc.stderr)
        self.assertEqual(idx_proc.stdout, "")
        self.assertNotIn("Traceback", idx_proc.stderr)
        _assert_error_stderr(
            self, idx_proc.stderr, "INDEX_UNAVAILABLE", (readonly_tmp, missing_db)
        )

        # Even if tempfile.gettempdir() raises FileNotFoundError (as in a strictly
        # read-only sandbox with no writable fallback), CLI error handling succeeds.
        with (
            mock.patch(
                "tempfile.gettempdir",
                side_effect=FileNotFoundError("no usable temporary directory"),
            ),
            mock.patch.dict(
                os.environ,
                {
                    "TMPDIR": readonly_tmp,
                    "TEMP": readonly_tmp,
                    "TMP": readonly_tmp,
                },
            ),
        ):
            out1, err1 = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out1), contextlib.redirect_stderr(err1):
                rc1 = cli.main(["query", "--text", "hello"])
            self.assertEqual(rc1, 64, err1.getvalue())
            self.assertEqual(out1.getvalue(), "")
            self.assertNotIn("Traceback", err1.getvalue())
            _assert_error_stderr(
                self, err1.getvalue(), "USAGE_ERROR", (readonly_tmp,)
            )

            out2, err2 = io.StringIO(), io.StringIO()
            with contextlib.redirect_stdout(out2), contextlib.redirect_stderr(err2):
                rc2 = cli.main(["query", "--db", missing_db, "--text", "hello"])
            self.assertEqual(rc2, 2, err2.getvalue())
            self.assertEqual(out2.getvalue(), "")
            self.assertNotIn("Traceback", err2.getvalue())
            _assert_error_stderr(
                self,
                err2.getvalue(),
                "INDEX_UNAVAILABLE",
                (readonly_tmp, missing_db),
            )


class TestM7Hygiene(unittest.TestCase):
    def test_m7_deliverables_executable_utf8_lf_no_bom_no_url_or_email(self) -> None:
        self.assertTrue(
            os.access(RAG_CLI, os.X_OK), f"{RAG_CLI} must be executable (chmod +x)"
        )
        targets = [
            CLI_MODULE_PATH,
            RAG_CLI,
            os.path.join(TESTS_DIR, "test_rag_cli.py"),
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
