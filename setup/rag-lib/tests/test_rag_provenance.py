"""Unit, integration, mutation, and hygiene tests for ragcore.provenance and ragcore.service (M6)."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from typing import Any
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import contracts, indexer, profile, provenance, service, sourceverify  # noqa: E402
from ragcore.embedding import MockEmbeddingProvider  # noqa: E402
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.storage_sqlite import SqliteFtsStorage  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
PROVENANCE_FIXTURES_DIR = os.path.join(RAG_LIB_DIR, "fixtures", "provenance")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return _sha256_bytes(handle.read())


def _write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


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


def _init_synthetic_repo(repo_dir: str, home_dir: str) -> tuple[str, str]:
    """Create a synthetic git repo in `repo_dir` from fixtures/provenance/repo-files."""
    src_tree = os.path.join(PROVENANCE_FIXTURES_DIR, "repo-files")
    if os.path.exists(repo_dir):
        shutil.rmtree(repo_dir)
    shutil.copytree(src_tree, repo_dir)
    env = _isolated_git_env(home_dir)
    git_cfg = [
        "-c",
        "user.name=fixture",
        "-c",
        "user.email=fixture@localhost",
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
    return commit_sha, _sha256_bytes(blob)


def _install_provenance_workspace(work_dir: str) -> dict[str, str]:
    """Materialize docs, synthetic git repo, and substituted corpus inside `work_dir`."""
    home_dir = os.path.join(work_dir, "home")
    os.makedirs(home_dir, exist_ok=True)
    docs_dir = os.path.join(work_dir, "local_docs")
    shutil.copytree(os.path.join(PROVENANCE_FIXTURES_DIR, "docs"), docs_dir)
    local_sha = _sha256_file(os.path.join(docs_dir, "owner-spec.md"))

    repo_dir = os.path.join(work_dir, "synth_repo")
    commit_sha, git_sha = _init_synthetic_repo(repo_dir, home_dir)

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
        "home": home_dir,
        "docs_dir": docs_dir,
        "repo_dir": repo_dir,
        "corpus_dir": corpus_dir,
        "local_sha": local_sha,
        "git_commit": commit_sha,
        "git_sha": git_sha,
    }


def _assert_no_silent_warnings(payload: dict[str, Any]) -> None:
    """Fail loudly if any non-verified/non-not-applicable source is missing from warnings."""
    warning_keys = {
        (w["code"], w["doc_id"], w["source_id"]) for w in payload["warnings"]
    }
    items = payload["hits"] if "hits" in payload else payload["documents"]
    for item in items:
        doc_id = item["doc_id"]
        states = []
        for src in item["sources"]:
            state = src["verification"]["state"]
            states.append(state)
            if state not in ("verified", "not-applicable"):
                sid = str(src.get("id") or "")
                assert (state, doc_id, sid) in warning_keys, (
                    f"silent provenance failure: ({state}, {doc_id}, {sid}) missing from warnings"
                )
        expected_agg = contracts.aggregate_verification_state(states)
        assert item["verification_state"] == expected_agg, (
            f"aggregated state mismatch for {doc_id}: {item['verification_state']} != {expected_agg}"
        )
    if "ok" in payload:
        assert payload["ok"] == (len(payload["warnings"]) == 0)
    if "has_violation" in payload:
        expected_viol = any(
            w["code"] in ("SOURCE_HASH_MISMATCH", "LINES_OUT_OF_RANGE")
            for w in payload["warnings"]
        )
        assert payload["has_violation"] == expected_viol


class TestProvenanceUnit(unittest.TestCase):
    def setUp(self) -> None:
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-provenance-unit"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.env_data = _install_provenance_workspace(self.work_dir)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_resolve_source_paths_precedence_and_quiet_fallback(self) -> None:
        cfg_file = os.path.join(self.work_dir, "harness.json")
        cfg_docs = os.path.join(self.work_dir, "cfg_docs")
        cfg_repo = os.path.join(self.work_dir, "cfg_repo")
        _write_text(
            cfg_file,
            json.dumps({"kb_path": cfg_docs, "harness_path": cfg_repo}),
        )
        pmeta = {
            "config_binding": {
                "file": cfg_file,
                "docs_path_key": "kb_path",
                "repo_path_key": "harness_path",
            }
        }

        # 1) Explicit parameters win over config_binding
        exp_docs = os.path.join(self.work_dir, "explicit_docs")
        exp_repo = os.path.join(self.work_dir, "explicit_repo")
        self.assertEqual(
            provenance.resolve_source_paths(pmeta, docs_path=exp_docs, repo_path=exp_repo),
            (exp_docs, exp_repo),
        )
        # Mixed: explicit docs_path + config repo_path
        self.assertEqual(
            provenance.resolve_source_paths(pmeta, docs_path=exp_docs, repo_path=None),
            (exp_docs, cfg_repo),
        )

        # 2) Config binding resolves when explicit args are None
        self.assertEqual(
            provenance.resolve_source_paths(pmeta),
            (cfg_docs, cfg_repo),
        )

        # 3) Missing config file -> quiet fallback to (None, None)
        missing_meta = {
            "config_binding": {
                "file": os.path.join(self.work_dir, "missing.json"),
                "docs_path_key": "kb_path",
                "repo_path_key": "harness_path",
            }
        }
        self.assertEqual(provenance.resolve_source_paths(missing_meta), (None, None))

        # 4) Broken JSON or non-dict or bad field types -> quiet fallback
        broken_cfg = os.path.join(self.work_dir, "broken.json")
        _write_text(broken_cfg, "{not valid json")
        self.assertEqual(
            provenance.resolve_source_paths(
                {
                    "config_binding": {
                        "file": broken_cfg,
                        "docs_path_key": "kb_path",
                        "repo_path_key": "harness_path",
                    }
                }
            ),
            (None, None),
        )
        _write_text(broken_cfg, json.dumps({"kb_path": 123, "harness_path": ""}))
        self.assertEqual(
            provenance.resolve_source_paths(
                {
                    "config_binding": {
                        "file": broken_cfg,
                        "docs_path_key": "kb_path",
                        "repo_path_key": "harness_path",
                    }
                }
            ),
            (None, None),
        )

        # 5) Empty / None profile_meta -> (None, None)
        self.assertEqual(provenance.resolve_source_paths({}), (None, None))
        self.assertEqual(provenance.resolve_source_paths(None), (None, None))

    def test_verify_document_delegates_to_sourceverify_and_handles_all_states(self) -> None:
        docs_dir = self.env_data["docs_dir"]
        repo_dir = self.env_data["repo_dir"]
        local_src = {
            "id": "S01",
            "kind": "local_owner_doc",
            "ref": "owner-spec.md",
            "lines": "L1-L5",
            "sha256": self.env_data["local_sha"],
            "role": "confirmed-decision",
        }
        git_src = {
            "id": "S02",
            "kind": "git_snapshot",
            "repo": "acme/sample-repo",
            "commit": self.env_data["git_commit"],
            "path": "mod01/sample.js",
            "lines": "L1-L3",
            "sha256": self.env_data["git_sha"],
            "role": "confirmed-decision",
        }
        owner_src = {
            "id": "S03",
            "kind": "owner_statement",
            "date": "2026-10-01",
            "channel": "meeting",
            "role": "confirmed-decision",
            "summary": "ok",
        }
        doc = {
            "project": "acme-notes",
            "doc_id": "ACME-901",
            "sources": [local_src, git_src, owner_src],
        }

        # Spy on sourceverify.verify_source to confirm direct delegation
        with mock.patch.object(
            sourceverify, "verify_source", wraps=sourceverify.verify_source
        ) as spy:
            ok_res = provenance.verify_document(doc, docs_dir, repo_dir)
            self.assertEqual(spy.call_count, 3)

        self.assertEqual(ok_res["verification_state"], "verified")
        self.assertEqual(ok_res["warnings"], [])
        self.assertEqual(
            [s["verification"]["state"] for s in ok_res["sources"]],
            ["verified", "verified", "not-applicable"],
        )
        # Must not leak local directory paths anywhere
        ok_json = contracts.canonical_json(ok_res)
        self.assertNotIn(self.work_dir, ok_json)
        self.assertNotIn(docs_dir, ok_json)
        self.assertNotIn(repo_dir, ok_json)

        # Subset via source_ids: owner_statement only -> not-applicable
        na_res = provenance.verify_document(doc, docs_dir, repo_dir, source_ids=["S03"])
        self.assertEqual(na_res["verification_state"], "not-applicable")
        self.assertEqual(na_res["warnings"], [])
        self.assertEqual(len(na_res["sources"]), 1)
        self.assertEqual(na_res["sources"][0]["id"], "S03")

        # Undeclared source_id referenced by entry -> SOURCE_UNAVAILABLE + warning
        missing_sid_res = provenance.verify_document(
            doc, docs_dir, repo_dir, source_ids=["S01", "S99"]
        )
        self.assertEqual(missing_sid_res["verification_state"], "SOURCE_UNAVAILABLE")
        self.assertEqual(
            missing_sid_res["warnings"],
            [{"code": "SOURCE_UNAVAILABLE", "doc_id": "ACME-901", "source_id": "S99"}],
        )

        # Missing paths (docs_path=None, repo_path=None) -> SOURCE_UNAVAILABLE
        no_paths_res = provenance.verify_document(doc, None, None)
        self.assertEqual(no_paths_res["verification_state"], "SOURCE_UNAVAILABLE")
        self.assertEqual(
            no_paths_res["warnings"],
            [
                {"code": "SOURCE_UNAVAILABLE", "doc_id": "ACME-901", "source_id": "S01"},
                {"code": "SOURCE_UNAVAILABLE", "doc_id": "ACME-901", "source_id": "S02"},
            ],
        )

        # Lines out of range -> LINES_OUT_OF_RANGE
        bad_lines_doc = {
            "project": "acme-notes",
            "doc_id": "ACME-901",
            "sources": [dict(local_src, lines="L1-L999"), dict(git_src, lines="L50")],
        }
        oor_res = provenance.verify_document(bad_lines_doc, docs_dir, repo_dir)
        self.assertEqual(oor_res["verification_state"], "LINES_OUT_OF_RANGE")
        self.assertEqual(
            oor_res["warnings"],
            [
                {"code": "LINES_OUT_OF_RANGE", "doc_id": "ACME-901", "source_id": "S01"},
                {"code": "LINES_OUT_OF_RANGE", "doc_id": "ACME-901", "source_id": "S02"},
            ],
        )

    def test_aggregation_priority_order_all_combinations(self) -> None:
        docs_dir = self.env_data["docs_dir"]
        repo_dir = self.env_data["repo_dir"]

        # Modify a copy of local doc by 1 byte for hash mismatch
        local_file = os.path.join(docs_dir, "owner-spec.md")
        with open(local_file, "rb") as handle:
            orig_bytes = handle.read()
        with open(local_file, "wb") as handle:
            handle.write(orig_bytes[:-1] + b"!")

        mismatch_src = {
            "id": "S01",
            "kind": "local_owner_doc",
            "ref": "owner-spec.md",
            "lines": "L1-L5",
            "sha256": self.env_data["local_sha"],
            "role": "confirmed-decision",
        }
        oor_git_src = {
            "id": "S02",
            "kind": "git_snapshot",
            "repo": "acme/sample-repo",
            "commit": self.env_data["git_commit"],
            "path": "mod01/sample.js",
            "lines": "L1-L99",
            "sha256": self.env_data["git_sha"],
            "role": "confirmed-decision",
        }
        unavail_src = {
            "id": "S03",
            "kind": "git_snapshot",
            "repo": "acme/sample-repo",
            "commit": "0" * 40,
            "path": "mod01/sample.js",
            "lines": "L1",
            "sha256": self.env_data["git_sha"],
            "role": "confirmed-decision",
        }
        verified_git_src = {
            "id": "S04",
            "kind": "git_snapshot",
            "repo": "acme/sample-repo",
            "commit": self.env_data["git_commit"],
            "path": "mod01/sample.js",
            "lines": "L1-L3",
            "sha256": self.env_data["git_sha"],
            "role": "confirmed-decision",
        }
        na_src = {
            "id": "S05",
            "kind": "owner_statement",
            "date": "2026-10-01",
            "channel": "meeting",
            "role": "confirmed-decision",
            "summary": "verbal",
        }

        cases = [
            ([na_src], "not-applicable", []),
            ([na_src, verified_git_src], "verified", []),
            (
                [na_src, verified_git_src, unavail_src],
                "SOURCE_UNAVAILABLE",
                [("SOURCE_UNAVAILABLE", "S03")],
            ),
            (
                [na_src, verified_git_src, unavail_src, oor_git_src],
                "LINES_OUT_OF_RANGE",
                [("SOURCE_UNAVAILABLE", "S03"), ("LINES_OUT_OF_RANGE", "S02")],
            ),
            (
                [na_src, verified_git_src, unavail_src, oor_git_src, mismatch_src],
                "SOURCE_HASH_MISMATCH",
                [
                    ("SOURCE_UNAVAILABLE", "S03"),
                    ("LINES_OUT_OF_RANGE", "S02"),
                    ("SOURCE_HASH_MISMATCH", "S01"),
                ],
            ),
        ]

        for sources, expected_state, expected_warn_pairs in cases:
            res = provenance.verify_document(
                {"project": "acme-notes", "doc_id": "ACME-MIX", "sources": sources},
                docs_dir,
                repo_dir,
            )
            self.assertEqual(res["verification_state"], expected_state)
            self.assertEqual(
                [(w["code"], w["source_id"]) for w in res["warnings"]],
                expected_warn_pairs,
            )

    def test_git_snapshot_tamper_in_new_commit_detected(self) -> None:
        repo_dir = self.env_data["repo_dir"]
        env = _isolated_git_env(self.env_data["home"])
        sample_js = os.path.join(repo_dir, "mod01", "sample.js")
        with open(sample_js, "a", encoding="utf-8", newline="\n") as handle:
            handle.write("// tampered line\n")
        git_cfg = [
            "-c",
            "user.name=fixture",
            "-c",
            "user.email=fixture@localhost",
            "-c",
            "commit.gpgsign=false",
            "-c",
            "core.autocrlf=false",
        ]
        subprocess.run(["git", "-C", repo_dir, *git_cfg, "commit", "-qam", "c2"], env=env, check=True)
        new_sha = subprocess.run(
            ["git", "-C", repo_dir, "rev-parse", "HEAD"],
            env=env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()

        # Old commit still verifies
        old_doc = {
            "project": "acme-notes",
            "doc_id": "ACME-GIT",
            "sources": [
                {
                    "id": "S02",
                    "kind": "git_snapshot",
                    "repo": "acme/sample-repo",
                    "commit": self.env_data["git_commit"],
                    "path": "mod01/sample.js",
                    "lines": "L1-L3",
                    "sha256": self.env_data["git_sha"],
                    "role": "confirmed-decision",
                }
            ],
        }
        self.assertEqual(
            provenance.verify_document(old_doc, None, repo_dir)["verification_state"],
            "verified",
        )

        # New commit with old sha256 -> SOURCE_HASH_MISMATCH
        new_doc = {
            "project": "acme-notes",
            "doc_id": "ACME-GIT",
            "sources": [dict(old_doc["sources"][0], commit=new_sha)],
        }
        bad_res = provenance.verify_document(new_doc, None, repo_dir)
        self.assertEqual(bad_res["verification_state"], "SOURCE_HASH_MISMATCH")
        self.assertEqual(
            bad_res["warnings"],
            [{"code": "SOURCE_HASH_MISMATCH", "doc_id": "ACME-GIT", "source_id": "S02"}],
        )

    def test_sanitizes_absolute_paths_in_untrusted_source_fields(self) -> None:
        secret_prefix = os.path.join(self.work_dir, "secret_root")
        doc = {
            "project": "acme-notes",
            "doc_id": "ACME-ABS",
            "sources": [
                {
                    "id": "S01",
                    "kind": "local_owner_doc",
                    "ref": os.path.join(secret_prefix, "leaked.md"),
                    "sha256": "0" * 64,
                    "role": "log",
                }
            ],
        }
        res = provenance.verify_document(doc, self.env_data["docs_dir"], None)
        self.assertEqual(res["verification_state"], "SOURCE_UNAVAILABLE")
        serialized = contracts.canonical_json(res)
        self.assertNotIn(self.work_dir, serialized)
        self.assertNotIn("secret_root", serialized)
        self.assertEqual(res["sources"][0]["ref"], "leaked.md")
        self.assertEqual(res["sources"][0]["verification"]["path"], "leaked.md")

    def test_nested_relative_local_doc_ref_preserved_without_leaking_docs_path(self) -> None:
        nested_rel = "nested/docs/sub-spec.md"
        nested_abs = os.path.join(self.env_data["docs_dir"], "nested", "docs", "sub-spec.md")
        _write_text(nested_abs, "line 1\nline 2\n")
        nested_sha = _sha256_file(nested_abs)
        doc = {
            "project": "acme-notes",
            "doc_id": "ACME-SUB",
            "sources": [
                {
                    "id": "S01",
                    "kind": "local_owner_doc",
                    "ref": nested_rel,
                    "lines": "L1-L2",
                    "sha256": nested_sha,
                    "role": "confirmed-decision",
                }
            ],
        }
        res = provenance.verify_document(doc, self.env_data["docs_dir"], None)
        self.assertEqual(res["verification_state"], "verified")
        self.assertEqual(res["warnings"], [])
        self.assertEqual(res["sources"][0]["ref"], nested_rel)
        self.assertEqual(res["sources"][0]["verification"]["path"], nested_rel)
        self.assertNotIn(self.env_data["docs_dir"], contracts.canonical_json(res))


class TestServiceIntegrationAndMutation(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-provenance-service"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.env_data = _install_provenance_workspace(self.work_dir)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)
        self.db_path = os.path.join(self.work_dir, "prov.sqlite")
        indexer.build_index(
            self.db_path, [(self.acme_profile, self.env_data["corpus_dir"])]
        )

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_service_query_and_verify_clean_canonical_json_and_draft_guard(self) -> None:
        docs_dir = self.env_data["docs_dir"]
        repo_dir = self.env_data["repo_dir"]

        # 1) Query matching section + draft doc claiming supersedes=["ACME-901"]
        res = service.query(
            self.db_path,
            "provenance_all_section",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(res["result"], "HITS")
        self.assertEqual(res["warnings"], [])
        _assert_no_silent_warnings(res)

        # Check CONTRACT §5 structure and draft supersede did NOT affect ACME-901
        self.assertEqual(
            sorted(res.keys()), ["hits", "index", "query", "result", "warnings"]
        )
        by_doc = {h["doc_id"]: h for h in res["hits"]}
        self.assertIn("ACME-901", by_doc)
        self.assertIn("ACME-903", by_doc)
        self.assertEqual(by_doc["ACME-901"]["presentation"], "active")
        self.assertEqual(by_doc["ACME-901"]["superseded_by"], [])
        self.assertEqual(by_doc["ACME-901"]["verification_state"], "verified")
        self.assertEqual(by_doc["ACME-903"]["presentation"], "draft")
        self.assertEqual(by_doc["ACME-903"]["supersedes"], ["ACME-901"])
        self.assertEqual(by_doc["ACME-903"]["verification_state"], "verified")

        expected_hit_keys = [
            "chunk_id",
            "doc_id",
            "document_type",
            "path",
            "presentation",
            "project",
            "rank",
            "score",
            "snippet",
            "sources",
            "status",
            "superseded_by",
            "supersedes",
            "title",
            "verification_state",
        ]
        self.assertEqual(sorted(by_doc["ACME-901"].keys()), expected_hit_keys)

        # Canonical JSON serialization succeeds and leaks no absolute paths
        serialized = contracts.canonical_json(res)
        parsed = json.loads(serialized)
        self.assertEqual(parsed["result"], "HITS")
        for forbidden in (self.work_dir, docs_dir, repo_dir, REPO_ROOT):
            self.assertNotIn(forbidden, serialized)

        # 2) Query owner_statement-only doc -> verification_state="not-applicable"
        na_res = service.query(
            self.db_path,
            "provenance_na_doc",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(na_res["result"], "HITS")
        self.assertEqual(na_res["hits"][0]["doc_id"], "ACME-902")
        self.assertEqual(na_res["hits"][0]["verification_state"], "not-applicable")
        self.assertEqual(na_res["warnings"], [])
        _assert_no_silent_warnings(na_res)

        # 3) NO_HITS query
        empty_res = service.query(
            self.db_path,
            "nonexistent_provenance_token",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(empty_res["result"], "NO_HITS")
        self.assertEqual(empty_res["hits"], [])
        self.assertEqual(empty_res["warnings"], [])

        # 4) service.verify() clean run
        v_res = service.verify(self.db_path, docs_path=docs_dir, repo_path=repo_dir)
        self.assertTrue(v_res["ok"])
        self.assertFalse(v_res["has_violation"])
        self.assertEqual(v_res["warnings"], [])
        self.assertEqual(
            [d["doc_id"] for d in v_res["documents"]],
            ["ACME-901", "ACME-902", "ACME-903"],
        )
        self.assertEqual(
            [d["verification_state"] for d in v_res["documents"]],
            ["verified", "not-applicable", "verified"],
        )
        _assert_no_silent_warnings(v_res)
        v_json = contracts.canonical_json(v_res)
        self.assertNotIn(self.work_dir, v_json)

    def test_fenced_entry_verifies_only_referenced_source_subset(self) -> None:
        docs_dir = self.env_data["docs_dir"]
        repo_dir = self.env_data["repo_dir"]

        # Tamper S01 (local_owner_doc) by 1 byte while keeping S02 (git_snapshot) valid!
        local_file = os.path.join(docs_dir, "owner-spec.md")
        with open(local_file, "rb") as handle:
            raw = handle.read()
        with open(local_file, "wb") as handle:
            handle.write(b"X" + raw[1:])

        # Entry ACME-DEC-902 references ONLY [S02] -> must be verified with NO warnings!
        git_only = service.query(
            self.db_path,
            "provenance_git_only",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(git_only["result"], "HITS")
        self.assertEqual(len(git_only["hits"]), 1)
        hit_git = git_only["hits"][0]
        self.assertEqual([s["id"] for s in hit_git["sources"]], ["S02"])
        self.assertEqual(hit_git["verification_state"], "verified")
        self.assertEqual(git_only["warnings"], [])
        _assert_no_silent_warnings(git_only)

        # Entry ACME-DEC-903 references ONLY [S03] -> not-applicable, NO warnings!
        owner_only = service.query(
            self.db_path,
            "provenance_owner_only",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(owner_only["result"], "HITS")
        self.assertEqual(owner_only["hits"][0]["verification_state"], "not-applicable")
        self.assertEqual(owner_only["warnings"], [])
        _assert_no_silent_warnings(owner_only)

        # Entry ACME-DEC-901 references [S01] -> SOURCE_HASH_MISMATCH + warning!
        local_only = service.query(
            self.db_path,
            "provenance_local_only",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(local_only["result"], "HITS")
        hit_local = local_only["hits"][0]
        self.assertEqual([s["id"] for s in hit_local["sources"]], ["S01"])
        self.assertEqual(hit_local["verification_state"], "SOURCE_HASH_MISMATCH")
        self.assertEqual(
            local_only["warnings"],
            [{"code": "SOURCE_HASH_MISMATCH", "doc_id": "ACME-901", "source_id": "S01"}],
        )
        _assert_no_silent_warnings(local_only)

        # Entry ACME-DEC-904 references [S01, S02, S03] -> aggregated SOURCE_HASH_MISMATCH
        mixed = service.query(
            self.db_path,
            "provenance_mixed_entry",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(
            [s["id"] for s in mixed["hits"][0]["sources"]],
            ["S01", "S02", "S03"],
        )
        self.assertEqual(mixed["hits"][0]["verification_state"], "SOURCE_HASH_MISMATCH")
        self.assertEqual(
            mixed["warnings"],
            [{"code": "SOURCE_HASH_MISMATCH", "doc_id": "ACME-901", "source_id": "S01"}],
        )
        _assert_no_silent_warnings(mixed)

        # Deduplicated warnings when multiple hits share same doc_id + source_id (ACME-901)
        multi_hit = service.query(
            self.db_path,
            "ACME",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(
            multi_hit["warnings"],
            [
                {"code": "SOURCE_HASH_MISMATCH", "doc_id": "ACME-901", "source_id": "S01"},
                {"code": "SOURCE_HASH_MISMATCH", "doc_id": "ACME-903", "source_id": "S01"},
            ],
        )
        _assert_no_silent_warnings(multi_hit)

        # service.verify() reports ok=False, has_violation=True
        v_bad = service.verify(self.db_path, docs_path=docs_dir, repo_path=repo_dir)
        self.assertFalse(v_bad["ok"])
        self.assertTrue(v_bad["has_violation"])
        self.assertEqual(
            v_bad["warnings"],
            [
                {"code": "SOURCE_HASH_MISMATCH", "doc_id": "ACME-901", "source_id": "S01"},
                {"code": "SOURCE_HASH_MISMATCH", "doc_id": "ACME-903", "source_id": "S01"},
            ],
        )
        _assert_no_silent_warnings(v_bad)

    def test_fenced_entry_undeclared_source_id_emits_unavailable_warning(self) -> None:
        corpus_dir = self.env_data["corpus_dir"]
        _write_text(
            os.path.join(corpus_dir, "notes", "adr", "ACME-904-missing-sid.md"),
            (
                "---\n"
                "title: \"條目引用未宣告來源測試\"\n"
                "doc_id: \"ACME-904\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: []\n"
                "sources:\n"
                "  - id: \"S01\"\n"
                "    kind: \"owner_statement\"\n"
                "    date: \"2026-10-03\"\n"
                "    channel: \"meeting\"\n"
                "    role: \"log\"\n"
                "    summary: \"declared\"\n"
                "---\n\n"
                "## 條目\n\n"
                "```decision\n"
                "id: \"ACME-DEC-990\"\n"
                "statement: \"undeclared_source_signal references S99\"\n"
                "status: \"approved\"\n"
                "superseded_by: null\n"
                "sources: [S01, S99]\n"
                "```\n"
            ),
        )
        db2 = os.path.join(self.work_dir, "missing_sid.sqlite")
        indexer.build_index(db2, [(self.acme_profile, corpus_dir)])
        res = service.query(db2, "undeclared_source_signal")
        self.assertEqual(res["result"], "HITS")
        self.assertEqual(res["hits"][0]["verification_state"], "SOURCE_UNAVAILABLE")
        self.assertEqual(
            res["warnings"],
            [{"code": "SOURCE_UNAVAILABLE", "doc_id": "ACME-904", "source_id": "S99"}],
        )
        _assert_no_silent_warnings(res)

    def test_public_storage_backend_preserves_undeclared_entry_source_warning(
        self,
    ) -> None:
        def _wrap_public_backend(
            delegate: contracts.StorageBackend,
        ) -> contracts.StorageBackend:
            class PublicBackend(contracts.StorageBackend):
                @property
                def supports_vectors(self) -> bool:
                    return bool(delegate.supports_vectors)

                def rebuild(
                    self,
                    chunks: Any,
                    docs: Any,
                    meta: dict[str, Any],
                    vectors: list[list[float]] | None = None,
                ) -> None:
                    delegate.rebuild(chunks, docs, meta, vectors=vectors)

                def search(
                    self,
                    tokens: Any,
                    filters: dict[str, Any],
                    limit: int,
                    query_vector: list[float] | None = None,
                ) -> list[contracts.RawHit]:
                    return delegate.search(
                        tokens, filters, limit, query_vector=query_vector
                    )

                def get_document(self, project: str, doc_id: str) -> dict[str, Any]:
                    return delegate.get_document(project, doc_id)

                def meta(self) -> dict[str, Any]:
                    return delegate.meta()

                def close(self) -> None:
                    delegate.close()

            return PublicBackend()

        proxy_corpus = os.path.join(self.work_dir, "public_proxy_corpus")
        _write_text(
            os.path.join(proxy_corpus, "notes", "adr", "ACME-905-public-proxy.md"),
            (
                "---\n"
                "title: \"公開介面代理後端條目來源測試\"\n"
                "doc_id: \"ACME-905\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: []\n"
                "sources:\n"
                "  - id: \"S01\"\n"
                "    kind: \"owner_statement\"\n"
                "    date: \"2026-10-03\"\n"
                "    channel: \"meeting\"\n"
                "    role: \"log\"\n"
                "    summary: \"declared\"\n"
                "---\n\n"
                "## 條目\n\n"
                "```decision\n"
                "id: \"ACME-DEC-995\"\n"
                "statement: \"public_proxy_undeclared_signal references S99\"\n"
                "status: \"approved\"\n"
                "superseded_by: null\n"
                "sources: [S01, S99]\n"
                "```\n"
            ),
        )

        mem = InMemoryBackend()
        indexer.build_index(
            None,
            [(self.acme_profile, proxy_corpus)],
            backend_factory=lambda: mem,
        )
        sqlite_db = os.path.join(self.work_dir, "public_proxy.sqlite")
        indexer.build_index(sqlite_db, [(self.acme_profile, proxy_corpus)])
        sqlite_ro = SqliteFtsStorage(sqlite_db, read_only=True)
        try:
            for raw_backend in (mem, sqlite_ro):
                public_backend = _wrap_public_backend(raw_backend)
                self.assertEqual(vars(public_backend), {})
                self.assertFalse(hasattr(public_backend, "_inner"))

                res = service.query(public_backend, "public_proxy_undeclared_signal")
                self.assertEqual(res["result"], "HITS")
                self.assertEqual(len(res["hits"]), 1)
                hit = res["hits"][0]
                self.assertEqual([s["id"] for s in hit["sources"]], ["S01", "S99"])
                by_sid = {s["id"]: s for s in hit["sources"]}
                self.assertEqual(
                    by_sid["S99"]["verification"]["state"], "SOURCE_UNAVAILABLE"
                )
                self.assertEqual(hit["verification_state"], "SOURCE_UNAVAILABLE")
                self.assertIn(
                    {
                        "code": "SOURCE_UNAVAILABLE",
                        "doc_id": "ACME-905",
                        "source_id": "S99",
                    },
                    res["warnings"],
                )
                _assert_no_silent_warnings(res)
        finally:
            sqlite_ro.close()

    def test_missing_paths_and_lines_out_of_range_in_service_verify(self) -> None:
        # 1) Missing docs_path and repo_path -> SOURCE_UNAVAILABLE, ok=False, has_violation=False
        unavail = service.verify(self.db_path, docs_path=None, repo_path=None)
        self.assertFalse(unavail["ok"])
        self.assertFalse(unavail["has_violation"])
        self.assertEqual(
            unavail["warnings"],
            [
                {"code": "SOURCE_UNAVAILABLE", "doc_id": "ACME-901", "source_id": "S01"},
                {"code": "SOURCE_UNAVAILABLE", "doc_id": "ACME-901", "source_id": "S02"},
                {"code": "SOURCE_UNAVAILABLE", "doc_id": "ACME-903", "source_id": "S01"},
            ],
        )
        _assert_no_silent_warnings(unavail)

        # Query also remains non-fatal and surfaces warnings
        q_unavail = service.query(self.db_path, "provenance_all_section")
        self.assertEqual(q_unavail["result"], "HITS")
        _assert_no_silent_warnings(q_unavail)

        # 2) LINES_OUT_OF_RANGE -> ok=False, has_violation=True
        oor_corpus = os.path.join(self.work_dir, "oor_corpus")
        shutil.copytree(self.env_data["corpus_dir"], oor_corpus)
        p901 = os.path.join(oor_corpus, "notes", "adr", "ACME-901-provenance-all.md")
        with open(p901, "r", encoding="utf-8") as handle:
            text = handle.read()
        _write_text(p901, text.replace('lines: "L1-L5"', 'lines: "L1-L999"'))

        oor_db = os.path.join(self.work_dir, "oor.sqlite")
        indexer.build_index(oor_db, [(self.acme_profile, oor_corpus)])
        oor_verify = service.verify(
            oor_db,
            doc_id="ACME-901",
            docs_path=self.env_data["docs_dir"],
            repo_path=self.env_data["repo_dir"],
        )
        self.assertFalse(oor_verify["ok"])
        self.assertTrue(oor_verify["has_violation"])
        self.assertEqual(
            oor_verify["warnings"],
            [{"code": "LINES_OUT_OF_RANGE", "doc_id": "ACME-901", "source_id": "S01"}],
        )
        _assert_no_silent_warnings(oor_verify)

    def test_starter_profile_config_binding_and_multi_project_verify_filtering(self) -> None:
        starter_profile = profile.load_profile("starter")
        starter_root = os.path.join(self.work_dir, "starter_root")
        _write_text(
            os.path.join(starter_root, "docs", "starter-doc.md"),
            (
                "---\n"
                "title: \"Starter Config Binding Fixture\"\n"
                "doc_id: \"starter-001\"\n"
                "document_type: \"guide\"\n"
                "status: \"approved\"\n"
                "owner: \"maintainer\"\n"
                "sources:\n"
                "  - id: \"S01\"\n"
                "    kind: \"local_owner_doc\"\n"
                "    ref: \"owner-spec.md\"\n"
                "    lines: \"L1-L5\"\n"
                f"    sha256: \"{self.env_data['local_sha']}\"\n"
                "    role: \"confirmed-decision\"\n"
                "supersedes: []\n"
                "last_verified: \"2026-10-01\"\n"
                "sensitivity: \"internal\"\n"
                "---\n\n"
                "## Guide\n\n"
                "starter_binding_signal verified through config_binding.\n"
            ),
        )
        multi_db = os.path.join(self.work_dir, "multi.sqlite")
        indexer.build_index(
            multi_db,
            [(starter_profile, starter_root), (self.acme_profile, self.env_data["corpus_dir"])],
        )

        # Write ~/.rag-harness.json inside isolated scratch HOME
        _write_text(
            os.path.join(self.env_data["home"], ".rag-harness.json"),
            json.dumps(
                {
                    "kb_path": self.env_data["docs_dir"],
                    "harness_path": self.env_data["repo_dir"],
                }
            ),
        )
        with mock.patch.dict(os.environ, {"HOME": self.env_data["home"]}):
            # Explicitly omitting docs_path/repo_path resolves starter via ~/.rag-harness.json
            q_starter = service.query(
                multi_db,
                "starter_binding_signal",
                filters={"project": "starter"},
            )
            self.assertEqual(q_starter["result"], "HITS")
            self.assertEqual(q_starter["hits"][0]["verification_state"], "verified")
            self.assertEqual(q_starter["warnings"], [])
            _assert_no_silent_warnings(q_starter)

            # verify filtered by project="starter" -> verified via config_binding
            v_starter = service.verify(multi_db, project="starter")
            self.assertTrue(v_starter["ok"])
            self.assertEqual([d["doc_id"] for d in v_starter["documents"]], ["starter-001"])

            # verify filtered by project="acme-notes" (has no config_binding) -> SOURCE_UNAVAILABLE
            v_acme = service.verify(multi_db, project="acme-notes")
            self.assertFalse(v_acme["ok"])
            self.assertFalse(v_acme["has_violation"])
            self.assertEqual(
                [(d["project"], d["doc_id"]) for d in v_acme["documents"]],
                [("acme-notes", "ACME-901"), ("acme-notes", "ACME-902"), ("acme-notes", "ACME-903")],
            )

            # verify all projects sorted by (project, doc_id)
            v_all = service.verify(
                multi_db,
                docs_path=self.env_data["docs_dir"],
                repo_path=self.env_data["repo_dir"],
            )
            self.assertTrue(v_all["ok"])
            self.assertEqual(
                [(d["project"], d["doc_id"]) for d in v_all["documents"]],
                [
                    ("acme-notes", "ACME-901"),
                    ("acme-notes", "ACME-902"),
                    ("acme-notes", "ACME-903"),
                    ("starter", "starter-001"),
                ],
            )

    def test_supports_backend_objects_and_sanitizes_unavailable_db_errors(self) -> None:
        docs_dir = self.env_data["docs_dir"]
        repo_dir = self.env_data["repo_dir"]

        # 1) Pass SqliteFtsStorage instance directly
        ro = SqliteFtsStorage(self.db_path, read_only=True)
        try:
            q_sqlite = service.query(
                ro, "provenance_local_only", docs_path=docs_dir, repo_path=repo_dir
            )
            self.assertEqual(q_sqlite["hits"][0]["verification_state"], "verified")
            v_sqlite = service.verify(
                ro, doc_id="ACME-901", docs_path=docs_dir, repo_path=repo_dir
            )
            self.assertTrue(v_sqlite["ok"])
            self.assertEqual(len(v_sqlite["documents"]), 1)
        finally:
            ro.close()

        # 2) Pass InMemoryBackend instance (with MockEmbeddingProvider) via backend=
        mem = InMemoryBackend()
        embedder = MockEmbeddingProvider(dim=16)
        indexer.build_index(
            None,
            [(self.acme_profile, self.env_data["corpus_dir"])],
            embedder=embedder,
            backend_factory=lambda: mem,
        )
        q_mem = service.query(
            None,
            "provenance_git_only",
            docs_path=docs_dir,
            repo_path=repo_dir,
            embedder=embedder,
            backend=mem,
        )
        self.assertEqual(q_mem["result"], "HITS")
        self.assertEqual(q_mem["hits"][0]["verification_state"], "verified")
        v_mem = service.verify(
            None, docs_path=docs_dir, repo_path=repo_dir, backend=mem
        )
        self.assertTrue(v_mem["ok"])
        self.assertEqual(len(v_mem["documents"]), 3)

        # 3) Missing / non-engine DB raises ERR_INDEX_UNAVAILABLE without leaking abs path
        missing_db = os.path.join(self.work_dir, "secret_dir", "missing.sqlite")
        with self.assertRaises(contracts.RagError) as ctx1:
            service.query(missing_db, "test")
        self.assertEqual(ctx1.exception.code, contracts.ERR_INDEX_UNAVAILABLE)
        self.assertEqual(ctx1.exception.exit_code, 2)
        self.assertNotIn(self.work_dir, ctx1.exception.format_stderr())
        self.assertNotIn("secret_dir", ctx1.exception.format_stderr())

        with self.assertRaises(contracts.RagError) as ctx2:
            service.verify(missing_db)
        self.assertEqual(ctx2.exception.code, contracts.ERR_INDEX_UNAVAILABLE)
        self.assertNotIn(self.work_dir, ctx2.exception.format_stderr())

        foreign_db = os.path.join(self.work_dir, "secret_dir", "foreign.sqlite")
        os.makedirs(os.path.dirname(foreign_db), exist_ok=True)
        conn = sqlite3.connect(foreign_db)
        conn.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn.execute("INSERT INTO meta(key, value) VALUES ('engine', '\"other\"')")
        conn.commit()
        conn.close()
        with self.assertRaises(contracts.RagError) as ctx3:
            service.query(foreign_db, "test")
        self.assertEqual(ctx3.exception.code, contracts.ERR_INDEX_UNAVAILABLE)
        self.assertNotIn(self.work_dir, ctx3.exception.format_stderr())

        # 4) DB file bytes stay untouched after query/verify & connection closes on error
        before_sha = _sha256_file(self.db_path)
        service.query(
            self.db_path,
            "provenance_local_only",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        service.verify(self.db_path, docs_path=docs_dir, repo_path=repo_dir)
        self.assertEqual(_sha256_file(self.db_path), before_sha)

        # Verify connection is closed in finally even when retriever fails
        with mock.patch.object(
            SqliteFtsStorage, "close", autospec=True, wraps=SqliteFtsStorage.close
        ) as close_spy:
            with self.assertRaises(contracts.RagError):
                service.query(self.db_path, "test", limit=True)  # type: ignore[arg-type]
            self.assertEqual(close_spy.call_count, 1)

        # Verify filtering by unknown doc_id returns empty verified structure
        empty_v = service.verify(
            self.db_path, doc_id="ACME-000", docs_path=docs_dir, repo_path=repo_dir
        )
        self.assertTrue(empty_v["ok"])
        self.assertFalse(empty_v["has_violation"])
        self.assertEqual(empty_v["documents"], [])
        self.assertEqual(empty_v["warnings"], [])

    def test_mutation_no_silent_ignore_warnings(self) -> None:
        """Mutation test: suppressing warnings when state != verified MUST fail verification."""
        docs_dir = self.env_data["docs_dir"]
        repo_dir = self.env_data["repo_dir"]

        # Tamper local file by 1 byte -> SOURCE_HASH_MISMATCH
        local_file = os.path.join(docs_dir, "owner-spec.md")
        with open(local_file, "rb") as handle:
            raw = handle.read()
        with open(local_file, "wb") as handle:
            handle.write(raw[:-1] + b"Z")

        # Baseline real execution passes the strict warning invariant
        real_q = service.query(
            self.db_path,
            "provenance_local_only",
            docs_path=docs_dir,
            repo_path=repo_dir,
        )
        self.assertEqual(real_q["hits"][0]["verification_state"], "SOURCE_HASH_MISMATCH")
        self.assertTrue(real_q["warnings"])
        _assert_no_silent_warnings(real_q)

        real_v = service.verify(self.db_path, docs_path=docs_dir, repo_path=repo_dir)
        self.assertTrue(real_v["warnings"])
        _assert_no_silent_warnings(real_v)

        # Mutate verify_document so warnings is silently emptied -> MUST fail invariant!
        orig_verify_document = provenance.verify_document

        def _mutated_silent_verify_document(*args: Any, **kwargs: Any) -> dict[str, Any]:
            res = orig_verify_document(*args, **kwargs)
            res["warnings"] = []
            return res

        with mock.patch.object(
            provenance, "verify_document", side_effect=_mutated_silent_verify_document
        ):
            mutated_q = service.query(
                self.db_path,
                "provenance_local_only",
                docs_path=docs_dir,
                repo_path=repo_dir,
            )
            self.assertEqual(
                mutated_q["hits"][0]["verification_state"], "SOURCE_HASH_MISMATCH"
            )
            self.assertEqual(mutated_q["warnings"], [])
            with self.assertRaises(AssertionError):
                _assert_no_silent_warnings(mutated_q)

            mutated_v = service.verify(
                self.db_path, docs_path=docs_dir, repo_path=repo_dir
            )
            self.assertEqual(mutated_v["warnings"], [])
            with self.assertRaises(AssertionError):
                _assert_no_silent_warnings(mutated_v)

        # Also prove provenance.verify_document itself never drops non-verified states
        for bad_state in ("SOURCE_HASH_MISMATCH", "LINES_OUT_OF_RANGE", "SOURCE_UNAVAILABLE"):
            with mock.patch.object(
                sourceverify,
                "verify_source",
                return_value={"state": bad_state, "path": "owner-spec.md"},
            ):
                doc_out = provenance.verify_document(
                    {
                        "project": "acme-notes",
                        "doc_id": "ACME-MUT",
                        "sources": [
                            {
                                "id": "S01",
                                "kind": "local_owner_doc",
                                "ref": "owner-spec.md",
                                "sha256": "0" * 64,
                            }
                        ],
                    },
                    docs_dir,
                    repo_dir,
                )
                self.assertEqual(doc_out["verification_state"], bad_state)
                self.assertEqual(
                    doc_out["warnings"],
                    [{"code": bad_state, "doc_id": "ACME-MUT", "source_id": "S01"}],
                )


class TestM6Hygiene(unittest.TestCase):
    def test_m6_files_utf8_lf_no_bom_no_urls_or_emails(self) -> None:
        targets = [
            os.path.join(RAG_LIB_DIR, "ragcore", "provenance.py"),
            os.path.join(RAG_LIB_DIR, "ragcore", "service.py"),
            os.path.join(TESTS_DIR, "test_rag_provenance.py"),
        ]
        for dirpath, _dirnames, filenames in os.walk(PROVENANCE_FIXTURES_DIR):
            for fname in sorted(filenames):
                targets.append(os.path.join(dirpath, fname))

        url_re = re.compile("https?" + "://")
        email_re = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")

        for path in sorted(targets):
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
