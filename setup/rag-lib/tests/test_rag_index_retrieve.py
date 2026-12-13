"""Integration and unit tests for ragcore.indexer and ragcore.retriever (M5)."""

from __future__ import annotations

import hashlib
import json
import math
import os
import shutil
import sqlite3
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import contracts, corpus, indexer, profile, retriever  # noqa: E402
from ragcore.embedding import MockEmbeddingProvider  # noqa: E402
from ragcore.storage_memory import InMemoryBackend  # noqa: E402
from ragcore.storage_sqlite import ENGINE_MARKER, SqliteFtsStorage  # noqa: E402
from ragcore.tokenize import tokenize  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
BETA_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "beta-ops.profile.json"
)
ACME_CORPUS_ROOT = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")


def _write_text(path: str, content: str) -> None:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)


def _sha256_file(path: str) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as handle:
        while True:
            chunk = handle.read(65536)
            if not chunk:
                break
            h.update(chunk)
    return h.hexdigest()


def _build_beta_corpus(root: str) -> None:
    _write_text(
        os.path.join(root, "ops-kb", "BETA-API-01.md"),
        (
            "---\n"
            "title: \"API Gateway Restart Playbook\"\n"
            "doc_id: \"BETA-API-01\"\n"
            "document_type: \"playbook\"\n"
            "status: \"published\"\n"
            "owner: \"beta-sre\"\n"
            "service: \"api-gateway\"\n"
            "supersedes: [\"BETA-API-00\"]\n"
            "sources:\n"
            "  - id: \"B01\"\n"
            "    kind: \"owner_statement\"\n"
            "    ref: \"sre-oncall-handover\"\n"
            "    role: \"runbook\"\n"
            "---\n\n"
            "## Recovery Procedure\n\n"
            "Restart api_gateway workers cleanly using shared token bluebridge.\n"
        ),
    )
    _write_text(
        os.path.join(root, "ops-kb", "BETA-API-00.md"),
        (
            "---\n"
            "title: \"Legacy API Gateway Playbook\"\n"
            "doc_id: \"BETA-API-00\"\n"
            "document_type: \"playbook\"\n"
            "status: \"published\"\n"
            "owner: \"beta-sre\"\n"
            "service: \"api-gateway\"\n"
            "supersedes: []\n"
            "---\n\n"
            "## Legacy Steps\n\n"
            "Legacy api_gateway restart instructions with shared token bluebridge.\n"
        ),
    )
    _write_text(
        os.path.join(root, "ops-kb", "BETA-DB-02.md"),
        (
            "---\n"
            "title: \"Retired Database Failover SOP\"\n"
            "doc_id: \"BETA-DB-02\"\n"
            "document_type: \"sop\"\n"
            "status: \"retired\"\n"
            "owner: \"beta-oncall\"\n"
            "service: \"postgres\"\n"
            "---\n\n"
            "## Failover\n\n"
            "Retired database procedure for shared token bluebridge.\n"
        ),
    )
    _write_text(
        os.path.join(root, "ops-kb", "BETA-INC-03.md"),
        (
            "---\n"
            "title: \"Draft Postmortem\"\n"
            "doc_id: \"BETA-INC-03\"\n"
            "document_type: \"postmortem\"\n"
            "status: \"draft\"\n"
            "owner: \"beta-oncall\"\n"
            "service: \"api-gateway\"\n"
            "supersedes: [\"BETA-API-01\"]\n"
            "---\n\n"
            "## Summary\n\n"
            "Draft incident review referencing shared token bluebridge.\n"
        ),
    )
    _write_text(
        os.path.join(root, "ops-kb", "README.md"),
        "# Beta Ops Index Without Frontmatter\n",
    )


class TestIndexBuildAndFilters(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-index-retrieve"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)
        self.beta_profile = profile.load_profile(BETA_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_multi_project_filters_and_no_hits_without_cross_contamination(self) -> None:
        acme_root = os.path.join(self.work_dir, "acme")
        shutil.copytree(ACME_CORPUS_ROOT, acme_root)
        # Add an acme doc sharing keyword "bluebridge" to verify multi-project filtering.
        _write_text(
            os.path.join(acme_root, "notes", "notes", "ACME-007-bluebridge.md"),
            (
                "---\n"
                "title: \"Acme Bluebridge Note\"\n"
                "doc_id: \"ACME-007\"\n"
                "document_type: \"note\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: []\n"
                "---\n\n"
                "## Note\n\n"
                "Acme shared token bluebridge documentation.\n"
            ),
        )
        beta_root = os.path.join(self.work_dir, "beta")
        _build_beta_corpus(beta_root)

        db_path = os.path.join(self.work_dir, "multi.sqlite")
        summary = indexer.build_index(
            db_path,
            [(self.acme_profile, acme_root), (self.beta_profile, beta_root)],
        )
        self.assertEqual(summary["projects"], ["acme-notes", "beta-ops"])
        self.assertEqual(summary["schema_version"], contracts.SCHEMA_VERSION)
        self.assertEqual(summary["doc_count"], 11)
        self.assertGreater(summary["chunk_count"], 11)
        self.assertEqual(
            summary["skipped"],
            [
                {"path": "notes/README.md", "reason": "NO_FRONTMATTER"},
                {"path": "ops-kb/README.md", "reason": "NO_FRONTMATTER"},
            ],
        )

        ro = SqliteFtsStorage(db_path, read_only=True)
        try:
            # Verify meta has no timestamps or absolute paths
            meta = ro.meta()
            self.assertEqual(ENGINE_MARKER, "rag-harness")
            self.assertEqual(meta["engine"], ENGINE_MARKER)
            self.assertEqual(meta["projects"], ["acme-notes", "beta-ops"])
            self.assertIn("beta-ops", meta["profiles_meta"])
            self.assertEqual(
                meta["profiles_meta"]["beta-ops"]["approved_status"], "published"
            )
            self.assertIn("supersede_index", meta)
            self.assertEqual(
                sorted(meta["supersede_index"].keys()), ["acme-notes", "beta-ops"]
            )
            self.assertEqual(
                meta["supersede_index"]["beta-ops"]["doc_superseded_by"],
                {"BETA-API-00": ["BETA-API-01"]},
            )
            self.assertEqual(
                meta["supersede_index"]["acme-notes"]["entry_superseded_by"]["ACME-DEC-010"],
                ["ACME-DEC-011"],
            )
            meta_json = contracts.canonical_json(meta)
            self.assertNotIn(self.work_dir, meta_json)

            # Query across both projects with default include_inactive=False:
            # ACME-007 (approved), BETA-API-01 (published), BETA-INC-03 (draft) remain;
            # BETA-API-00 (superseded by BETA-API-01) and BETA-DB-02 (retired) are excluded.
            both = retriever.retrieve(ro, "bluebridge", limit=10)
            self.assertEqual(both["result"], "HITS")
            self.assertEqual(both["index"]["projects"], ["acme-notes", "beta-ops"])
            self.assertEqual(
                {(h["project"], h["doc_id"]) for h in both["hits"]},
                {
                    ("acme-notes", "ACME-007"),
                    ("beta-ops", "BETA-API-01"),
                    ("beta-ops", "BETA-INC-03"),
                },
            )
            # BETA-API-01 has approved_status="published" -> presentation="active"
            # Draft BETA-INC-03 declaring supersedes=["BETA-API-01"] must NOT supersede BETA-API-01!
            beta_api_01 = next(
                h for h in both["hits"] if h["doc_id"] == "BETA-API-01"
            )
            self.assertEqual(beta_api_01["status"], "published")
            self.assertEqual(beta_api_01["presentation"], "active")
            self.assertEqual(beta_api_01["supersedes"], ["BETA-API-00"])
            self.assertEqual(beta_api_01["superseded_by"], [])

            # Single filter: project
            only_beta = retriever.retrieve(
                ro, "bluebridge", filters={"project": "beta-ops"}
            )
            self.assertTrue(all(h["project"] == "beta-ops" for h in only_beta["hits"]))
            self.assertEqual(
                {h["doc_id"] for h in only_beta["hits"]},
                {"BETA-API-01", "BETA-INC-03"},
            )

            # Single filter: status
            only_published = retriever.retrieve(
                ro, "bluebridge", filters={"status": "published"}
            )
            self.assertEqual(
                [(h["project"], h["doc_id"]) for h in only_published["hits"]],
                [("beta-ops", "BETA-API-01")],
            )

            # Single filter: document_type
            only_notes = retriever.retrieve(
                ro, "bluebridge", filters={"document_type": "note"}
            )
            self.assertEqual(
                [(h["project"], h["doc_id"]) for h in only_notes["hits"]],
                [("acme-notes", "ACME-007")],
            )

            # Combined filter: project + status + document_type + include_inactive=True
            retired_sop = retriever.retrieve(
                ro,
                "bluebridge",
                filters={
                    "project": "beta-ops",
                    "status": "retired",
                    "document_type": "sop",
                    "include_inactive": True,
                },
            )
            self.assertEqual(len(retired_sop["hits"]), 1)
            self.assertEqual(retired_sop["hits"][0]["doc_id"], "BETA-DB-02")
            self.assertEqual(retired_sop["hits"][0]["presentation"], "deprecated")

            # NO_HITS cases
            no_hits = retriever.retrieve(ro, "totally_nonexistent_token_xyz")
            self.assertEqual(no_hits["result"], "NO_HITS")
            self.assertEqual(no_hits["hits"], [])
            self.assertEqual(no_hits["query"]["text"], "totally_nonexistent_token_xyz")

            conflict_filter = retriever.retrieve(
                ro,
                "bluebridge",
                filters={"project": "acme-notes", "document_type": "playbook"},
            )
            self.assertEqual(conflict_filter["result"], "NO_HITS")
            self.assertEqual(conflict_filter["hits"], [])
        finally:
            ro.close()

    def test_duplicate_project_id_across_corpora_raises_config_error(self) -> None:
        root1 = os.path.join(self.work_dir, "c1")
        root2 = os.path.join(self.work_dir, "c2")
        shutil.copytree(ACME_CORPUS_ROOT, root1)
        shutil.copytree(ACME_CORPUS_ROOT, root2)
        db_path = os.path.join(self.work_dir, "dup.sqlite")

        with self.assertRaises(contracts.RagError) as ctx:
            indexer.build_index(
                db_path, [(self.acme_profile, root1), (self.acme_profile, root2)]
            )
        err = ctx.exception
        self.assertEqual(err.code, contracts.ERR_CONFIG_ERROR)
        self.assertEqual(err.exit_code, 4)
        self.assertNotIn(self.work_dir, err.format_stderr())
        self.assertFalse(os.path.exists(db_path))


class TestInactiveSupersedeAndDraftGuard(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-supersede-filter"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_include_inactive_flag_dual_layer_supersede_and_candidate_starvation(self) -> None:
        root = os.path.join(self.work_dir, "corpus")
        shutil.copytree(ACME_CORPUS_ROOT, root)

        # Add docs testing:
        # 1) approved doc ACME-010 superseded by approved ACME-011 (even though ACME-010 says approved)
        # 2) approved doc ACME-012 targeted by draft ACME-013 (must NOT become superseded)
        # 3) entry-level draft replacement must NOT take effect
        # 4) many high-scoring inactive chunks + lower-scoring active chunks (starvation check)
        _write_text(
            os.path.join(root, "notes", "adr", "ACME-010-still-marked-approved.md"),
            (
                "---\n"
                "title: \"Old Approved Targeted By Approved\"\n"
                "doc_id: \"ACME-010\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: []\n"
                "---\n\n"
                "## Rule\n\n"
                "starvation_signal starvation_signal starvation_signal starvation_signal old target.\n"
            ),
        )
        _write_text(
            os.path.join(root, "notes", "adr", "ACME-011-superseder-approved.md"),
            (
                "---\n"
                "title: \"New Approved Replacing ACME-010\"\n"
                "doc_id: \"ACME-011\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-lead\"\n"
                "supersedes: [\"ACME-010\"]\n"
                "---\n\n"
                "## Rule\n\n"
                "starvation_signal active replacement rule.\n"
            ),
        )
        _write_text(
            os.path.join(root, "notes", "adr", "ACME-012-draft-target.md"),
            (
                "---\n"
                "title: \"Active Target Of Draft Supersedes\"\n"
                "doc_id: \"ACME-012\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: []\n"
                "---\n\n"
                "## Rule\n\n"
                "starvation_signal still active despite draft claim.\n"
                "\n"
                "```decision\n"
                "id: \"ACME-DEC-020\"\n"
                "statement: \"starvation_signal approved entry pointing to draft replacement must remain active\"\n"
                "status: \"approved\"\n"
                "superseded_by: \"ACME-DEC-021\"\n"
                "sources: []\n"
                "```\n"
            ),
        )
        _write_text(
            os.path.join(root, "notes", "adr", "ACME-013-draft-claimant.md"),
            (
                "---\n"
                "title: \"Draft Doc Claiming Supersedes\"\n"
                "doc_id: \"ACME-013\"\n"
                "document_type: \"adr\"\n"
                "status: \"draft\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: [\"ACME-012\"]\n"
                "---\n\n"
                "## Proposal\n\n"
                "starvation_signal proposal only.\n"
                "\n"
                "```decision\n"
                "id: \"ACME-DEC-021\"\n"
                "statement: \"starvation_signal draft entry cannot replace ACME-DEC-020\"\n"
                "status: \"draft\"\n"
                "superseded_by: null\n"
                "sources: []\n"
                "```\n"
            ),
        )
        for idx, doc_num in enumerate(("014", "015", "016"), start=1):
            _write_text(
                os.path.join(root, "notes", "notes", f"ACME-{doc_num}-inactive.md"),
                (
                    "---\n"
                    f"title: \"Inactive High Score {idx}\"\n"
                    f"doc_id: \"ACME-{doc_num}\"\n"
                    "document_type: \"note\"\n"
                    "status: \"deprecated\"\n"
                    "owner: \"acme-team\"\n"
                    "---\n\n"
                    "## Deprecated\n\n"
                    + ("starvation_signal " * 8)
                    + "\n"
                ),
            )

        db_path = os.path.join(self.work_dir, "index.sqlite")
        indexer.build_index(db_path, [(self.acme_profile, root)])

        backend = SqliteFtsStorage(db_path, read_only=True)
        try:
            # 1) Starvation check: limit=2 with include_inactive=False must still find
            # active/draft docs even though 4 inactive chunks score higher!
            active_limited = retriever.retrieve(
                backend, "starvation_signal", filters={"include_inactive": False}, limit=2
            )
            self.assertEqual(len(active_limited["hits"]), 2)
            for hit in active_limited["hits"]:
                self.assertNotIn(hit["doc_id"], {"ACME-010", "ACME-014", "ACME-015", "ACME-016"})

            # 2) Full active check: ACME-010 (superseded by ACME-011) and ACME-014..016 excluded;
            # ACME-012 and ACME-DEC-020 remain active because ACME-013 / ACME-DEC-021 are draft!
            active_all = retriever.retrieve(
                backend, "starvation_signal", limit=20
            )
            active_ids = {h["doc_id"] for h in active_all["hits"]}
            self.assertEqual(active_ids, {"ACME-011", "ACME-012", "ACME-013"})
            dec_020 = next(
                h for h in active_all["hits"] if h["doc_id"] == "ACME-012" and "ACME-DEC-020" in h["snippet"]
            )
            self.assertEqual(dec_020["presentation"], "active")
            self.assertEqual(dec_020["superseded_by"], [])

            dec_021 = next(
                h for h in active_all["hits"] if h["doc_id"] == "ACME-013" and "ACME-DEC-021" in h["snippet"]
            )
            self.assertEqual(dec_021["presentation"], "draft")
            # ACME-013 frontmatter declares supersedes=["ACME-012"], so doc_supersedes shows
            # on the draft chunk, but entry-level reverse credit for ACME-DEC-020 is NOT granted,
            # and ACME-012/ACME-DEC-020 remain active with empty superseded_by.
            self.assertEqual(dec_021["supersedes"], ["ACME-012"])
            self.assertNotIn("ACME-DEC-020", dec_021["supersedes"])

            # 3) include_inactive=True preserves all hits with accurate presentations
            with_inactive = retriever.retrieve(
                backend,
                "starvation_signal",
                filters={"include_inactive": True},
                limit=20,
            )
            by_doc = {h["doc_id"]: h for h in with_inactive["hits"]}
            self.assertEqual(by_doc["ACME-010"]["status"], "approved")
            self.assertEqual(by_doc["ACME-010"]["presentation"], "superseded")
            self.assertEqual(by_doc["ACME-010"]["superseded_by"], ["ACME-011"])
            self.assertEqual(by_doc["ACME-014"]["presentation"], "deprecated")
            self.assertEqual(by_doc["ACME-011"]["presentation"], "active")

            # 4) Verify fixture ACME-001 (superseded) & ACME-005 (deprecated) & ACME-006 entries
            ledger_active = retriever.retrieve(backend, "測試暫存", limit=10)
            self.assertTrue(
                all("ACME-DEC-010" not in h["snippet"] for h in ledger_active["hits"])
            )
            dec_011_hits = [
                h for h in ledger_active["hits"] if "ACME-DEC-011" in h["snippet"]
            ]
            self.assertTrue(dec_011_hits)
            self.assertEqual(dec_011_hits[0]["supersedes"], ["ACME-DEC-010"])
            self.assertEqual(dec_011_hits[0]["presentation"], "active")

            ledger_all = retriever.retrieve(
                backend, "測試暫存", filters={"include_inactive": True}, limit=10
            )
            dec_010_hit = next(
                h for h in ledger_all["hits"] if "ACME-DEC-010" in h["snippet"]
            )
            self.assertEqual(dec_010_hit["status"], "superseded")
            self.assertEqual(dec_010_hit["presentation"], "superseded")
            self.assertEqual(dec_010_hit["superseded_by"], ["ACME-DEC-011"])
            self.assertEqual(
                [s["id"] for s in dec_010_hit["sources"]], ["S01"]
            )

            # ACME-005 deprecated check
            dep_excl = retriever.retrieve(backend, "記憶體快取層", limit=10)
            self.assertEqual(dep_excl["result"], "NO_HITS")
            dep_incl = retriever.retrieve(
                backend, "記憶體快取層", filters={"include_inactive": True}, limit=10
            )
            self.assertEqual(dep_incl["result"], "HITS")
            self.assertTrue(
                all(h["presentation"] == "deprecated" for h in dep_incl["hits"])
            )
        finally:
            backend.close()

    def test_cross_backend_proxy_resolves_supersede_when_new_doc_misses_query(self) -> None:
        class StrictStorageProxy(contracts.StorageBackend):
            def __init__(self, inner: contracts.StorageBackend) -> None:
                self._inner = inner
                self.supports_vectors = bool(inner.supports_vectors)

            def rebuild(self, chunks, docs, meta, vectors=None) -> None:
                self._inner.rebuild(chunks, docs, meta, vectors=vectors)

            def search(self, tokens, filters, limit, query_vector=None):
                return self._inner.search(tokens, filters, limit, query_vector=query_vector)

            def get_document(self, project: str, doc_id: str) -> dict:
                return self._inner.get_document(project, doc_id)  # type: ignore[return-value]

            def meta(self) -> dict:
                return self._inner.meta()

            def close(self) -> None:
                self._inner.close()

        starter_profile = profile.load_profile("starter")
        starter_root = os.path.join(self.work_dir, "starter-corpus")
        _write_text(
            os.path.join(starter_root, "docs", "old.md"),
            (
                "---\n"
                "title: \"Old Specification\"\n"
                "doc_id: \"old\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"maintainer\"\n"
                "sources: []\n"
                "supersedes: []\n"
                "---\n\n"
                "## Rule\n\n"
                "Only the superseded document contains needle token.\n"
            ),
        )
        _write_text(
            os.path.join(starter_root, "docs", "new.md"),
            (
                "---\n"
                "title: \"New Specification\"\n"
                "doc_id: \"new\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"maintainer\"\n"
                "sources: []\n"
                "supersedes: [\"old\"]\n"
                "---\n\n"
                "## Rule\n\n"
                "Updated specification contains replacement token only.\n"
            ),
        )

        db_path = os.path.join(self.work_dir, "proxy_sqlite.sqlite")
        mem_proxy = StrictStorageProxy(InMemoryBackend())

        indexer.build_index(
            None, [(starter_profile, starter_root)], backend_factory=lambda: mem_proxy
        )
        indexer.build_index(
            db_path,
            [(starter_profile, starter_root)],
            backend_factory=lambda path: StrictStorageProxy(SqliteFtsStorage(path)),
        )
        sqlite_ro_proxy = StrictStorageProxy(SqliteFtsStorage(db_path, read_only=True))

        try:
            for backend in (mem_proxy, sqlite_ro_proxy):
                meta = backend.meta()
                self.assertEqual(
                    meta["supersede_index"]["starter"]["doc_superseded_by"],
                    {"old": ["new"]},
                )
                self.assertEqual(
                    meta["supersede_index"]["starter"]["entry_superseded_by"],
                    {},
                )

                excluded = retriever.retrieve(backend, "needle", limit=10)
                self.assertEqual(excluded["result"], "NO_HITS")
                self.assertEqual(excluded["hits"], [])

                included = retriever.retrieve(
                    backend,
                    "needle",
                    filters={"include_inactive": True},
                    limit=10,
                )
                self.assertEqual(included["result"], "HITS")
                self.assertEqual(len(included["hits"]), 1)
                self.assertEqual(included["hits"][0]["doc_id"], "old")
                self.assertEqual(included["hits"][0]["presentation"], "superseded")
                self.assertEqual(included["hits"][0]["superseded_by"], ["new"])
        finally:
            mem_proxy.close()
            sqlite_ro_proxy.close()

        # Also verify entry-level reverse supersedes via StrictStorageProxy when
        # only the newer entry (ACME-DEC-011) matches the query ("scratch").
        acme_proxy = StrictStorageProxy(InMemoryBackend())
        indexer.build_index(
            None, [(self.acme_profile, ACME_CORPUS_ROOT)], backend_factory=lambda: acme_proxy
        )
        try:
            entry_res = retriever.retrieve(acme_proxy, "scratch", limit=10)
            self.assertEqual(entry_res["result"], "HITS")
            dec_011 = next(
                h for h in entry_res["hits"] if "ACME-DEC-011" in h["snippet"]
            )
            self.assertEqual(dec_011["presentation"], "active")
            self.assertEqual(dec_011["supersedes"], ["ACME-DEC-010"])
        finally:
            acme_proxy.close()

        # Legacy hand-built backend without meta["supersede_index"] still falls back
        # to snapshot scan cleanly.
        legacy_mem = InMemoryBackend()
        loaded_starter = corpus.load_corpus(starter_profile, starter_root)
        legacy_mem.rebuild(
            loaded_starter["chunks"],
            loaded_starter["documents"],
            {"engine": ENGINE_MARKER, "projects": ["starter"]},
        )
        self.assertNotIn("supersede_index", legacy_mem.meta())
        self.assertEqual(retriever.retrieve(legacy_mem, "needle", limit=10)["result"], "NO_HITS")
        legacy_incl = retriever.retrieve(
            legacy_mem, "needle", filters={"include_inactive": True}, limit=10
        )
        self.assertEqual(legacy_incl["hits"][0]["presentation"], "superseded")
        self.assertEqual(legacy_incl["hits"][0]["superseded_by"], ["new"])


class TestOverwriteProtectionAndConcurrency(unittest.TestCase):
    def setUp(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-overwrite-protection"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def _assert_no_temp_files(self) -> None:
        leftovers = [
            name for name in os.listdir(self.work_dir) if ".tmp." in name
        ]
        self.assertEqual(leftovers, [], f"unexpected temp files left: {leftovers}")

    def test_refuses_text_empty_and_foreign_sqlite_without_modifying_bytes(self) -> None:
        # 1) Plain text file
        txt_path = os.path.join(self.work_dir, "plain.txt")
        _write_text(txt_path, "do not overwrite my notes\n")
        before_txt = _sha256_file(txt_path)
        with self.assertRaises(contracts.RagError) as ctx1:
            indexer.build_index(txt_path, [(self.acme_profile, ACME_CORPUS_ROOT)])
        self.assertEqual(ctx1.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertEqual(ctx1.exception.exit_code, 4)
        self.assertNotIn(self.work_dir, ctx1.exception.format_stderr())
        self.assertEqual(_sha256_file(txt_path), before_txt)

        # 2) Empty 0-byte file
        empty_path = os.path.join(self.work_dir, "empty.sqlite")
        with open(empty_path, "wb") as handle:
            handle.write(b"")
        with self.assertRaises(contracts.RagError) as ctx2:
            indexer.build_index(empty_path, [(self.acme_profile, ACME_CORPUS_ROOT)])
        self.assertEqual(ctx2.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertEqual(os.path.getsize(empty_path), 0)

        # 3) Foreign SQLite DB without meta table
        foreign_path = os.path.join(self.work_dir, "foreign.sqlite")
        conn = sqlite3.connect(foreign_path)
        conn.execute("CREATE TABLE notes (id INTEGER PRIMARY KEY, body TEXT)")
        conn.execute("INSERT INTO notes(body) VALUES ('important user data')")
        conn.commit()
        conn.close()
        before_foreign = _sha256_file(foreign_path)
        with self.assertRaises(contracts.RagError) as ctx3:
            indexer.build_index(foreign_path, [(self.acme_profile, ACME_CORPUS_ROOT)])
        self.assertEqual(ctx3.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertEqual(_sha256_file(foreign_path), before_foreign)

        # 4) Foreign SQLite DB with meta table containing wrong engine value
        wrong_engine_path = os.path.join(self.work_dir, "wrong_engine.sqlite")
        conn2 = sqlite3.connect(wrong_engine_path)
        conn2.execute("CREATE TABLE meta (key TEXT PRIMARY KEY, value TEXT NOT NULL)")
        conn2.execute("INSERT INTO meta(key, value) VALUES ('engine', '\"other-rag\"')")
        conn2.commit()
        conn2.close()
        before_wrong = _sha256_file(wrong_engine_path)
        with self.assertRaises(contracts.RagError) as ctx4:
            indexer.build_index(
                wrong_engine_path, [(self.acme_profile, ACME_CORPUS_ROOT)]
            )
        self.assertEqual(ctx4.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertEqual(_sha256_file(wrong_engine_path), before_wrong)

        # 5) Directory at target path
        dir_path = os.path.join(self.work_dir, "existing_dir")
        os.makedirs(dir_path, exist_ok=True)
        with self.assertRaises(contracts.RagError) as ctx5:
            indexer.build_index(dir_path, [(self.acme_profile, ACME_CORPUS_ROOT)])
        self.assertEqual(ctx5.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertTrue(os.path.isdir(dir_path))

        self._assert_no_temp_files()

    def test_concurrent_target_swap_after_initial_check_aborts_before_replace(self) -> None:
        db_path = os.path.join(self.work_dir, "race_target.sqlite")
        # Seed with a legitimate engine DB so the initial pre-check passes.
        indexer.build_index(db_path, [(self.acme_profile, ACME_CORPUS_ROOT)])

        swapped_payload = "CONCURRENTLY SWAPPED NON-ENGINE CONTENT\n"

        class RacingStorage(SqliteFtsStorage):
            def rebuild(self, chunks, docs, meta, vectors=None):
                super().rebuild(chunks, docs, meta, vectors=vectors)
                # Simulate another process replacing db_path with a non-engine file
                # between the initial check and atomic os.replace!
                _write_text(db_path, swapped_payload)

        with self.assertRaises(contracts.RagError) as ctx:
            indexer.build_index(
                db_path,
                [(self.acme_profile, ACME_CORPUS_ROOT)],
                backend_factory=RacingStorage,
            )
        self.assertEqual(ctx.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertEqual(ctx.exception.exit_code, 4)
        self.assertNotIn(self.work_dir, ctx.exception.format_stderr())

        with open(db_path, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), swapped_payload)
        self._assert_no_temp_files()

    def test_valid_engine_db_rebuilds_and_failed_rebuild_cleans_up_temp(self) -> None:
        db_path = os.path.join(self.work_dir, "valid.sqlite")
        first = indexer.build_index(db_path, [(self.acme_profile, ACME_CORPUS_ROOT)])
        second = indexer.build_index(db_path, [(self.acme_profile, ACME_CORPUS_ROOT)])
        self.assertEqual(first, second)
        before_sha = _sha256_file(db_path)
        self._assert_no_temp_files()

        # Inject a failure during rebuild: existing valid DB and temp files must stay clean.
        class FailingStorage(SqliteFtsStorage):
            def rebuild(self, chunks, docs, meta, vectors=None):
                raise RuntimeError("simulated mid-build crash")

        with self.assertRaises(RuntimeError):
            indexer.build_index(
                db_path,
                [(self.acme_profile, ACME_CORPUS_ROOT)],
                backend_factory=FailingStorage,
            )
        self.assertEqual(_sha256_file(db_path), before_sha)
        self._assert_no_temp_files()


class _SpyEmbeddingProvider(contracts.EmbeddingProvider):
    def __init__(self, inner: contracts.EmbeddingProvider) -> None:
        self._inner = inner
        self.name = inner.name
        self.dim = inner.dim
        self.calls: list[list[str]] = []
        self.outputs: list[list[list[float]]] = []

    def embed(self, texts: list[str]) -> list[list[float]]:
        recorded_texts = list(texts)
        self.calls.append(recorded_texts)
        vectors = self._inner.embed(recorded_texts)
        self.outputs.append([list(v) for v in vectors])
        return vectors


class _SpyVectorBackend(contracts.StorageBackend):
    supports_vectors = True

    def __init__(self, inner: InMemoryBackend) -> None:
        self._inner = inner
        self.rebuild_vectors: list[list[list[float]] | None] = []
        self.search_query_vectors: list[list[float] | None] = []

    def rebuild(self, chunks, docs, meta, vectors=None) -> None:
        self.rebuild_vectors.append(
            [list(v) for v in vectors] if vectors is not None else None
        )
        self._inner.rebuild(chunks, docs, meta, vectors=vectors)

    def search(self, tokens, filters, limit, query_vector=None):
        self.search_query_vectors.append(
            list(query_vector) if query_vector is not None else None
        )
        return self._inner.search(tokens, filters, limit, query_vector=query_vector)

    def get_document(self, project: str, doc_id: str) -> dict:
        return self._inner.get_document(project, doc_id)  # type: ignore[return-value]

    def meta(self) -> dict:
        return self._inner.meta()

    def close(self) -> None:
        self._inner.close()


class _SemanticMappingEmbeddingProvider(contracts.EmbeddingProvider):
    name = "semantic-test-v1"
    dim = 4

    def embed(self, texts: list[str]) -> list[list[float]]:
        out: list[list[float]] = []
        for text in texts:
            toks = set(tokenize(text))
            vec = [0.0, 0.0, 0.0, 0.0]
            if "automobile" in toks or "car" in toks:
                vec[0] += 1.0
            if "database" in toks:
                vec[1] += 1.0
            norm = math.sqrt(sum(v * v for v in vec))
            if norm > 0.0:
                vec = [v / norm for v in vec]
            out.append(vec)
        return out


class _HybridVectorTestBackend(contracts.StorageBackend):
    supports_vectors = True

    def __init__(self) -> None:
        self._docs: dict[tuple[str, str], dict] = {}
        self._items: list[tuple[str, contracts.Chunk, list[float] | None]] = []
        self._meta: dict = {}

    def rebuild(self, chunks, docs, meta, vectors=None) -> None:
        self._docs = {
            (d.project, d.doc_id): {
                "project": d.project,
                "doc_id": d.doc_id,
                "path": d.path,
                "title": d.title,
                "document_type": d.document_type,
                "status": d.status,
                "owner": d.owner,
                "sources": list(d.sources),
                "supersedes": list(d.supersedes),
                "fm": dict(d.fm),
            }
            for d in docs
        }
        self._items = []
        for idx, chunk in enumerate(chunks):
            proj = chunk.chunk_id.partition(":")[0]
            vec = list(vectors[idx]) if vectors is not None else None
            self._items.append((proj, chunk, vec))
        self._meta = dict(meta)

    def search(self, tokens, filters, limit, query_vector=None):
        if limit <= 0:
            return []
        clean_tokens = [tok.lower() for tok in tokens if tok]
        hits: list[contracts.RawHit] = []
        for proj, chunk, vec in self._items:
            if query_vector is not None and vec is not None:
                score = sum(a * b for a, b in zip(query_vector, vec))
                if score <= 0.0:
                    continue
            elif clean_tokens:
                chunk_toks = set(tokenize(chunk.text))
                if not all(tok in chunk_toks for tok in clean_tokens):
                    continue
                score = float(len(clean_tokens))
            else:
                continue
            hits.append(
                contracts.RawHit(
                    score=float(score),
                    project=proj,
                    doc_id=chunk.doc_id,
                    ord=chunk.ord,
                    chunk_id=chunk.chunk_id,
                    kind=chunk.kind,
                    heading=chunk.heading,
                    text=chunk.text,
                    attrs=dict(chunk.attrs),
                )
            )
        hits.sort(key=contracts.raw_hit_sort_key)
        return hits[:limit]

    def get_document(self, project: str, doc_id: str) -> dict:
        return self._docs[(project, doc_id)]

    def meta(self) -> dict:
        return dict(self._meta)

    def close(self) -> None:
        return None


class TestInMemoryEndToEndWithVectors(unittest.TestCase):
    def setUp(self) -> None:
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-vectors-e2e"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_mock_embedder_and_in_memory_backend_end_to_end(self) -> None:
        embedder = _SpyEmbeddingProvider(MockEmbeddingProvider(dim=16))
        backend = _SpyVectorBackend(InMemoryBackend())
        self.assertTrue(backend.supports_vectors)

        loaded = corpus.load_corpus(self.acme_profile, ACME_CORPUS_ROOT)
        expected_chunk_texts = [
            c.text
            for c in sorted(
                loaded["chunks"], key=lambda ch: (ch.doc_id, ch.ord)
            )
        ]

        summary = indexer.build_index(
            None,
            [(self.acme_profile, ACME_CORPUS_ROOT)],
            embedder=embedder,
            backend_factory=lambda: backend,
        )
        self.assertEqual(summary["projects"], ["acme-notes"])
        self.assertEqual(summary["doc_count"], 6)
        self.assertGreater(summary["chunk_count"], 6)

        # Verify embedder.embed() was called during build_index with exact chunk texts
        # and vectors were forwarded to backend.rebuild().
        self.assertEqual(len(embedder.calls), 1)
        self.assertEqual(embedder.calls[0], expected_chunk_texts)
        self.assertEqual(len(backend.rebuild_vectors), 1)
        self.assertIsNotNone(backend.rebuild_vectors[0])
        assert backend.rebuild_vectors[0] is not None
        self.assertEqual(len(backend.rebuild_vectors[0]), summary["chunk_count"])
        self.assertEqual(backend.rebuild_vectors[0], embedder.outputs[0])

        res = retriever.retrieve(
            backend,
            "SQLite FTS5",
            filters={"project": "acme-notes"},
            limit=5,
            embedder=embedder,
        )
        self.assertEqual(len(embedder.calls), 2)
        self.assertEqual(embedder.calls[1], ["SQLite FTS5"])
        self.assertEqual(backend.search_query_vectors[0], embedder.outputs[1][0])

        self.assertEqual(res["result"], "HITS")
        self.assertEqual(res["index"]["fingerprint"], summary["fingerprint"])
        self.assertTrue(any(h["doc_id"] == "ACME-002" for h in res["hits"]))
        acme_002_hits = [h for h in res["hits"] if h["doc_id"] == "ACME-002"]
        self.assertTrue(acme_002_hits)
        acme_002_hit = acme_002_hits[0]
        self.assertEqual(acme_002_hit["presentation"], "active")
        self.assertIn("ACME-001", acme_002_hit["supersedes"])

        # Compare against embedder=None: query vector must be None and score must be strictly lower
        res_without_query_vec = retriever.retrieve(
            backend,
            "SQLite FTS5",
            filters={"project": "acme-notes"},
            limit=5,
            embedder=None,
        )
        self.assertIsNone(backend.search_query_vectors[-1])
        acme_002_no_vec = next(
            h for h in res_without_query_vec["hits"] if h["chunk_id"] == acme_002_hit["chunk_id"]
        )
        self.assertGreater(acme_002_hit["score"], acme_002_no_vec["score"])

        # Canonical JSON serialization succeeds cleanly on full result
        serialized = contracts.canonical_json(res)
        parsed = json.loads(serialized)
        self.assertEqual(parsed["result"], "HITS")

        # Include inactive returns ACME-001 / ACME-DEC-010 too
        inactive_res = retriever.retrieve(
            backend,
            "測試暫存",
            filters={"include_inactive": True},
            limit=10,
            embedder=embedder,
        )
        presentations = {h["presentation"] for h in inactive_res["hits"]}
        self.assertIn("superseded", presentations)
        self.assertIn("active", presentations)

    def test_mock_embedder_rank_flip_fails_when_embedding_disabled(self) -> None:
        corpus_root = os.path.join(self.work_dir, "rank-flip")
        _write_text(
            os.path.join(corpus_root, "notes", "ACME-101.md"),
            (
                "---\n"
                "title: \"Doc A\"\n"
                "doc_id: \"ACME-101\"\n"
                "document_type: \"note\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: []\n"
                "---\n\n"
                "## Details\n\n"
                "sharedtoken zebra mango quartz crystal velvet orbit nebula saffron.\n"
            ),
        )
        _write_text(
            os.path.join(corpus_root, "notes", "ACME-102.md"),
            (
                "---\n"
                "title: \"Doc B\"\n"
                "doc_id: \"ACME-102\"\n"
                "document_type: \"note\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "supersedes: []\n"
                "---\n\n"
                "sharedtoken\n"
            ),
        )

        embedder = MockEmbeddingProvider(dim=32)
        vec_backend = InMemoryBackend()
        novec_backend = InMemoryBackend()

        indexer.build_index(
            None,
            [(self.acme_profile, corpus_root)],
            embedder=embedder,
            backend_factory=lambda: vec_backend,
        )
        indexer.build_index(
            None,
            [(self.acme_profile, corpus_root)],
            embedder=None,
            backend_factory=lambda: novec_backend,
        )

        # With both index and query embeddings active, ACME-102 gets cos=1.0 and overtakes ACME-101.
        both_enabled = retriever.retrieve(
            vec_backend, "sharedtoken", limit=5, embedder=embedder
        )
        self.assertEqual(
            [h["doc_id"] for h in both_enabled["hits"]],
            ["ACME-102", "ACME-101"],
        )
        self.assertAlmostEqual(both_enabled["hits"][0]["score"], 2.0, places=6)
        self.assertLess(both_enabled["hits"][1]["score"], 1.8)

        # Disabling query-side embedding leaves TF tied at 1.0 -> ACME-101 wins tiebreak.
        query_disabled = retriever.retrieve(
            vec_backend, "sharedtoken", limit=5, embedder=None
        )
        self.assertEqual(
            [h["doc_id"] for h in query_disabled["hits"]],
            ["ACME-101", "ACME-102"],
        )
        self.assertEqual([h["score"] for h in query_disabled["hits"]], [1.0, 1.0])

        # Disabling index-side embedding also leaves TF tied at 1.0 -> ACME-101 wins tiebreak.
        index_disabled = retriever.retrieve(
            novec_backend, "sharedtoken", limit=5, embedder=embedder
        )
        self.assertEqual(
            [h["doc_id"] for h in index_disabled["hits"]],
            ["ACME-101", "ACME-102"],
        )
        self.assertEqual([h["score"] for h in index_disabled["hits"]], [1.0, 1.0])

    def test_vector_zero_lexical_overlap_requires_both_index_and_query_embeddings(self) -> None:
        starter_profile = profile.load_profile("starter")
        corpus_root = os.path.join(self.work_dir, "zero-overlap")
        _write_text(
            os.path.join(corpus_root, "docs", "doc-car.md"),
            (
                "---\n"
                "title: \"Car Maintenance\"\n"
                "doc_id: \"doc-car\"\n"
                "document_type: \"guide\"\n"
                "status: \"approved\"\n"
                "owner: \"maintainer\"\n"
                "sources: []\n"
                "supersedes: []\n"
                "---\n\n"
                "car maintenance handbook\n"
            ),
        )
        _write_text(
            os.path.join(corpus_root, "docs", "doc-db.md"),
            (
                "---\n"
                "title: \"Database Guide\"\n"
                "doc_id: \"doc-db\"\n"
                "document_type: \"guide\"\n"
                "status: \"approved\"\n"
                "owner: \"maintainer\"\n"
                "sources: []\n"
                "supersedes: []\n"
                "---\n\n"
                "database failover guide\n"
            ),
        )

        spy_embedder = _SpyEmbeddingProvider(_SemanticMappingEmbeddingProvider())
        vec_backend = _HybridVectorTestBackend()
        novec_backend = _HybridVectorTestBackend()

        indexer.build_index(
            None,
            [(starter_profile, corpus_root)],
            embedder=spy_embedder,
            backend_factory=lambda: vec_backend,
        )
        self.assertEqual(
            spy_embedder.calls[0],
            ["car maintenance handbook", "database failover guide"],
        )
        indexer.build_index(
            None,
            [(starter_profile, corpus_root)],
            embedder=None,
            backend_factory=lambda: novec_backend,
        )

        # Query "automobile" has zero lexical overlap with doc-car ("car maintenance handbook").
        hit_res = retriever.retrieve(
            vec_backend, "automobile", limit=5, embedder=spy_embedder
        )
        self.assertEqual(spy_embedder.calls[1], ["automobile"])
        self.assertEqual(hit_res["result"], "HITS")
        self.assertEqual([h["doc_id"] for h in hit_res["hits"]], ["doc-car"])
        self.assertAlmostEqual(hit_res["hits"][0]["score"], 1.0, places=6)

        # Disabling query-side embedding returns NO_HITS.
        no_query_vec = retriever.retrieve(
            vec_backend, "automobile", limit=5, embedder=None
        )
        self.assertEqual(no_query_vec["result"], "NO_HITS")
        self.assertEqual(no_query_vec["hits"], [])

        # Disabling index-side embedding also returns NO_HITS.
        no_index_vec = retriever.retrieve(
            novec_backend, "automobile", limit=5, embedder=spy_embedder
        )
        self.assertEqual(no_index_vec["result"], "NO_HITS")
        self.assertEqual(no_index_vec["hits"], [])

    def test_historical_presentation_and_generic_custom_backend_fallback(self) -> None:
        # Custom minimal StorageBackend (neither SqliteFtsStorage nor InMemoryBackend)
        class ProxyBackend(contracts.StorageBackend):
            supports_vectors = False

            def __init__(self, inner: InMemoryBackend) -> None:
                self._inner = inner

            def rebuild(self, chunks, docs, meta, vectors=None) -> None:
                self._inner.rebuild(chunks, docs, meta, vectors=vectors)

            def search(self, tokens, filters, limit, query_vector=None):
                return self._inner.search(tokens, filters, limit, query_vector=query_vector)

            def get_document(self, project: str, doc_id: str) -> dict:
                return self._inner.get_document(project, doc_id)  # type: ignore[return-value]

            def meta(self) -> dict:
                return self._inner.meta()

            def close(self) -> None:
                return None

        scratch = _rag_testutil.scratch_dir("test-historical-generic")
        try:
            hist_profile = dict(profile.load_profile("starter"))
            hist_profile["statuses"] = [*hist_profile["statuses"], "historical"]
            hist_profile["inactive_statuses"] = [
                *hist_profile["inactive_statuses"],
                "historical",
            ]
            _write_text(
                os.path.join(scratch, "docs", "hist-doc.md"),
                (
                    "---\n"
                    "title: \"Historical Note\"\n"
                    "doc_id: \"hist-doc\"\n"
                    "document_type: \"adr\"\n"
                    "status: \"historical\"\n"
                    "owner: \"maintainer\"\n"
                    "sources: []\n"
                    "supersedes: []\n"
                    "---\n\n"
                    "## Archive\n\n"
                    "legacy_archive_term historical content.\n"
                ),
            )
            _write_text(
                os.path.join(scratch, "docs", "active-doc.md"),
                (
                    "---\n"
                    "title: \"Active Standard\"\n"
                    "doc_id: \"active-doc\"\n"
                    "document_type: \"adr\"\n"
                    "status: \"approved\"\n"
                    "owner: \"maintainer\"\n"
                    "sources: []\n"
                    "supersedes: []\n"
                    "---\n\n"
                    "## Current\n\n"
                    "legacy_archive_term active standard.\n"
                ),
            )
            proxy = ProxyBackend(InMemoryBackend())
            indexer.build_index(
                None, [(hist_profile, scratch)], backend_factory=lambda: proxy
            )

            # Default excludes historical
            res_active = retriever.retrieve(proxy, "legacy_archive_term", limit=10)
            self.assertEqual([h["doc_id"] for h in res_active["hits"]], ["active-doc"])

            # include_inactive=True preserves historical with presentation="historical"
            res_all = retriever.retrieve(
                proxy,
                "legacy_archive_term",
                filters={"include_inactive": True},
                limit=10,
            )
            by_doc = {h["doc_id"]: h for h in res_all["hits"]}
            self.assertEqual(by_doc["hist-doc"]["presentation"], "historical")
            self.assertEqual(by_doc["active-doc"]["presentation"], "active")

            # limit <= 0 returns NO_HITS; boolean limit raises ERR_USAGE_ERROR;
            # missing db_path without backend_factory raises ERR_CONFIG_ERROR.
            self.assertEqual(retriever.retrieve(proxy, "legacy_archive_term", limit=0)["result"], "NO_HITS")
            with self.assertRaises(contracts.RagError) as lim_ctx:
                retriever.retrieve(proxy, "legacy_archive_term", limit=True)  # type: ignore[arg-type]
            self.assertEqual(lim_ctx.exception.code, contracts.ERR_USAGE_ERROR)
            with self.assertRaises(contracts.RagError) as db_ctx:
                indexer.build_index(None, [(hist_profile, scratch)])
            self.assertEqual(db_ctx.exception.code, contracts.ERR_CONFIG_ERROR)
        finally:
            if os.path.exists(scratch):
                shutil.rmtree(scratch)


if __name__ == "__main__":
    unittest.main()
