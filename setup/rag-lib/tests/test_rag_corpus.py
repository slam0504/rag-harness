"""Unit and integration tests for ragcore.chunking and ragcore.corpus (M3)."""

from __future__ import annotations

from dataclasses import asdict
import os
import re
import shutil
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import chunking, contracts, corpus, profile  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
ACME_CORPUS_ROOT = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")


class TestChunkDocument(unittest.TestCase):
    def setUp(self) -> None:
        self.doc = contracts.Document(
            project="acme-notes",
            doc_id="ACME-900",
            path="notes/sample.md",
            title="測試文件",
            document_type="note",
            status="approved",
            owner="acme-team",
        )

    def test_heading_splitting_ignores_heading_inside_fence_and_preserves_order(self) -> None:
        body = (
            "# 標題\n\n"
            "前言段落。\n\n"
            "## 第一節\n\n"
            "第一段內容。\n\n"
            "```markdown\n"
            "## 這是圍欄內的假標題\n"
            "不應觸發切段。\n"
            "```\n\n"
            "## 第二節\n\n"
            "```decision\n"
            "id: \"ACME-DEC-901\"\n"
            "status: \"approved\"\n"
            "superseded_by: null\n"
            "sources: [S01]\n"
            "scope:\n"
            "  area: \"chunking\"\n"
            "```\n\n"
            "條目補充說明。\n"
        )
        chunks = chunking.chunk_document(
            self.doc, body, max_chars=1200, fenced_entry_langs=("decision",)
        )
        self.assertEqual([c.ord for c in chunks], [0, 1, 2, 3])
        self.assertEqual(
            [c.chunk_id for c in chunks],
            [
                "acme-notes:ACME-900#0",
                "acme-notes:ACME-900#1",
                "acme-notes:ACME-900#2",
                "acme-notes:ACME-900#3",
            ],
        )
        self.assertEqual(chunks[0].kind, "section")
        self.assertEqual(chunks[0].heading, "")
        self.assertIn("前言段落", chunks[0].text)

        self.assertEqual(chunks[1].kind, "section")
        self.assertEqual(chunks[1].heading, "## 第一節")
        self.assertIn("## 這是圍欄內的假標題", chunks[1].text)

        self.assertEqual(chunks[2].kind, "fenced-entry")
        self.assertEqual(chunks[2].heading, "## 第二節")
        self.assertEqual(
            chunks[2].attrs,
            {
                "id": "ACME-DEC-901",
                "status": "approved",
                "superseded_by": None,
                "sources": ["S01"],
                "scope": {"area": "chunking"},
            },
        )

        self.assertEqual(chunks[3].kind, "section")
        self.assertEqual(chunks[3].heading, "## 第二節")
        self.assertEqual(chunks[3].text, "條目補充說明。")

    def test_oversized_fenced_block_and_single_paragraph_never_split(self) -> None:
        long_code_lines = ["echo 'line-" + str(i).zfill(3) + "'" for i in range(40)]
        long_fence = "```bash\n" + "\n\n".join(long_code_lines) + "\n```"
        self.assertGreater(len(long_fence), 200)

        long_single_para = "繁體中文長段落測試" * 30
        self.assertGreater(len(long_single_para), 200)

        body = (
            "## 段落邊界測試\n\n"
            "第一段短文。\n\n"
            "第二段短文。\n\n"
            + long_fence
            + "\n\n"
            + long_single_para
            + "\n\n"
            "結尾短文。\n"
        )
        chunks = chunking.chunk_document(self.doc, body, max_chars=80)

        fence_chunks = [c for c in chunks if "```bash" in c.text]
        self.assertEqual(len(fence_chunks), 1)
        self.assertIn(long_fence, fence_chunks[0].text)
        self.assertTrue(fence_chunks[0].text.endswith("```"))

        long_para_chunks = [c for c in chunks if long_single_para in c.text]
        self.assertEqual(len(long_para_chunks), 1)
        self.assertEqual(long_para_chunks[0].text, long_single_para)
        self.assertEqual([c.ord for c in chunks], list(range(len(chunks))))

    def test_invalid_fenced_entry_raises_corpus_parse_error_without_abs_path(self) -> None:
        bad_yaml_body = "## 壞掉的條目\n\n```decision\nbad_key: \"unterminated\n```\n"
        with self.assertRaises(contracts.RagError) as ctx1:
            chunking.chunk_document(
                self.doc, bad_yaml_body, fenced_entry_langs=("decision",)
            )
        self.assertEqual(ctx1.exception.code, contracts.ERR_CORPUS_PARSE_ERROR)
        self.assertEqual(ctx1.exception.exit_code, 3)
        self.assertNotIn(REPO_ROOT, ctx1.exception.format_stderr())
        self.assertNotIn("\n", ctx1.exception.format_stderr())

        unclosed_body = "## 未閉合\n\n```decision\nid: \"ACME-DEC-1\"\n"
        with self.assertRaises(contracts.RagError) as ctx2:
            chunking.chunk_document(
                self.doc, unclosed_body, fenced_entry_langs=("decision",)
            )
        self.assertEqual(ctx2.exception.code, contracts.ERR_CORPUS_PARSE_ERROR)
        self.assertEqual(ctx2.exception.exit_code, 3)


class TestLoadCorpusAcmeFixture(unittest.TestCase):
    def setUp(self) -> None:
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)

    def test_load_corpus_determinism_and_expected_contents(self) -> None:
        run1 = corpus.load_corpus(self.acme_profile, ACME_CORPUS_ROOT)
        run2 = corpus.load_corpus(self.acme_profile, ACME_CORPUS_ROOT)

        self.assertEqual(
            [asdict(d) for d in run1["documents"]],
            [asdict(d) for d in run2["documents"]],
        )
        self.assertEqual(
            [asdict(c) for c in run1["chunks"]],
            [asdict(c) for c in run2["chunks"]],
        )
        self.assertEqual(run1["skipped"], run2["skipped"])
        self.assertEqual(
            contracts.canonical_json(run1), contracts.canonical_json(run2)
        )

        # 7 markdown files total: 6 with frontmatter + 1 README.md skipped
        self.assertEqual(
            [d.doc_id for d in run1["documents"]],
            [
                "ACME-001",
                "ACME-002",
                "ACME-003",
                "ACME-004",
                "ACME-005",
                "ACME-006",
            ],
        )
        self.assertEqual(
            {d.status for d in run1["documents"]},
            {"approved", "draft", "superseded", "deprecated"},
        )
        self.assertEqual(
            run1["skipped"],
            [{"path": "notes/README.md", "reason": "NO_FRONTMATTER"}],
        )

        # Every path is relative POSIX (never absolute)
        for doc in run1["documents"]:
            self.assertFalse(os.path.isabs(doc.path))
            self.assertNotIn("\\", doc.path)

        # Verify per-doc sequential ord and chunk_id format
        by_doc: dict[str, list[contracts.Chunk]] = {}
        for chunk in run1["chunks"]:
            by_doc.setdefault(chunk.doc_id, []).append(chunk)
        for doc_id, doc_chunks in by_doc.items():
            self.assertEqual(
                [c.ord for c in doc_chunks], list(range(len(doc_chunks)))
            )
            self.assertEqual(
                [c.chunk_id for c in doc_chunks],
                [f"acme-notes:{doc_id}#{i}" for i in range(len(doc_chunks))],
            )

        # Verify oversized bash fenced block in ACME-003 is intact in a single chunk
        acme_003_bash = [
            c for c in by_doc["ACME-003"] if "#!/usr/bin/env bash" in c.text
        ]
        self.assertEqual(len(acme_003_bash), 1)
        self.assertGreater(
            len(acme_003_bash[0].text), self.acme_profile["chunking"]["max_chars"]
        )
        self.assertIn("completed cleanly.", acme_003_bash[0].text)
        self.assertTrue(acme_003_bash[0].text.rstrip().endswith("```"))

        # Verify fenced-entry chunks parsed attrs accurately
        fenced_entries = [
            c for c in run1["chunks"] if c.kind == contracts.CHUNK_KIND_FENCED_ENTRY
        ]
        self.assertEqual(
            [c.attrs.get("id") for c in fenced_entries],
            [
                "ACME-DEC-001",
                "ACME-DEC-002",
                "ACME-DEC-003",
                "ACME-DEC-010",
                "ACME-DEC-011",
                "ACME-DEC-012",
            ],
        )
        dec_010 = next(c for c in fenced_entries if c.attrs.get("id") == "ACME-DEC-010")
        self.assertEqual(dec_010.attrs["status"], "superseded")
        self.assertEqual(dec_010.attrs["superseded_by"], "ACME-DEC-011")
        self.assertEqual(dec_010.attrs["sources"], ["S01"])

    def test_load_corpus_starter_smoke(self) -> None:
        starter_profile = profile.load_profile("starter")
        starter_root = os.path.join(REPO_ROOT, "examples", "knowledge")
        res1 = corpus.load_corpus(starter_profile, starter_root)
        res2 = corpus.load_corpus(starter_profile, starter_root)
        self.assertEqual(
            [asdict(d) for d in res1["documents"]],
            [asdict(d) for d in res2["documents"]],
        )
        self.assertEqual(
            [asdict(c) for c in res1["chunks"]],
            [asdict(c) for c in res2["chunks"]],
        )
        self.assertEqual(res1["skipped"], res2["skipped"])
        self.assertEqual(
            [d.doc_id for d in res1["documents"]],
            ["starter-001", "starter-002", "starter-003"],
        )
        skipped_paths = {s["path"] for s in res1["skipped"]}
        self.assertNotIn("docs/README.md", skipped_paths)
        decision_entries = [
            c for c in res1["chunks"] if c.kind == contracts.CHUNK_KIND_FENCED_ENTRY
        ]
        self.assertGreater(len(decision_entries), 0)
        self.assertIn("id", decision_entries[0].attrs)


class TestLoadCorpusNegativeCases(unittest.TestCase):
    def setUp(self) -> None:
        self.acme_profile = profile.load_profile(ACME_PROFILE_PATH)
        self.scratch = _rag_testutil.scratch_dir("test-rag-corpus-neg")

    def tearDown(self) -> None:
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)

    def _write_md(self, subdir: str, rel: str, content: str) -> str:
        target = os.path.join(self.scratch, subdir, rel)
        os.makedirs(os.path.dirname(target), exist_ok=True)
        with open(target, "w", encoding="utf-8", newline="\n") as handle:
            handle.write(content)
        return os.path.join(self.scratch, subdir)

    def test_accumulates_all_profile_violations_with_deterministic_order(self) -> None:
        # Three violation groups: bad doc_id, unknown owner, plus combined violations across files.
        root = self._write_md(
            "invalid-violations",
            "notes/z_bad_doc_id.md",
            (
                "---\n"
                "title: \"錯誤文件編號\"\n"
                "doc_id: \"BAD-ID-1\"\n"
                "document_type: \"adr\"\n"
                "status: \"draft\"\n"
                "owner: \"acme-team\"\n"
                "---\n\n"
                "內容\n"
            ),
        )
        self._write_md(
            "invalid-violations",
            "notes/a_bad_owner_and_status.md",
            (
                "---\n"
                "title: \"未知擁有者\"\n"
                "doc_id: \"ACME-010\"\n"
                "document_type: \"note\"\n"
                "status: \"unknown-status\"\n"
                "owner: \"stranger\"\n"
                "---\n\n"
                "內容\n"
            ),
        )
        self._write_md(
            "invalid-violations",
            "notes/m_valid.md",
            (
                "---\n"
                "title: \"合法檔案\"\n"
                "doc_id: \"ACME-011\"\n"
                "document_type: \"note\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "---\n\n"
                "內容\n"
            ),
        )

        with self.assertRaises(contracts.RagError) as ctx1:
            corpus.load_corpus(self.acme_profile, root)
        with self.assertRaises(contracts.RagError) as ctx2:
            corpus.load_corpus(self.acme_profile, root)

        err1 = ctx1.exception
        err2 = ctx2.exception
        self.assertEqual(err1.code, contracts.ERR_PROFILE_VIOLATION)
        self.assertEqual(err1.exit_code, 3)
        self.assertEqual(err1.details, err2.details)
        self.assertEqual(err1.format_stderr(), err2.format_stderr())
        self.assertEqual(len(err1.details), 3)

        # Ordered strictly by (rel_path, violation)
        self.assertTrue(err1.details[0].startswith("notes/a_bad_owner_and_status.md:"))
        self.assertTrue(err1.details[1].startswith("notes/a_bad_owner_and_status.md:"))
        self.assertTrue(err1.details[2].startswith("notes/z_bad_doc_id.md:"))
        self.assertEqual(err1.details, sorted(err1.details))

        joined = "\n".join(err1.details)
        self.assertIn("owner", joined)
        self.assertIn("status", joined)
        self.assertIn("doc_id", joined)

        # No absolute paths anywhere
        stderr_line = err1.format_stderr()
        self.assertNotIn("\n", stderr_line)
        for forbidden in (
            self.scratch,
            REPO_ROOT,
            "/tmp/",
            "/private/",
            os.path.expanduser("~"),
        ):
            self.assertNotIn(forbidden, stderr_line)
            self.assertNotIn(forbidden, str(err1))
            for item in err1.details:
                self.assertNotIn(forbidden, item)

    def test_duplicate_doc_id_raises_corpus_parse_error_without_abs_path(self) -> None:
        root = self._write_md(
            "dup-id",
            "notes/first.md",
            (
                "---\n"
                "title: \"第一份\"\n"
                "doc_id: \"ACME-050\"\n"
                "document_type: \"note\"\n"
                "status: \"draft\"\n"
                "owner: \"acme-team\"\n"
                "---\n\n"
                "內容 A\n"
            ),
        )
        self._write_md(
            "dup-id",
            "notes/second.md",
            (
                "---\n"
                "title: \"第二份\"\n"
                "doc_id: \"ACME-050\"\n"
                "document_type: \"adr\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-lead\"\n"
                "---\n\n"
                "內容 B\n"
            ),
        )
        with self.assertRaises(contracts.RagError) as ctx:
            corpus.load_corpus(self.acme_profile, root)
        err = ctx.exception
        self.assertEqual(err.code, contracts.ERR_CORPUS_PARSE_ERROR)
        self.assertEqual(err.exit_code, 3)
        stderr_line = err.format_stderr()
        self.assertIn("ACME-050", stderr_line)
        self.assertNotIn("\n", stderr_line)
        self.assertNotIn(self.scratch, stderr_line)
        self.assertNotIn("/tmp/", stderr_line)

    def test_broken_or_unterminated_frontmatter_and_exclude_globs(self) -> None:
        root_unclosed = self._write_md(
            "unclosed-fm",
            "notes/bad.md",
            "---\ntitle: \"未閉合\"\ndoc_id: \"ACME-060\"\n",
        )
        with self.assertRaises(contracts.RagError) as ctx1:
            corpus.load_corpus(self.acme_profile, root_unclosed)
        self.assertEqual(ctx1.exception.code, contracts.ERR_CORPUS_PARSE_ERROR)
        self.assertNotIn(self.scratch, ctx1.exception.format_stderr())

        root_bad_yaml = self._write_md(
            "bad-yaml-fm",
            "notes/bad_yaml.md",
            "---\ntitle: \"壞語法\n---\n\n內文\n",
        )
        with self.assertRaises(contracts.RagError) as ctx2:
            corpus.load_corpus(self.acme_profile, root_bad_yaml)
        self.assertEqual(ctx2.exception.code, contracts.ERR_CORPUS_PARSE_ERROR)
        self.assertNotIn(self.scratch, ctx2.exception.format_stderr())

        # Excluded _*.md files must not trigger errors or appear in skipped/documents
        root_excl = self._write_md(
            "excluded-files",
            "notes/_template.md",
            "---\nbroken: [unclosed\n",
        )
        self._write_md(
            "excluded-files",
            "notes/sub/_hidden.md",
            "no frontmatter at all\n",
        )
        self._write_md(
            "excluded-files",
            "notes/ACME-070.md",
            (
                "---\n"
                "title: \"有效筆記\"\n"
                "doc_id: \"ACME-070\"\n"
                "document_type: \"note\"\n"
                "status: \"approved\"\n"
                "owner: \"acme-team\"\n"
                "---\n\n"
                "正文\n"
            ),
        )
        res = corpus.load_corpus(self.acme_profile, root_excl)
        self.assertEqual([d.doc_id for d in res["documents"]], ["ACME-070"])
        self.assertEqual(res["skipped"], [])

    def test_missing_root_raises_config_error_without_abs_path(self) -> None:
        missing_root = os.path.join(self.scratch, "nonexistent-corpus-dir")
        with self.assertRaises(contracts.RagError) as ctx:
            corpus.load_corpus(self.acme_profile, missing_root)
        self.assertEqual(ctx.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertEqual(ctx.exception.exit_code, 4)
        self.assertNotIn(self.scratch, ctx.exception.format_stderr())


class TestM3Hygiene(unittest.TestCase):
    def test_m3_deliverables_utf8_lf_no_bom_no_url_or_email(self) -> None:
        targets = [
            os.path.join(RAG_LIB_DIR, "ragcore", "chunking.py"),
            os.path.join(RAG_LIB_DIR, "ragcore", "corpus.py"),
            os.path.join(TESTS_DIR, "test_rag_corpus.py"),
        ]
        for dirpath, dirnames, filenames in os.walk(ACME_CORPUS_ROOT):
            dirnames.sort()
            for fname in sorted(filenames):
                targets.append(os.path.join(dirpath, fname))

        self.assertEqual(len(targets), 10)  # 3 python files + 7 fixture markdown files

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
