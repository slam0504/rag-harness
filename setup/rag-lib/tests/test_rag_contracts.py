"""Unit tests for ragcore.contracts (M2)."""

from __future__ import annotations

from dataclasses import fields
import json
import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

_rag_testutil.add_libs_to_path()

from ragcore import contracts  # noqa: E402


class TestContractsModelsAndConstants(unittest.TestCase):
    def test_schema_version_and_dataclass_fields(self) -> None:
        self.assertEqual(contracts.SCHEMA_VERSION, 1)
        self.assertEqual(
            [f.name for f in fields(contracts.Document)],
            [
                "project",
                "doc_id",
                "path",
                "title",
                "document_type",
                "status",
                "owner",
                "sources",
                "supersedes",
                "fm",
            ],
        )
        self.assertEqual(
            [f.name for f in fields(contracts.Chunk)],
            ["chunk_id", "doc_id", "ord", "kind", "heading", "text", "attrs"],
        )
        self.assertEqual(
            [f.name for f in fields(contracts.RawHit)],
            [
                "score",
                "project",
                "doc_id",
                "ord",
                "chunk_id",
                "kind",
                "heading",
                "text",
                "attrs",
            ],
        )
        self.assertEqual(
            [f.name for f in fields(contracts.Hit)],
            [
                "rank",
                "score",
                "project",
                "doc_id",
                "chunk_id",
                "title",
                "path",
                "document_type",
                "status",
                "presentation",
                "snippet",
                "sources",
                "supersedes",
                "superseded_by",
                "verification_state",
            ],
        )

    def test_chunk_and_hit_validation(self) -> None:
        doc = contracts.Document(
            project="starter",
            doc_id="mod01-decisions",
            path="docs/modules/mod01/decisions.md",
            title="mod01 decisions",
            document_type="decision",
            status="draft",
            owner="maintainer",
        )
        self.assertEqual(doc.sources, [])
        self.assertEqual(doc.supersedes, [])
        self.assertEqual(doc.fm, {})

        cid = contracts.make_chunk_id("starter", "mod01-decisions", 0)
        self.assertEqual(cid, "starter:mod01-decisions#0")
        chunk = contracts.Chunk(
            chunk_id=cid,
            doc_id="mod01-decisions",
            ord=0,
            kind="fenced-entry",
            heading="## 有效",
            text="sample",
            attrs={"id": "mod01-D001"},
        )
        self.assertEqual(chunk.attrs["id"], "mod01-D001")

        with self.assertRaises(ValueError):
            contracts.make_chunk_id("starter", "mod01-decisions", -1)
        with self.assertRaises(ValueError):
            contracts.make_chunk_id("starter", "mod01-decisions", True)  # type: ignore[arg-type]
        with self.assertRaises(ValueError):
            contracts.Chunk(
                chunk_id="starter:x#0",
                doc_id="x",
                ord=0,
                kind="unknown-kind",
                heading="",
                text="",
            )
        with self.assertRaises(ValueError):
            contracts.Chunk(
                chunk_id="starter:x#-1",
                doc_id="x",
                ord=-1,
                kind="section",
                heading="",
                text="",
            )
        with self.assertRaises(ValueError):
            contracts.Hit(
                rank=1,
                score=1.0,
                project="starter",
                doc_id="d",
                chunk_id="starter:d#0",
                title="t",
                path="p",
                document_type="decision",
                status="approved",
                presentation="invalid",
                snippet="s",
            )
        with self.assertRaises(ValueError):
            contracts.Hit(
                rank=1,
                score=1.0,
                project="starter",
                doc_id="d",
                chunk_id="starter:d#0",
                title="t",
                path="p",
                document_type="decision",
                status="approved",
                presentation="active",
                snippet="s",
                verification_state="BOGUS",
            )

    def test_raw_hit_sort_key_order(self) -> None:
        h1 = contracts.RawHit(score=1.5, project="starter", doc_id="b", ord=0, chunk_id="starter:b#0")
        h2 = contracts.RawHit(score=1.5, project="acme", doc_id="z", ord=5, chunk_id="acme:z#5")
        h3 = contracts.RawHit(score=1.5, project="starter", doc_id="a", ord=2, chunk_id="starter:a#2")
        h4 = contracts.RawHit(score=1.5, project="starter", doc_id="a", ord=1, chunk_id="starter:a#1")
        h5 = contracts.RawHit(score=2.0, project="zzz", doc_id="z", ord=9, chunk_id="zzz:z#9")
        ordered = sorted([h1, h2, h3, h4, h5], key=contracts.raw_hit_sort_key)
        self.assertEqual([h.chunk_id for h in ordered], [
            "zzz:z#9",
            "acme:z#5",
            "starter:a#1",
            "starter:a#2",
            "starter:b#0",
        ])


class TestAbstractInterfaces(unittest.TestCase):
    def test_embedding_provider_abc_enforcement(self) -> None:
        with self.assertRaises(TypeError):
            contracts.EmbeddingProvider()  # type: ignore[abstract]

        class IncompleteEmbedder(contracts.EmbeddingProvider):
            name = "incomplete"
            dim = 4

        with self.assertRaises(TypeError):
            IncompleteEmbedder()  # type: ignore[abstract]

        class CompleteEmbedder(contracts.EmbeddingProvider):
            name = "complete"
            dim = 2

            def embed(self, texts: list[str]) -> list[list[float]]:
                return [[float(len(t)), 0.0] for t in texts]

        emb = CompleteEmbedder()
        self.assertEqual(emb.embed(["abc"]), [[3.0, 0.0]])

    def test_storage_backend_abc_enforcement(self) -> None:
        with self.assertRaises(TypeError):
            contracts.StorageBackend()  # type: ignore[abstract]

        class MissingClose(contracts.StorageBackend):
            supports_vectors = False

            def rebuild(self, chunks, docs, meta, vectors=None):
                return None

            def search(self, tokens, filters, limit, query_vector=None):
                return []

            def get_document(self, project, doc_id):
                return {}

            def meta(self):
                return {}

        with self.assertRaises(TypeError):
            MissingClose()  # type: ignore[abstract]

        class CompleteBackend(contracts.StorageBackend):
            supports_vectors = False

            def rebuild(self, chunks, docs, meta, vectors=None):
                return None

            def search(self, tokens, filters, limit, query_vector=None):
                return []

            def get_document(self, project, doc_id):
                return {"project": project, "doc_id": doc_id}

            def meta(self):
                return {"schema_version": contracts.SCHEMA_VERSION}

            def close(self):
                return None

        backend = CompleteBackend()
        self.assertEqual(backend.meta()["schema_version"], 1)
        self.assertEqual(backend.search(["a"], {}, 10), [])
        backend.close()


class TestErrorsAndVerification(unittest.TestCase):
    def test_error_exit_code_table_and_rag_error(self) -> None:
        self.assertEqual(contracts.EXIT_OK, 0)
        expected = {
            "SOURCE_HASH_MISMATCH": 1,
            "LINES_OUT_OF_RANGE": 1,
            "DRAFT_VIOLATION": 1,
            "INDEX_UNAVAILABLE": 2,
            "SOURCE_UNAVAILABLE": 2,
            "FTS5_UNAVAILABLE": 2,
            "CORPUS_PARSE_ERROR": 3,
            "PROFILE_VIOLATION": 3,
            "PROFILE_INVALID": 4,
            "PROFILE_UNKNOWN": 4,
            "CONFIG_ERROR": 4,
            "USAGE_ERROR": 64,
        }
        self.assertEqual(contracts.ERROR_EXIT_CODES, expected)
        for code, code_exit in expected.items():
            err = contracts.RagError(code, "line1\nline2")
            self.assertEqual(err.code, code)
            self.assertEqual(err.exit_code, code_exit)
            self.assertEqual(err.format_stderr(), f"{code}: line1 line2")
            self.assertNotIn("\n", err.format_stderr())

        with self.assertRaises(ValueError):
            contracts.exit_code_for("NOT_A_CODE")
        with self.assertRaises(ValueError):
            contracts.RagError("NOT_A_CODE", "boom")

    def test_verification_state_priority_and_aggregation(self) -> None:
        self.assertEqual(
            contracts.VERIFICATION_STATES,
            (
                "SOURCE_HASH_MISMATCH",
                "LINES_OUT_OF_RANGE",
                "SOURCE_UNAVAILABLE",
                "verified",
                "not-applicable",
            ),
        )
        self.assertEqual(contracts.aggregate_verification_state([]), "not-applicable")
        self.assertEqual(
            contracts.aggregate_verification_state(["not-applicable", "not-applicable"]),
            "not-applicable",
        )
        self.assertEqual(
            contracts.aggregate_verification_state(["not-applicable", "verified"]),
            "verified",
        )
        self.assertEqual(
            contracts.aggregate_verification_state(["verified", "SOURCE_UNAVAILABLE"]),
            "SOURCE_UNAVAILABLE",
        )
        self.assertEqual(
            contracts.aggregate_verification_state(["SOURCE_UNAVAILABLE", "LINES_OUT_OF_RANGE"]),
            "LINES_OUT_OF_RANGE",
        )
        self.assertEqual(
            contracts.aggregate_verification_state(
                ["not-applicable", "verified", "SOURCE_UNAVAILABLE", "LINES_OUT_OF_RANGE", "SOURCE_HASH_MISMATCH"]
            ),
            "SOURCE_HASH_MISMATCH",
        )
        with self.assertRaises(ValueError):
            contracts.aggregate_verification_state(["UNKNOWN"])


class TestCanonicalJson(unittest.TestCase):
    def test_canonical_json_rounding_and_determinism(self) -> None:
        a = {
            "z": [1.23456789, -1e-9, -0.0, {"b": 0.1234564, "a": "繁體中文"}],
            "a": (3.14159265, True, None, 42),
        }
        b = {
            "a": [3.14159265, True, None, 42],
            "z": [1.23456789, -1e-9, 0.0, {"a": "繁體中文", "b": 0.1234564}],
        }
        out_a = contracts.canonical_json(a)
        out_b = contracts.canonical_json(b)
        self.assertEqual(out_a, out_b)
        self.assertNotIn("-0.0", out_a)
        self.assertIn("繁體中文", out_a)
        self.assertIn("1.234568", out_a)
        self.assertIn("3.141593", out_a)
        parsed = json.loads(out_a)
        self.assertEqual(parsed["z"][1], 0.0)
        self.assertEqual(parsed["z"][3]["b"], 0.123456)
        self.assertEqual(parsed["a"][1], True)

        # Ensure indent=2 formatting matches json.dumps(..., sort_keys=True, indent=2)
        self.assertTrue(out_a.startswith("{\n  \"a\": ["))

    def test_canonical_json_supports_dataclass_and_rejects_nan(self) -> None:
        hit = contracts.Hit(
            rank=1,
            score=1.2345678,
            project="starter",
            doc_id="mod01-decisions",
            chunk_id="starter:mod01-decisions#0",
            title="t",
            path="p",
            document_type="decision",
            status="approved",
            presentation="active",
            snippet="s",
        )
        parsed = json.loads(contracts.canonical_json(hit))
        self.assertEqual(parsed["score"], 1.234568)

        with self.assertRaises(ValueError):
            contracts.canonical_json({"bad": float("nan")})
        with self.assertRaises(ValueError):
            contracts.canonical_json({"bad": float("inf")})


class TestDualLayerSupersedeMapping(unittest.TestCase):
    def test_doc_layer_approved_vs_draft_and_entry_targeting(self) -> None:
        docs = [
            contracts.Document(
                project="starter",
                doc_id="old-doc",
                path="a.md",
                title="Old",
                document_type="adr",
                status="approved",
                owner="maintainer",
                supersedes=[],
            ),
            contracts.Document(
                project="starter",
                doc_id="new-approved-doc",
                path="b.md",
                title="New",
                document_type="adr",
                status="approved",
                owner="maintainer",
                supersedes=["old-doc", "mod01-D001"],
            ),
            contracts.Document(
                project="starter",
                doc_id="draft-doc",
                path="c.md",
                title="Draft",
                document_type="adr",
                status="draft",
                owner="maintainer",
                supersedes=["untouched-doc", "mod01-D002"],
            ),
            contracts.Document(
                project="starter",
                doc_id="untouched-doc",
                path="d.md",
                title="Untouched",
                document_type="adr",
                status="approved",
                owner="maintainer",
                supersedes=[],
            ),
            # Same doc_id in another project must remain isolated.
            contracts.Document(
                project="acme-notes",
                doc_id="old-doc",
                path="acme.md",
                title="Acme Old",
                document_type="note",
                status="approved",
                owner="acme-team",
                supersedes=[],
            ),
        ]
        entries = [
            {
                "project": "starter",
                "doc_id": "mod01-decisions",
                "id": "mod01-D001",
                "status": "approved",
                "superseded_by": None,
            },
            {
                "project": "starter",
                "doc_id": "mod01-decisions",
                "id": "mod01-D002",
                "status": "approved",
                "superseded_by": None,
            },
        ]
        idx = contracts.build_supersede_index(docs, entries)

        # old-doc in starter is superseded by new-approved-doc
        st, sups, sby = contracts.resolve_chunk_supersede(
            idx, project="starter", doc_id="old-doc", doc_status="approved", doc_supersedes=[]
        )
        self.assertEqual(st, "approved")
        self.assertEqual(sups, [])
        self.assertEqual(sby, ["new-approved-doc"])
        self.assertEqual(contracts.resolve_presentation(st, sby), "superseded")

        # old-doc in acme-notes is untouched
        st_a, sups_a, sby_a = contracts.resolve_chunk_supersede(
            idx, project="acme-notes", doc_id="old-doc", doc_status="approved", doc_supersedes=[]
        )
        self.assertEqual(sby_a, [])
        self.assertEqual(contracts.resolve_presentation(st_a, sby_a), "active")

        # untouched-doc is NOT superseded by draft-doc
        st_u, _, sby_u = contracts.resolve_chunk_supersede(
            idx, project="starter", doc_id="untouched-doc", doc_status="approved"
        )
        self.assertEqual(sby_u, [])
        self.assertEqual(contracts.resolve_presentation(st_u, sby_u), "active")

        # entry mod01-D001 targeted by new-approved-doc; sibling mod01-D002 stays active
        st_r1, _, sby_r1 = contracts.resolve_chunk_supersede(
            idx,
            project="starter",
            doc_id="mod01-decisions",
            doc_status="draft",
            chunk_kind="fenced-entry",
            chunk_attrs={"id": "mod01-D001", "status": "approved", "superseded_by": None},
        )
        self.assertEqual(st_r1, "approved")
        self.assertEqual(sby_r1, ["new-approved-doc"])
        self.assertEqual(contracts.resolve_presentation(st_r1, sby_r1), "superseded")

        st_r2, _, sby_r2 = contracts.resolve_chunk_supersede(
            idx,
            project="starter",
            doc_id="mod01-decisions",
            doc_status="draft",
            chunk_kind="fenced-entry",
            chunk_attrs={"id": "mod01-D002", "status": "approved", "superseded_by": None},
        )
        self.assertEqual(st_r2, "approved")
        self.assertEqual(sby_r2, [])
        self.assertEqual(contracts.resolve_presentation(st_r2, sby_r2), "active")

    def test_entry_layer_superseded_by_and_draft_guard(self) -> None:
        docs = [
            contracts.Document(
                project="starter",
                doc_id="mod01-decisions",
                path="decisions.md",
                title="Decisions",
                document_type="decision",
                status="draft",
                owner="maintainer",
                supersedes=[],
            )
        ]
        entries = [
            {
                "project": "starter",
                "doc_id": "mod01-decisions",
                "id": "mod01-D001",
                "status": "superseded",
                "superseded_by": "mod01-D002",
            },
            {
                "project": "starter",
                "doc_id": "mod01-decisions",
                "id": "mod01-D002",
                "status": "approved",
                "superseded_by": None,
            },
            {
                "project": "starter",
                "doc_id": "mod01-decisions",
                "id": "mod01-D003",
                "status": "superseded",
                "superseded_by": "mod01-D004",
            },
            {
                "project": "starter",
                "doc_id": "mod01-decisions",
                "id": "mod01-D004",
                "status": "draft",
                "superseded_by": None,
            },
        ]
        idx = contracts.build_supersede_index(docs, entries)

        # mod01-D001 superseded by approved mod01-D002
        st1, sups1, sby1 = contracts.resolve_chunk_supersede(
            idx,
            project="starter",
            doc_id="mod01-decisions",
            doc_status="draft",
            chunk_kind="fenced-entry",
            chunk_attrs={"id": "mod01-D001", "status": "superseded", "superseded_by": "mod01-D002"},
        )
        self.assertEqual(st1, "superseded")
        self.assertEqual(sups1, [])
        self.assertEqual(sby1, ["mod01-D002"])
        self.assertEqual(contracts.resolve_presentation(st1, sby1), "superseded")

        # Approved mod01-D002 gains mod01-D001 in supersedes
        st2, sups2, sby2 = contracts.resolve_chunk_supersede(
            idx,
            project="starter",
            doc_id="mod01-decisions",
            doc_status="draft",
            chunk_kind="fenced-entry",
            chunk_attrs={"id": "mod01-D002", "status": "approved", "superseded_by": None},
        )
        self.assertEqual(st2, "approved")
        self.assertEqual(sups2, ["mod01-D001"])
        self.assertEqual(sby2, [])
        self.assertEqual(contracts.resolve_presentation(st2, sby2), "active")

        # mod01-D003 points to draft mod01-D004: draft mod01-D004 must NOT get replacement credit
        st3, _, sby3 = contracts.resolve_chunk_supersede(
            idx,
            project="starter",
            doc_id="mod01-decisions",
            doc_status="draft",
            chunk_kind="fenced-entry",
            chunk_attrs={"id": "mod01-D003", "status": "superseded", "superseded_by": "mod01-D004"},
        )
        self.assertEqual(sby3, [])
        self.assertEqual(contracts.resolve_presentation(st3, sby3), "superseded")
        _, sups4, _ = contracts.resolve_chunk_supersede(
            idx,
            project="starter",
            doc_id="mod01-decisions",
            doc_status="draft",
            chunk_kind="fenced-entry",
            chunk_attrs={"id": "mod01-D004", "status": "draft", "superseded_by": None},
        )
        self.assertEqual(sups4, [])

    def test_resolve_presentation_variants(self) -> None:
        self.assertEqual(contracts.resolve_presentation("approved"), "active")
        self.assertEqual(contracts.resolve_presentation("draft"), "draft")
        self.assertEqual(contracts.resolve_presentation("deprecated"), "deprecated")
        self.assertEqual(contracts.resolve_presentation("historical"), "historical")
        self.assertEqual(contracts.resolve_presentation("superseded"), "superseded")
        self.assertEqual(
            contracts.resolve_presentation("withdrawn", inactive_statuses=("withdrawn",)),
            "deprecated",
        )
        self.assertEqual(
            contracts.resolve_presentation("published", approved_status="published"),
            "active",
        )


if __name__ == "__main__":
    unittest.main()
