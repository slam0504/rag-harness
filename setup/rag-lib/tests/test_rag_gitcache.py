"""BDD acceptance tests for single-request bounded Git snapshot cache (RHO_S01)."""

from __future__ import annotations

import hashlib
import json
import os
from pathlib import Path
import shutil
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

from ragcore import (  # noqa: E402
    cli,
    contracts,
    corpus,
    indexer,
    profile,
    provenance,
    service,
    sourceverify,
)

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)


def record_data_source(case_id: str, test_id: str, mode: str, detail: str) -> None:
    """Append a data-source usage record to $AC_RUN_DIR/data-sources.jsonl when set."""
    run_dir = os.environ.get("AC_RUN_DIR")
    if not run_dir:
        return
    row = {"case": case_id, "test": test_id, "mode": mode, "detail": detail}
    with (Path(run_dir) / "data-sources.jsonl").open(
        "a", encoding="utf-8", newline="\n"
    ) as handle:
        handle.write(json.dumps(row, ensure_ascii=False) + "\n")


def _sha256_bytes(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def _write_text(path: str, content: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return path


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


def _git_commit_files(
    repo_dir: str,
    home_dir: str,
    files: dict[str, str],
    message: str,
    *,
    init_repo: bool = False,
) -> str:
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
    if init_repo:
        os.makedirs(repo_dir, exist_ok=True)
        subprocess.run(["git", "-C", repo_dir, "init", "-q"], env=env, check=True)
    for rel_path, content in files.items():
        _write_text(os.path.join(repo_dir, rel_path), content)
    subprocess.run(["git", "-C", repo_dir, *git_cfg, "add", "-A"], env=env, check=True)
    subprocess.run(
        ["git", "-C", repo_dir, *git_cfg, "commit", "-q", "-m", message],
        env=env,
        check=True,
    )
    return subprocess.run(
        ["git", "-C", repo_dir, "rev-parse", "HEAD"],
        env=env,
        capture_output=True,
        text=True,
        check=True,
    ).stdout.strip()


def _git_op_counts(git_spy: Any) -> tuple[int, int]:
    cat_file_count = 0
    show_count = 0
    for call in git_spy.call_args_list:
        args = call.args
        if len(args) >= 2:
            if args[1] == "cat-file":
                cat_file_count += 1
            elif args[1] == "show":
                show_count += 1
    return cat_file_count, show_count


class TestRagGitCache(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("AC-MISSING: SQLite FTS5 extension unavailable")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-gitcache"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.home_dir = os.path.join(self.work_dir, "home")
        os.makedirs(self.home_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_RHO_S01_1_reuses_git_snapshot_within_request_and_checks_each_source(
        self,
    ) -> None:
        record_data_source(
            "RHO_S01_1",
            "test_rag_gitcache.TestRagGitCache::test_RHO_S01_1_reuses_git_snapshot_within_request_and_checks_each_source",
            "fake",
            "Synthetic git repo with multiple git_snapshot sources sharing (repo_path, commit, path) and spy on sourceverify._run_git",
        )

        repo_dir = os.path.join(self.work_dir, "repo_shared")
        file_content = (
            "line 1 alpha\n"
            "line 2 beta\n"
            "line 3 gamma\n"
            "line 4 delta\n"
            "line 5 epsilon\n"
        )
        commit_sha = _git_commit_files(
            repo_dir,
            self.home_dir,
            {"src/module.py": file_content},
            "add shared module",
            init_repo=True,
        )
        self.assertEqual(len(commit_sha), 40)
        blob_sha = _sha256_bytes(file_content.encode("utf-8"))
        bad_sha = "0" * 64

        corpus_dir = os.path.join(self.work_dir, "corpus")
        _write_text(
            os.path.join(corpus_dir, "notes", "ACME-101.md"),
            f"""---
title: "快取共用測試一"
doc_id: "ACME-101"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "git_snapshot"
    repo: "acme/shared"
    commit: "{commit_sha}"
    path: "src/module.py"
    lines: "L1-L2"
    sha256: "{blob_sha}"
    role: "confirmed-decision"
  - id: "S02"
    kind: "git_snapshot"
    repo: "acme/shared"
    commit: "{commit_sha}"
    path: "src/module.py"
    lines: "L1-L2"
    sha256: "{bad_sha}"
    role: "confirmed-decision"
---

## 共用來源節

gitcache_shared_token 驗證同一請求內重用快取。

```decision
id: "ACME-DEC-101"
statement: "gitcache_shared_token 有效雜湊檢查"
status: "approved"
superseded_by: null
sources: [S01]
```

```decision
id: "ACME-DEC-102"
statement: "gitcache_shared_token 雜湊不符檢查"
status: "approved"
superseded_by: null
sources: [S02]
```
""",
        )
        _write_text(
            os.path.join(corpus_dir, "notes", "ACME-102.md"),
            f"""---
title: "快取共用測試二"
doc_id: "ACME-102"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S03"
    kind: "git_snapshot"
    repo: "acme/shared"
    commit: "{commit_sha}"
    path: "src/module.py"
    lines: "L99-L100"
    sha256: "{blob_sha}"
    role: "confirmed-decision"
  - id: "S04"
    kind: "git_snapshot"
    repo: "acme/shared"
    commit: "{commit_sha}"
    path: "src/module.py"
    lines: "L1-L3"
    sha256: "{blob_sha}"
    role: "confirmed-decision"
---

## 越界來源節

gitcache_shared_token 跨文件同檔不同預期行號檢查。
""",
        )

        db_path = os.path.join(self.work_dir, "gitcache.sqlite")
        indexer.build_index(db_path, [(self.acme_profile, corpus_dir)])

        raw_sources = {
            "S01": {
                "kind": "git_snapshot",
                "commit": commit_sha,
                "path": "src/module.py",
                "lines": "L1-L2",
                "sha256": blob_sha,
            },
            "S02": {
                "kind": "git_snapshot",
                "commit": commit_sha,
                "path": "src/module.py",
                "lines": "L1-L2",
                "sha256": bad_sha,
            },
            "S03": {
                "kind": "git_snapshot",
                "commit": commit_sha,
                "path": "src/module.py",
                "lines": "L99-L100",
                "sha256": blob_sha,
            },
            "S04": {
                "kind": "git_snapshot",
                "commit": commit_sha,
                "path": "src/module.py",
                "lines": "L1-L3",
                "sha256": blob_sha,
            },
        }
        uncached = {
            sid: sourceverify.verify_source(src, None, repo_dir)
            for sid, src in raw_sources.items()
        }
        self.assertEqual(uncached["S01"]["state"], "verified")
        self.assertEqual(uncached["S02"]["state"], "SOURCE_HASH_MISMATCH")
        self.assertEqual(uncached["S03"]["state"], "LINES_OUT_OF_RANGE")
        self.assertEqual(uncached["S04"]["state"], "verified")

        with mock.patch.object(
            sourceverify, "_run_git", wraps=sourceverify._run_git
        ) as git_spy:
            verify_res = service.verify(db_path, repo_path=repo_dir)
            v_cat, v_show = _git_op_counts(git_spy)

            git_spy.reset_mock()
            query_res = service.query(
                db_path, "gitcache_shared_token", limit=10, repo_path=repo_dir
            )
            q_cat, q_show = _git_op_counts(git_spy)

        # AC-ASSERT: RHO_S01_1 單次 verify 內相同 (repo_path, commit, path) 僅執行 1 次 cat-file 與 1 次 show
        self.assertEqual(v_cat, 1)
        self.assertEqual(v_show, 1)

        # AC-ASSERT: RHO_S01_1 單次 query 內相同 (repo_path, commit, path) 僅執行 1 次 cat-file 與 1 次 show
        self.assertEqual(q_cat, 1)
        self.assertEqual(q_show, 1)

        verify_states: dict[str, str] = {}
        for doc in verify_res["documents"]:
            for src in doc["sources"]:
                sid = str(src["id"])
                verify_states[sid] = src["verification"]["state"]
                # AC-ASSERT: RHO_S01_1 verify 每筆來源獨立核對並與無快取 verify_source 輸出一致
                self.assertEqual(
                    contracts.canonical_json(src["verification"]),
                    contracts.canonical_json(uncached[sid]),
                )
        self.assertEqual(verify_states["S01"], "verified")
        self.assertEqual(verify_states["S02"], "SOURCE_HASH_MISMATCH")
        self.assertEqual(verify_states["S03"], "LINES_OUT_OF_RANGE")
        self.assertEqual(verify_states["S04"], "verified")

        self.assertEqual(query_res["result"], "HITS")
        seen_query_sids: set[str] = set()
        for hit in query_res["hits"]:
            for src in hit["sources"]:
                sid = str(src["id"])
                seen_query_sids.add(sid)
                # AC-ASSERT: RHO_S01_1 query 每筆來源獨立核對並與無快取 verify_source 輸出一致
                self.assertEqual(
                    contracts.canonical_json(src["verification"]),
                    contracts.canonical_json(uncached[sid]),
                )
        self.assertEqual(seen_query_sids, {"S01", "S02", "S03", "S04"})

    def test_RHO_S01_2_enforces_cache_bound_repo_isolation_and_no_cross_request_local_cache(
        self,
    ) -> None:
        record_data_source(
            "RHO_S01_2",
            "test_rag_gitcache.TestRagGitCache::test_RHO_S01_2_enforces_cache_bound_repo_isolation_and_no_cross_request_local_cache",
            "fake",
            "Synthetic multi-repo git snapshots, LRU capacity bound, missing commit/path, and mutable local_owner_doc",
        )

        # AC-ASSERT: RHO_S01_2 sourceverify 須提供有界快取類別 GitSnapshotCache
        cache_cls = getattr(sourceverify, "GitSnapshotCache", None)
        self.assertIsNotNone(cache_cls, "sourceverify.GitSnapshotCache is required")

        repo_a = os.path.join(self.work_dir, "repo_a")
        repo_b = os.path.join(self.work_dir, "repo_b")
        c_a1 = _git_commit_files(
            repo_a, self.home_dir, {"f1.txt": "alpha-1\n"}, "a1", init_repo=True
        )
        c_a2 = _git_commit_files(repo_a, self.home_dir, {"f2.txt": "alpha-2\n"}, "a2")
        c_a3 = _git_commit_files(repo_a, self.home_dir, {"f3.txt": "alpha-3\n"}, "a3")
        c_b1 = _git_commit_files(
            repo_b, self.home_dir, {"f1.txt": "beta-different\n"}, "b1", init_repo=True
        )

        sha_a1 = _sha256_bytes(b"alpha-1\n")
        sha_a2 = _sha256_bytes(b"alpha-2\n")
        sha_a3 = _sha256_bytes(b"alpha-3\n")
        sha_b1 = _sha256_bytes(b"beta-different\n")

        cache = cache_cls(max_entries=2)
        res_a1 = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_a1,
                "path": "f1.txt",
                "sha256": sha_a1,
            },
            None,
            repo_a,
            cache=cache,
        )
        res_a2 = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_a2,
                "path": "f2.txt",
                "sha256": sha_a2,
            },
            None,
            repo_a,
            cache=cache,
        )
        res_a3 = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_a3,
                "path": "f3.txt",
                "sha256": sha_a3,
            },
            None,
            repo_a,
            cache=cache,
        )
        self.assertEqual(res_a1["state"], "verified")
        self.assertEqual(res_a2["state"], "verified")
        self.assertEqual(res_a3["state"], "verified")

        # AC-ASSERT: RHO_S01_2 GitSnapshotCache 超過 max_entries=2 時維持 blob_count 與 commit_count 有界淘汰
        self.assertLessEqual(cache.blob_count, 2)
        self.assertLessEqual(cache.commit_count, 2)

        # AC-ASSERT: RHO_S01_2 max_entries=2 依 LRU 淘汰最早的 c_a1，保留較新的 c_a2 與 c_a3
        with mock.patch.object(
            sourceverify, "_run_git", wraps=sourceverify._run_git
        ) as lru_spy:
            hit_a2 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a2,
                    "path": "f2.txt",
                    "sha256": sha_a2,
                },
                None,
                repo_a,
                cache=cache,
            )
            hit_a3 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a3,
                    "path": "f3.txt",
                    "sha256": sha_a3,
                },
                None,
                repo_a,
                cache=cache,
            )
            self.assertEqual(hit_a2["state"], "verified")
            self.assertEqual(hit_a3["state"], "verified")
            self.assertEqual(lru_spy.call_count, 0)

            miss_a1 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a1,
                    "path": "f1.txt",
                    "sha256": sha_a1,
                },
                None,
                repo_a,
                cache=cache,
            )
            self.assertEqual(miss_a1["state"], "verified")
            self.assertGreater(lru_spy.call_count, 0)

        # AC-ASSERT: RHO_S01_2 max_total_bytes 上限淘汰最早項目並維持位元組總量有界
        byte_cache = cache_cls(max_entries=10, max_total_bytes=12)
        byte_res_1 = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_a1,
                "path": "f1.txt",
                "sha256": sha_a1,
            },
            None,
            repo_a,
            cache=byte_cache,
        )
        byte_res_2 = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_a2,
                "path": "f2.txt",
                "sha256": sha_a2,
            },
            None,
            repo_a,
            cache=byte_cache,
        )
        self.assertEqual(byte_res_1["state"], "verified")
        self.assertEqual(byte_res_2["state"], "verified")
        self.assertLessEqual(byte_cache.total_blob_bytes, 12)
        self.assertEqual(byte_cache.blob_count, 1)

        with mock.patch.object(
            sourceverify, "_run_git", wraps=sourceverify._run_git
        ) as byte_spy:
            byte_hit_2 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a2,
                    "path": "f2.txt",
                    "sha256": sha_a2,
                },
                None,
                repo_a,
                cache=byte_cache,
            )
            self.assertEqual(byte_hit_2["state"], "verified")
            self.assertEqual(byte_spy.call_count, 0)

            byte_miss_1 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a1,
                    "path": "f1.txt",
                    "sha256": sha_a1,
                },
                None,
                repo_a,
                cache=byte_cache,
            )
            self.assertEqual(byte_miss_1["state"], "verified")
            self.assertGreater(byte_spy.call_count, 0)

        # Explicit LRU read-touch recency test (distinguishes true LRU from FIFO)
        touch_cache = cache_cls(max_entries=2)
        self.assertEqual(
            sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a1,
                    "path": "f1.txt",
                    "sha256": sha_a1,
                },
                None,
                repo_a,
                cache=touch_cache,
            )["state"],
            "verified",
        )
        self.assertEqual(
            sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a2,
                    "path": "f2.txt",
                    "sha256": sha_a2,
                },
                None,
                repo_a,
                cache=touch_cache,
            )["state"],
            "verified",
        )
        # Read-touch c_a1 so c_a1 becomes MRU and c_a2 becomes LRU
        self.assertEqual(
            sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a1,
                    "path": "f1.txt",
                    "sha256": sha_a1,
                },
                None,
                repo_a,
                cache=touch_cache,
            )["state"],
            "verified",
        )
        self.assertEqual(
            sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a3,
                    "path": "f3.txt",
                    "sha256": sha_a3,
                },
                None,
                repo_a,
                cache=touch_cache,
            )["state"],
            "verified",
        )
        with mock.patch.object(
            sourceverify, "_run_git", wraps=sourceverify._run_git
        ) as touch_spy:
            touch_hit_a1 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a1,
                    "path": "f1.txt",
                    "sha256": sha_a1,
                },
                None,
                repo_a,
                cache=touch_cache,
            )
            touch_hit_a3 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a3,
                    "path": "f3.txt",
                    "sha256": sha_a3,
                },
                None,
                repo_a,
                cache=touch_cache,
            )
            self.assertEqual(touch_hit_a1["state"], "verified")
            self.assertEqual(touch_hit_a3["state"], "verified")
            self.assertEqual(touch_spy.call_count, 0)

            touch_miss_a2 = sourceverify.verify_source(
                {
                    "kind": "git_snapshot",
                    "commit": c_a2,
                    "path": "f2.txt",
                    "sha256": sha_a2,
                },
                None,
                repo_a,
                cache=touch_cache,
            )
            self.assertEqual(touch_miss_a2["state"], "verified")
            self.assertGreater(touch_spy.call_count, 0)

        # Different repo isolation: same path "f1.txt" or commit c_a3 must not cross-contaminate repo_b
        res_b1_with_a_hash = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_b1,
                "path": "f1.txt",
                "sha256": sha_a1,
            },
            None,
            repo_b,
            cache=cache,
        )
        res_b1_valid = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_b1,
                "path": "f1.txt",
                "sha256": sha_b1,
            },
            None,
            repo_b,
            cache=cache,
        )
        res_b_with_a_commit = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_a3,
                "path": "f3.txt",
                "sha256": sha_a3,
            },
            None,
            repo_b,
            cache=cache,
        )
        # AC-ASSERT: RHO_S01_2 不同儲存庫 repo_a 與 repo_b 互不混用快取
        self.assertEqual(res_b1_with_a_hash["state"], "SOURCE_HASH_MISMATCH")
        self.assertEqual(res_b1_valid["state"], "verified")
        self.assertEqual(res_b_with_a_commit["state"], "SOURCE_UNAVAILABLE")

        # Missing commit / missing path -> SOURCE_UNAVAILABLE
        missing_commit_res = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": "f" * 40,
                "path": "f1.txt",
                "sha256": sha_a1,
            },
            None,
            repo_a,
            cache=cache,
        )
        missing_path_res = sourceverify.verify_source(
            {
                "kind": "git_snapshot",
                "commit": c_a1,
                "path": "missing/file.txt",
                "sha256": sha_a1,
            },
            None,
            repo_a,
            cache=cache,
        )
        # AC-ASSERT: RHO_S01_2 缺失 commit 或缺失檔案路徑回報 SOURCE_UNAVAILABLE
        self.assertEqual(missing_commit_res["state"], "SOURCE_UNAVAILABLE")
        self.assertEqual(missing_path_res["state"], "SOURCE_UNAVAILABLE")

        # Mutable local_owner_doc & no cross-request Git cache retention
        docs_dir = os.path.join(self.work_dir, "local_docs")
        local_file = _write_text(
            os.path.join(docs_dir, "owner-note.md"), "local content v1\n"
        )
        local_sha = _sha256_bytes(b"local content v1\n")

        corpus_dir = os.path.join(self.work_dir, "corpus_local")
        _write_text(
            os.path.join(corpus_dir, "notes", "ACME-103.md"),
            f"""---
title: "本機檔無跨請求快取測試"
doc_id: "ACME-103"
document_type: "adr"
status: "approved"
owner: "acme-team"
supersedes: []
sources:
  - id: "S01"
    kind: "local_owner_doc"
    ref: "owner-note.md"
    lines: "L1"
    sha256: "{local_sha}"
    role: "confirmed-decision"
  - id: "S02"
    kind: "git_snapshot"
    repo: "acme/repo-a"
    commit: "{c_a1}"
    path: "f1.txt"
    lines: "L1"
    sha256: "{sha_a1}"
    role: "confirmed-decision"
---

## 本機來源與跨請求測試

local_mut_token 用於驗證跨請求絕不快取本機可變檔。
""",
        )
        db_path = os.path.join(self.work_dir, "local_mut.sqlite")
        indexer.build_index(db_path, [(self.acme_profile, corpus_dir)])

        q1 = service.query(
            db_path, "local_mut_token", docs_path=docs_dir, repo_path=repo_a
        )
        self.assertEqual(q1["result"], "HITS")
        q1_local = next(
            s for s in q1["hits"][0]["sources"] if s["kind"] == "local_owner_doc"
        )
        self.assertEqual(q1_local["verification"]["state"], "verified")

        _write_text(local_file, "local content modified v2\n")
        q2 = service.query(
            db_path, "local_mut_token", docs_path=docs_dir, repo_path=repo_a
        )
        q2_local = next(
            s for s in q2["hits"][0]["sources"] if s["kind"] == "local_owner_doc"
        )
        # AC-ASSERT: RHO_S01_2 修改本機 local_owner_doc 後第二次 query 立即回報 SOURCE_HASH_MISMATCH
        self.assertEqual(q2_local["verification"]["state"], "SOURCE_HASH_MISMATCH")

        with mock.patch.object(
            sourceverify, "_run_git", wraps=sourceverify._run_git
        ) as git_spy:
            service.verify(db_path, docs_path=docs_dir, repo_path=repo_a)
            service.verify(db_path, docs_path=docs_dir, repo_path=repo_a)
            total_cat, total_show = _git_op_counts(git_spy)

        # AC-ASSERT: RHO_S01_2 兩次獨立 verify 請求之間不跨請求殘留 Git 快照快取
        self.assertEqual(total_cat, 2)
        self.assertEqual(total_show, 2)


if __name__ == "__main__":
    unittest.main()
