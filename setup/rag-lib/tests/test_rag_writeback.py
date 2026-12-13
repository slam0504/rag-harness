"""Unit, adversarial, CLI, static-guardrail, and hygiene tests for M9 writeback."""

from __future__ import annotations

import ast
import copy
import json
import os
import re
import shutil
import subprocess
import sys
import tempfile
from typing import Any
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import contracts, corpus, profile, writeback  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
WRITEBACK_PATH = os.path.join(RAG_LIB_DIR, "ragcore", "writeback.py")
RAG_CLI = os.path.join(RAG_LIB_DIR, "rag.py")
RAG_DRAFT_CLI = os.path.join(RAG_LIB_DIR, "rag_draft.py")
DRAFTS_FIXTURES_DIR = os.path.join(RAG_LIB_DIR, "fixtures", "drafts")
ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
ACME_CORPUS_ROOT = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme")
EXAMPLES_CORPUS_ROOT = os.path.join(REPO_ROOT, "examples", "knowledge")


def _write_text(path: str, content: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return path


def _assert_no_abs_paths(
    testcase: unittest.TestCase, text: str, extra_forbidden: tuple[str, ...] = ()
) -> None:
    home_dir = os.path.expanduser("~")
    home_parent = os.path.dirname(home_dir)
    home_markers: list[str] = []
    if os.path.isabs(home_dir):
        home_markers.append(home_dir)
    if os.path.isabs(home_parent) and len(home_parent) > 1:
        home_markers.append(home_parent + os.sep)
    for marker in (
        REPO_ROOT,
        "/tmp/",
        "/private/",
        "/var/",
        *home_markers,
        *extra_forbidden,
    ):
        if marker:
            testcase.assertNotIn(marker, text)


class TestWritebackValidationAndStaging(unittest.TestCase):
    def setUp(self) -> None:
        self.starter = profile.load_profile("starter")
        self.examples_corpus = corpus.load_corpus(self.starter, EXAMPLES_CORPUS_ROOT)
        self.acme = profile.load_profile(ACME_PROFILE_PATH)
        self.acme_corpus = corpus.load_corpus(self.acme, ACME_CORPUS_ROOT)
        self.scratch = _rag_testutil.scratch_dir(
            f"writeback-{self.id().rsplit('.', 1)[-1]}"
        )
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)
        os.makedirs(self.scratch, exist_ok=True)
        self.staging_dir = os.path.join(self.scratch, "staging")
        os.makedirs(self.staging_dir, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)

    def _stage_valid_dict(self) -> dict[str, Any]:
        return {
            "title": "測試合法草稿",
            "doc_id": "starter-valid-draft",
            "document_type": "decision",
            "status": "draft",
            "owner": "maintainer",
            "sources": [],
            "supersedes": [],
            "last_verified": "2026-10-01",
            "sensitivity": "internal",
        }

    def test_valid_draft_fixtures_and_stage_roundtrip(self) -> None:
        starter_fixture = os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md")
        acme_fixture = os.path.join(DRAFTS_FIXTURES_DIR, "valid_acme_draft.md")

        self.assertEqual(
            writeback.check_draft(
                starter_fixture,
                self.starter,
                corpus=self.examples_corpus,
                repo_root=EXAMPLES_CORPUS_ROOT,
            ),
            [],
        )
        self.assertEqual(
            writeback.check_draft(
                acme_fixture,
                self.acme,
                corpus=self.acme_corpus,
                repo_root=ACME_CORPUS_ROOT,
            ),
            [],
        )

        # Stage using dict frontmatter + embedded draft decision
        fm = self._stage_valid_dict()
        body = (
            "# 標題\n\n"
            "## 條目\n\n"
            "```decision\n"
            "id: starter-dec-910\n"
            'statement: "測試內嵌草稿條目不得含 approved_by 鍵名"\n'
            "scope:\n"
            "  area: starter\n"
            'effective_date: "2026-10-01"\n'
            "sources: [S01]\n"
            "status: draft\n"
            "superseded_by: null\n"
            "review_impact: C\n"
            "```\n"
        )
        res = writeback.stage_draft(
            self.starter,
            self.staging_dir,
            "starter-valid-draft",
            fm,
            body,
            repo_root=self.scratch,
        )
        self.assertTrue(res["staged"])
        self.assertEqual(res["doc_id"], "starter-valid-draft")
        self.assertEqual(res["status"], "draft")
        self.assertEqual(res["filename"], "starter-valid-draft.md")
        _assert_no_abs_paths(self, json.dumps(res), (self.scratch,))

        staged_file = os.path.join(self.staging_dir, "starter-valid-draft.md")
        self.assertTrue(os.path.isfile(staged_file))
        self.assertEqual(
            writeback.check_draft(
                staged_file,
                self.starter,
                staging_dir=self.staging_dir,
                repo_root=self.scratch,
            ),
            [],
        )

        # Stage using wrapped string frontmatter with trailing newline
        str_res = writeback.stage_draft(
            self.acme,
            self.staging_dir,
            "ACME-098",
            '---\ntitle: "字串前導資料"\ndoc_id: "ACME-098"\nstatus: draft\n---\n',
            "字串正文。\n",
            corpus=self.acme_corpus,
            repo_root=self.scratch,
        )
        self.assertEqual(str_res["doc_id"], "ACME-098")
        self.assertEqual(
            writeback.check_draft(
                os.path.join(self.staging_dir, "ACME-098.md"),
                self.acme,
                corpus=self.acme_corpus,
                staging_dir=self.staging_dir,
                repo_root=ACME_CORPUS_ROOT,
            ),
            [],
        )

        # Same doc_id as existing draft (ACME-004) in corpus is permitted
        acme_res = writeback.stage_draft(
            self.acme,
            self.staging_dir,
            "ACME-004",
            {
                "title": "更新草稿",
                "doc_id": "ACME-004",
                "document_type": "note",
                "status": "draft",
                "owner": "acme-team",
            },
            "草稿正文。\n",
            corpus=self.acme_corpus,
            repo_root=self.scratch,
        )
        self.assertEqual(acme_res["doc_id"], "ACME-004")

    def test_adv_01_status_approved_case_and_quote_variants_rejected_w002(self) -> None:
        fixture_approved = os.path.join(
            DRAFTS_FIXTURES_DIR, "invalid_approved_status.md"
        )
        v_fix = writeback.check_draft(fixture_approved, self.starter)
        self.assertIn("W002", {v["code"] for v in v_fix})

        for idx, raw_status in enumerate(
            ("approved", "Approved", "APPROVED", '"approved"', "Draft", "'draft'", '"draft"')
        ):
            p = _write_text(
                os.path.join(self.staging_dir, f"case-{idx}.md"),
                f'---\ntitle: "測試"\ndoc_id: "starter-case-{idx}"\nstatus: {raw_status}\n---\n\nbody\n',
            )
            violations = writeback.check_draft(
                p, self.starter, staging_dir=self.staging_dir
            )
            codes = {v["code"] for v in violations}
            self.assertIn("W002", codes, f"failed to reject status={raw_status!r}")
            for v in violations:
                _assert_no_abs_paths(self, v["message"], (self.scratch,))

            with self.assertRaises(contracts.RagError) as ctx:
                writeback.stage_draft(
                    self.starter,
                    self.staging_dir,
                    f"starter-stage-case-{idx}",
                    f'title: "測試"\nstatus: {raw_status}',
                    "body\n",
                )
            self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
            self.assertIn("W002", str(ctx.exception))

        # Embedded fenced entries with quoted draft status must also be rejected with W002
        for idx, raw_status in enumerate(('"draft"', "'draft'")):
            emb_path = _write_text(
                os.path.join(self.staging_dir, f"emb-quote-{idx}.md"),
                (
                    f'---\ntitle: "內嵌引號"\ndoc_id: "starter-emb-q-{idx}"\nstatus: draft\n---\n\n'
                    "```decision\n"
                    f"id: starter-dec-91{idx}\n"
                    f"status: {raw_status}\n"
                    "```\n"
                ),
            )
            emb_violations = writeback.check_draft(
                emb_path, self.starter, staging_dir=self.staging_dir
            )
            self.assertIn("W002", {v["code"] for v in emb_violations})

            with self.assertRaises(contracts.RagError) as emb_ctx:
                writeback.stage_draft(
                    self.starter,
                    self.staging_dir,
                    f"starter-emb-stage-q-{idx}",
                    self._stage_valid_dict() | {"doc_id": f"starter-emb-stage-q-{idx}"},
                    f"```decision\nid: starter-dec-92{idx}\nstatus: {raw_status}\n```\n",
                )
            self.assertEqual(emb_ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
            self.assertIn("W002", str(emb_ctx.exception))

        # Also verify acme profile embedded decision block rejects status: "draft"
        acme_emb_quoted = _write_text(
            os.path.join(self.staging_dir, "acme-emb-quoted.md"),
            (
                '---\ntitle: "ACME內嵌引號"\ndoc_id: "ACME-095"\n'
                'document_type: "note"\nstatus: draft\nowner: "acme-team"\n---\n\n'
                "```decision\n"
                'id: "ACME-DEC-095"\n'
                'status: "draft"\n'
                "```\n"
            ),
        )
        self.assertIn(
            "W002",
            {
                v["code"]
                for v in writeback.check_draft(
                    acme_emb_quoted,
                    self.acme,
                    corpus=self.acme_corpus,
                    staging_dir=self.staging_dir,
                    repo_root=ACME_CORPUS_ROOT,
                )
            },
        )

    def test_adv_02_status_leading_trailing_whitespace_rejected_w002(self) -> None:
        variants = (
            ("trailing-unquoted", "status: draft "),
            ("trailing-tab", "status: draft\t"),
            ("trailing-quoted", 'status: "draft" '),
            ("double-space-after-colon", "status:  draft"),
            ("space-inside-quotes-right", 'status: "draft "'),
            ("space-inside-quotes-left", 'status: " draft"'),
        )
        for label, status_line in variants:
            p = _write_text(
                os.path.join(self.staging_dir, f"ws-{label}.md"),
                f'---\ntitle: "空白測試"\ndoc_id: "starter-ws-{label}"\n{status_line}\n---\n\nbody\n',
            )
            violations = writeback.check_draft(
                p, self.starter, staging_dir=self.staging_dir
            )
            self.assertIn(
                "W002",
                {v["code"] for v in violations},
                f"whitespace variant not rejected: {label} ({status_line!r})",
            )

        with self.assertRaises(contracts.RagError) as ctx:
            writeback.stage_draft(
                self.starter,
                self.staging_dir,
                "starter-ws-dict",
                {"title": "空白", "status": "draft "},
                "body\n",
            )
        self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
        self.assertIn("W002", str(ctx.exception))

    def test_adv_03_duplicate_keys_detected_raw_line_by_line_w008(self) -> None:
        dup_fixture = os.path.join(DRAFTS_FIXTURES_DIR, "invalid_duplicate_status.md")
        v_fix = writeback.check_draft(dup_fixture, self.starter)
        codes_fix = {v["code"] for v in v_fix}
        self.assertIn("W008", codes_fix)
        self.assertIn("W002", codes_fix)

        # Duplicate exact draft status must still trigger W008 (not masked)
        dup_same = _write_text(
            os.path.join(self.staging_dir, "dup-same.md"),
            '---\ntitle: "重複"\ndoc_id: "starter-dup-same"\nstatus: draft\nstatus: draft\n---\n\nbody\n',
        )
        v_same = writeback.check_draft(dup_same, self.starter, staging_dir=self.staging_dir)
        self.assertEqual([v["code"] for v in v_same], ["W008"])

        # Duplicate nested key
        dup_nested = _write_text(
            os.path.join(self.staging_dir, "dup-nested.md"),
            (
                '---\ntitle: "巢狀重複"\ndoc_id: "starter-dup-nest"\nstatus: draft\n'
                "meta:\n  tag: a\n  tag: b\n---\n\nbody\n"
            ),
        )
        self.assertEqual(
            [v["code"] for v in writeback.check_draft(dup_nested, self.starter)],
            ["W008"],
        )

        # Multi-item list under `sources` must NOT trigger false W008
        valid_multi_src = _write_text(
            os.path.join(self.staging_dir, "multi-src.md"),
            (
                '---\ntitle: "多筆來源"\ndoc_id: "starter-multi-src"\nstatus: draft\n'
                "sources:\n"
                "  - id: S01\n"
                "    kind: owner_statement\n"
                "  - id: S02\n"
                "    kind: owner_statement\n"
                "---\n\nbody\n"
            ),
        )
        self.assertEqual(
            writeback.check_draft(valid_multi_src, self.starter, staging_dir=self.staging_dir),
            [],
        )

    def test_adv_04_forbidden_approval_keys_rejected_w003(self) -> None:
        fixture_meta = os.path.join(
            DRAFTS_FIXTURES_DIR, "invalid_approval_metadata.md"
        )
        violations = writeback.check_draft(fixture_meta, self.starter)
        w003_msgs = [v["message"] for v in violations if v["code"] == "W003"]
        self.assertEqual(len(w003_msgs), 3)
        joined = " ".join(w003_msgs)
        for key in ("approved_by", "approved_at", "approval_ref"):
            self.assertIn(key, joined)

        # Also test via stage_draft with nested approval key in dict
        fm = self._stage_valid_dict()
        fm["nested"] = {"approved_by": None}
        with self.assertRaises(contracts.RagError) as ctx:
            writeback.stage_draft(self.starter, self.staging_dir, "starter-nested-w003", fm, "body\n")
        self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
        self.assertIn("W003", str(ctx.exception))

    def test_adv_05_embedded_fenced_entry_checks_plan_audit_2(self) -> None:
        decision_fixture = os.path.join(DRAFTS_FIXTURES_DIR, "invalid_decision_approved.md")
        violations = writeback.check_draft(decision_fixture, self.starter)
        codes = {v["code"] for v in violations}
        self.assertIn("W002", codes)
        self.assertIn("W003", codes)

        # Embedded decision with trailing space on status & duplicate key & broken YAML
        tricky = _write_text(
            os.path.join(self.staging_dir, "decision-tricky.md"),
            (
                '---\ntitle: "內嵌繞過"\ndoc_id: "starter-tricky"\nstatus: draft\n---\n\n'
                "```decision\n"
                "id: starter-dec-950\n"
                "status: draft \n"
                "```\n\n"
                "```decision\n"
                "id: starter-dec-951\n"
                "id: starter-dec-952\n"
                "status: draft\n"
                "```\n\n"
                "```decision\n"
                'id: "unterminated\n'
                "status: draft\n"
                "```\n"
            ),
        )
        v_tricky = writeback.check_draft(tricky, self.starter, staging_dir=self.staging_dir)
        tricky_codes = {v["code"] for v in v_tricky}
        self.assertTrue({"W001", "W002", "W008"}.issubset(tricky_codes))

        # Non-entry fenced block (e.g. ```markdown) must NOT trigger entry checks
        non_entry = _write_text(
            os.path.join(self.staging_dir, "non-entry-example.md"),
            (
                '---\ntitle: "範例文件"\ndoc_id: "starter-example"\nstatus: draft\n---\n\n'
                "```markdown\n"
                "status: approved\n"
                "approved_by: example\n"
                "```\n"
            ),
        )
        self.assertEqual(
            writeback.check_draft(non_entry, self.starter, staging_dir=self.staging_dir),
            [],
        )

        # stage_draft must also reject embedded approved decision
        with self.assertRaises(contracts.RagError) as ctx:
            writeback.stage_draft(
                self.starter,
                self.staging_dir,
                "starter-decision-stage-reject",
                self._stage_valid_dict(),
                "```decision\nid: starter-dec-999\nstatus: approved\n```\n",
            )
        self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
        self.assertIn("W002", str(ctx.exception))

    def test_adv_06_dotdot_and_symlink_escape_rejected_w005(self) -> None:
        outside_dir = os.path.join(self.scratch, "outside")
        os.makedirs(outside_dir, exist_ok=True)
        outside_file = _write_text(
            os.path.join(outside_dir, "escaped.md"),
            '---\ntitle: "逃逸"\ndoc_id: "starter-esc"\nstatus: draft\n---\n\nbody\n',
        )

        # (a) ../ path traversal in check_draft
        dotdot_path = os.path.join(self.staging_dir, "..", "outside", "escaped.md")
        v_dotdot = writeback.check_draft(
            dotdot_path, self.starter, staging_dir=self.staging_dir
        )
        self.assertIn("W005", {v["code"] for v in v_dotdot})

        # (b) Symlink file inside staging_dir pointing outside
        link_file = os.path.join(self.staging_dir, "symlink-file.md")
        os.symlink(outside_file, link_file)
        v_link_file = writeback.check_draft(
            link_file, self.starter, staging_dir=self.staging_dir
        )
        self.assertIn("W005", {v["code"] for v in v_link_file})

        # (c) Dangling symlink pointing outside staging_dir
        dangling_link = os.path.join(self.staging_dir, "dangling-out.md")
        os.symlink(os.path.join(outside_dir, "future.md"), dangling_link)
        v_dangling = writeback.check_draft(
            dangling_link, self.starter, staging_dir=self.staging_dir
        )
        self.assertIn("W005", {v["code"] for v in v_dangling})

        # (d) Symlink directory inside staging_dir pointing outside
        link_dir = os.path.join(self.staging_dir, "linkdir")
        os.symlink(outside_dir, link_dir)
        v_link_dir = writeback.check_draft(
            os.path.join(link_dir, "escaped.md"), self.starter, staging_dir=self.staging_dir
        )
        self.assertIn("W005", {v["code"] for v in v_link_dir})

        # (e) Prefix-sibling directory (/staging_evil vs /staging)
        sibling_dir = os.path.join(self.scratch, "staging_evil")
        os.makedirs(sibling_dir, exist_ok=True)
        sibling_file = _write_text(
            os.path.join(sibling_dir, "sib.md"),
            '---\ntitle: "sib"\ndoc_id: "starter-sib"\nstatus: draft\n---\n\nbody\n',
        )
        v_sib = writeback.check_draft(
            sibling_file, self.starter, staging_dir=self.staging_dir
        )
        self.assertIn("W005", {v["code"] for v in v_sib})

        # (f) stage_draft with ../ doc_id and symlink subdir doc_id must fail W005 without writing
        for bad_doc_id in ("../outside/pwned", "linkdir/pwned"):
            with self.assertRaises(contracts.RagError) as ctx:
                writeback.stage_draft(
                    self.starter,
                    self.staging_dir,
                    bad_doc_id,
                    {"title": "逃逸", "status": "draft"},
                    "body\n",
                )
            self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
            self.assertIn("W005", str(ctx.exception))
            _assert_no_abs_paths(self, ctx.exception.format_stderr(), (self.scratch,))
        self.assertFalse(os.path.exists(os.path.join(outside_dir, "pwned.md")))

    def test_adv_07_existing_file_and_atomic_publish_never_overwritten(self) -> None:
        target_path = os.path.join(self.staging_dir, "starter-existing.md")
        original_content = "ORIGINAL CONTENT DO NOT OVERWRITE\n"
        _write_text(target_path, original_content)

        fm = self._stage_valid_dict()
        fm["doc_id"] = "starter-existing"
        with self.assertRaises(contracts.RagError) as ctx:
            writeback.stage_draft(
                self.starter, self.staging_dir, "starter-existing", fm, "NEW CONTENT\n"
            )
        self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
        _assert_no_abs_paths(self, ctx.exception.format_stderr(), (self.scratch,))
        with open(target_path, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), original_content)
        self.assertEqual(os.listdir(self.staging_dir), ["starter-existing.md"])

        # Successful atomic publish: formal target absent before os.link, complete & clean after
        ok_staging = os.path.join(self.scratch, "ok-atomic-staging")
        os.makedirs(ok_staging, exist_ok=True)
        ok_id = "starter-atomic-ok"
        ok_dest = os.path.join(ok_staging, f"{ok_id}.md")
        ok_fm = self._stage_valid_dict()
        ok_fm["doc_id"] = ok_id
        real_link = os.link
        link_observations: list[tuple[bool, bool, str]] = []

        def observing_link(src: str, dst: str) -> None:
            link_observations.append(
                (
                    os.path.exists(dst),
                    os.path.isfile(src),
                    os.path.basename(src),
                )
            )
            real_link(src, dst)

        with mock.patch("ragcore.writeback.os.link", side_effect=observing_link):
            ok_res = writeback.stage_draft(
                self.starter, ok_staging, ok_id, ok_fm, "原子發布完整內容。\n"
            )
        self.assertEqual(len(link_observations), 1)
        dest_existed_before_link, tmp_existed_before_link, tmp_base = link_observations[0]
        self.assertFalse(dest_existed_before_link)
        self.assertTrue(tmp_existed_before_link)
        self.assertTrue(tmp_base.startswith(".rag-draft-"))
        self.assertTrue(tmp_base.endswith(".tmp"))
        self.assertEqual(os.listdir(ok_staging), [f"{ok_id}.md"])
        with open(ok_dest, "rb") as handle:
            raw_bytes = handle.read()
        self.assertEqual(len(raw_bytes), ok_res["bytes"])
        self.assertIn("原子發布完整內容。", raw_bytes.decode("utf-8"))

        # Simulated write failure (OSError): target <doc_id>.md absent and temp file cleaned up
        fail_staging = os.path.join(self.scratch, "fail-atomic-staging")
        os.makedirs(fail_staging, exist_ok=True)
        fail_id = "starter-write-fail"
        fail_dest = os.path.join(fail_staging, f"{fail_id}.md")
        fail_fm = self._stage_valid_dict()
        fail_fm["doc_id"] = fail_id
        real_ntf = tempfile.NamedTemporaryFile
        created_tmps: list[str] = []

        class _FailingWriteFile:
            def __init__(self, inner: Any) -> None:
                self._inner = inner
                self.name = inner.name

            def __enter__(self) -> "_FailingWriteFile":
                self._inner.__enter__()
                created_tmps.append(self._inner.name)
                return self

            def __exit__(self, exc_type: Any, exc: Any, tb: Any) -> Any:
                return self._inner.__exit__(exc_type, exc, tb)

            def fileno(self) -> int:
                return self._inner.fileno()

            def flush(self) -> None:
                self._inner.flush()

            def write(self, data: bytes) -> int:
                self._inner.write(data[:12])
                self._inner.flush()
                raise OSError("simulated partial write failure")

        def failing_ntf(*args: Any, **kwargs: Any) -> _FailingWriteFile:
            return _FailingWriteFile(real_ntf(*args, **kwargs))

        with mock.patch(
            "ragcore.writeback.tempfile.NamedTemporaryFile", side_effect=failing_ntf
        ):
            with self.assertRaises(contracts.RagError) as fail_ctx:
                writeback.stage_draft(
                    self.starter, fail_staging, fail_id, fail_fm, "FAIL CONTENT\n"
                )
        self.assertEqual(fail_ctx.exception.code, contracts.ERR_CONFIG_ERROR)
        _assert_no_abs_paths(self, fail_ctx.exception.format_stderr(), (self.scratch,))
        self.assertTrue(created_tmps)
        self.assertFalse(os.path.exists(created_tmps[0]))
        self.assertFalse(os.path.exists(fail_dest))
        self.assertEqual(os.listdir(fail_staging), [])

        # Simulate TOCTOU race: target file appears right before os.link runs
        race_staging = os.path.join(self.scratch, "race-atomic-staging")
        os.makedirs(race_staging, exist_ok=True)
        race_id = "starter-toctou-race"
        race_path = os.path.join(race_staging, f"{race_id}.md")
        race_fm = self._stage_valid_dict()
        race_fm["doc_id"] = race_id
        seen_links: list[tuple[str, str]] = []

        def racing_link(src: str, dst: str) -> None:
            seen_links.append((src, dst))
            if os.path.realpath(dst) == os.path.realpath(race_path) and not os.path.exists(dst):
                _write_text(race_path, "RACED ORIGINAL\n")
            real_link(src, dst)

        with mock.patch("ragcore.writeback.os.link", side_effect=racing_link):
            with self.assertRaises(contracts.RagError) as race_ctx:
                writeback.stage_draft(
                    self.starter, race_staging, race_id, race_fm, "ATTACKER\n"
                )
        self.assertEqual(race_ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
        self.assertEqual(len(seen_links), 1)
        with open(race_path, "r", encoding="utf-8") as handle:
            self.assertEqual(handle.read(), "RACED ORIGINAL\n")
        self.assertEqual(os.listdir(race_staging), [f"{race_id}.md"])

    def test_adv_08_doc_id_collision_with_non_draft_corpus_w004(self) -> None:
        # ACME-002 is approved, ACME-001 is superseded, ACME-005 is deprecated
        for colliding_id in ("ACME-002", "ACME-001", "ACME-005"):
            draft_path = _write_text(
                os.path.join(self.staging_dir, f"collide-{colliding_id}.md"),
                (
                    f'---\ntitle: "衝突"\ndoc_id: "{colliding_id}"\n'
                    'document_type: "note"\nstatus: draft\nowner: "acme-team"\n---\n\nbody\n'
                ),
            )
            violations = writeback.check_draft(
                draft_path,
                self.acme,
                corpus=self.acme_corpus,
                staging_dir=self.staging_dir,
                repo_root=ACME_CORPUS_ROOT,
            )
            codes = {v["code"] for v in violations}
            self.assertIn("W004", codes)
            self.assertNotIn("W002", codes)

            with self.assertRaises(contracts.RagError) as ctx:
                writeback.stage_draft(
                    self.acme,
                    self.staging_dir,
                    colliding_id,
                    {
                        "title": "衝突",
                        "doc_id": colliding_id,
                        "document_type": "note",
                        "status": "draft",
                        "owner": "acme-team",
                    },
                    "body\n",
                    corpus=self.acme_corpus,
                    repo_root=ACME_CORPUS_ROOT,
                )
            self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
            self.assertIn("W004", str(ctx.exception))

        # Also verify W004 collision against non-draft docs in examples/knowledge
        non_draft_examples = [
            doc.doc_id
            for doc in self.examples_corpus["documents"]
            if doc.status != "draft"
        ]
        self.assertTrue(non_draft_examples)
        example_id = non_draft_examples[0]
        ex_draft_path = _write_text(
            os.path.join(self.staging_dir, f"collide-{example_id}.md"),
            (
                f'---\ntitle: "範例語料衝突"\ndoc_id: "{example_id}"\n'
                'document_type: "decision"\nstatus: draft\nowner: "maintainer"\n---\n\nbody\n'
            ),
        )
        ex_violations = writeback.check_draft(
            ex_draft_path,
            self.starter,
            corpus=self.examples_corpus,
            staging_dir=self.staging_dir,
            repo_root=EXAMPLES_CORPUS_ROOT,
        )
        self.assertIn("W004", {v["code"] for v in ex_violations})

    def test_adv_09_target_inside_knowledge_roots_rejected_w006(self) -> None:
        synth_repo = os.path.join(self.scratch, "synth-repo")
        synth_docs = os.path.join(synth_repo, "docs", "decisions")
        os.makedirs(synth_docs, exist_ok=True)
        in_kb = _write_text(
            os.path.join(synth_docs, "bad-draft.md"),
            '---\ntitle: "落在知識庫"\ndoc_id: "starter-kb"\nstatus: draft\n---\n\nbody\n',
        )
        violations = writeback.check_draft(
            in_kb, self.starter, repo_root=synth_repo
        )
        self.assertIn("W006", {v["code"] for v in violations})

        # Also check real examples/knowledge/docs path without writing anything there
        real_kb_candidate = os.path.join(
            EXAMPLES_CORPUS_ROOT, "docs", "never-created.md"
        )
        v_real = writeback.check_draft(
            real_kb_candidate, self.starter, repo_root=EXAMPLES_CORPUS_ROOT
        )
        self.assertEqual([v["code"] for v in v_real], ["W006"])

        # stage_draft into docs/ must fail with W006 before touching disk
        with self.assertRaises(contracts.RagError) as ctx:
            writeback.stage_draft(
                self.starter,
                os.path.join(synth_repo, "docs"),
                "starter-direct-kb",
                self._stage_valid_dict() | {"doc_id": "starter-direct-kb"},
                "body\n",
                repo_root=synth_repo,
            )
        self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
        self.assertIn("W006", str(ctx.exception))
        self.assertFalse(
            os.path.exists(os.path.join(synth_repo, "docs", "starter-direct-kb.md"))
        )

    def test_adv_09b_preloaded_corpus_requires_root_and_enforces_w006(self) -> None:
        acme_prof = profile.load_profile(ACME_PROFILE_PATH)
        preloaded_corpus = corpus.load_corpus(acme_prof, ACME_CORPUS_ROOT)
        acme_notes_dir = os.path.join(ACME_CORPUS_ROOT, "notes")
        existing_in_notes = os.path.join(
            acme_notes_dir, "notes", "ACME-004-cjk-tokenizer.md"
        )
        candidate_in_notes = os.path.join(acme_notes_dir, "ACME-999.md")
        valid_acme_fm = {
            "title": "知識目錄隔離測試",
            "doc_id": "ACME-999",
            "document_type": "note",
            "status": "draft",
            "owner": "acme-team",
        }
        valid_body = "不得寫入知識目錄。\n"

        # (a) Preloaded corpus without root & without repo_root must fail loud with CONFIG_ERROR
        for target_path in (existing_in_notes, candidate_in_notes):
            with self.assertRaises(contracts.RagError) as check_ctx:
                writeback.check_draft(target_path, acme_prof, preloaded_corpus)
            self.assertEqual(check_ctx.exception.code, contracts.ERR_CONFIG_ERROR)
            self.assertIn("repo_root", str(check_ctx.exception))
            _assert_no_abs_paths(
                self,
                check_ctx.exception.format_stderr(),
                (ACME_CORPUS_ROOT, self.scratch),
            )

        # Also reject list/tuple/empty-root preloaded corpus when repo_root is None
        for bad_preloaded in (
            list(preloaded_corpus["documents"]),
            tuple(preloaded_corpus["documents"]),
            {**preloaded_corpus, "root": ""},
            {**preloaded_corpus, "root": "   "},
        ):
            with self.assertRaises(contracts.RagError) as variant_ctx:
                writeback.check_draft(existing_in_notes, acme_prof, bad_preloaded)
            self.assertEqual(variant_ctx.exception.code, contracts.ERR_CONFIG_ERROR)

        # (b) stage_draft with preloaded corpus & no repo_root fails before any FS call
        with (
            mock.patch("ragcore.writeback.os.makedirs") as mock_makedirs,
            mock.patch("ragcore.writeback.tempfile.NamedTemporaryFile") as mock_ntf,
            mock.patch("ragcore.writeback.os.link") as mock_link,
        ):
            with self.assertRaises(contracts.RagError) as stage_ctx:
                writeback.stage_draft(
                    acme_prof,
                    acme_notes_dir,
                    "ACME-999",
                    valid_acme_fm,
                    valid_body,
                    corpus=preloaded_corpus,
                )
        mock_makedirs.assert_not_called()
        mock_ntf.assert_not_called()
        mock_link.assert_not_called()
        self.assertEqual(stage_ctx.exception.code, contracts.ERR_CONFIG_ERROR)
        self.assertIn("repo_root", str(stage_ctx.exception))
        _assert_no_abs_paths(
            self, stage_ctx.exception.format_stderr(), (ACME_CORPUS_ROOT, self.scratch)
        )
        self.assertFalse(os.path.exists(candidate_in_notes))

        # (c) Both corpus=preloaded_corpus+repo_root and corpus=root report W006
        v_preloaded_with_root = writeback.check_draft(
            existing_in_notes,
            acme_prof,
            preloaded_corpus,
            repo_root=ACME_CORPUS_ROOT,
        )
        self.assertIn("W006", {v["code"] for v in v_preloaded_with_root})

        v_path_corpus = writeback.check_draft(
            existing_in_notes, acme_prof, ACME_CORPUS_ROOT
        )
        self.assertIn("W006", {v["code"] for v in v_path_corpus})

        self.assertEqual(
            [
                v["code"]
                for v in writeback.check_draft(
                    candidate_in_notes,
                    acme_prof,
                    preloaded_corpus,
                    repo_root=ACME_CORPUS_ROOT,
                )
            ],
            ["W006"],
        )
        self.assertEqual(
            [
                v["code"]
                for v in writeback.check_draft(
                    candidate_in_notes, acme_prof, ACME_CORPUS_ROOT
                )
            ],
            ["W006"],
        )

        # stage_draft with preloaded_corpus + repo_root or corpus=root rejects W006 before disk writes
        for label, call_kwargs in (
            ("preloaded_with_repo_root", {"corpus": preloaded_corpus, "repo_root": ACME_CORPUS_ROOT}),
            ("path_corpus", {"corpus": ACME_CORPUS_ROOT}),
            ("dict_with_root", {"corpus": {**preloaded_corpus, "root": ACME_CORPUS_ROOT}}),
        ):
            with (
                mock.patch("ragcore.writeback.os.makedirs") as mock_makedirs_w006,
                mock.patch("ragcore.writeback.tempfile.NamedTemporaryFile") as mock_ntf_w006,
                mock.patch("ragcore.writeback.os.link") as mock_link_w006,
            ):
                with self.assertRaises(contracts.RagError, msg=label) as w006_ctx:
                    writeback.stage_draft(
                        acme_prof,
                        acme_notes_dir,
                        "ACME-999",
                        valid_acme_fm,
                        valid_body,
                        **call_kwargs,
                    )
            mock_makedirs_w006.assert_not_called()
            mock_ntf_w006.assert_not_called()
            mock_link_w006.assert_not_called()
            self.assertEqual(w006_ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
            self.assertIn("W006", str(w006_ctx.exception))
            _assert_no_abs_paths(
                self, w006_ctx.exception.format_stderr(), (ACME_CORPUS_ROOT, self.scratch)
            )
            self.assertFalse(os.path.exists(candidate_in_notes))

        # Preloaded dict containing non-empty "root" enables W006 check without repo_root
        corpus_with_root = {**preloaded_corpus, "root": ACME_CORPUS_ROOT}
        self.assertIn(
            "W006",
            {
                v["code"]
                for v in writeback.check_draft(
                    existing_in_notes, acme_prof, corpus_with_root
                )
            },
        )
        self.assertEqual(
            writeback.check_draft(
                os.path.join(DRAFTS_FIXTURES_DIR, "valid_acme_draft.md"),
                acme_prof,
                corpus_with_root,
            ),
            [],
        )

    def test_adv_10_deny_patterns_url_and_email_rejected_w007(self) -> None:
        bad_url = "ht" + "tp://example.invalid/doc"
        bad_email = "leak" + "@example.invalid"

        url_file = _write_text(
            os.path.join(self.staging_dir, "has-url.md"),
            f'---\ntitle: "含網址"\ndoc_id: "starter-url"\nstatus: draft\n---\n\n參考 {bad_url}\n',
        )
        v_url = writeback.check_draft(
            url_file, self.starter, staging_dir=self.staging_dir
        )
        self.assertIn("W007", {v["code"] for v in v_url})

        email_file = _write_text(
            os.path.join(self.staging_dir, "has-email.md"),
            f'---\ntitle: "含信箱"\ndoc_id: "starter-mail"\nstatus: draft\n---\n\n聯絡 {bad_email}\n',
        )
        v_email = writeback.check_draft(
            email_file, self.starter, staging_dir=self.staging_dir
        )
        self.assertIn("W007", {v["code"] for v in v_email})

        # Profile without explicit deny_patterns must still block default URL & email
        no_deny_prof = copy.deepcopy(self.acme)
        no_deny_prof.pop("deny_patterns", None)
        self.assertIn(
            "W007",
            {
                v["code"]
                for v in writeback.check_draft(
                    url_file, no_deny_prof, staging_dir=self.staging_dir
                )
            },
        )
        with self.assertRaises(contracts.RagError) as ctx:
            writeback.stage_draft(
                no_deny_prof,
                self.staging_dir,
                "ACME-777",
                {
                    "title": "含信箱",
                    "doc_id": "ACME-777",
                    "document_type": "note",
                    "status": "draft",
                    "owner": "acme-team",
                },
                f"mail {bad_email}\n",
            )
        self.assertEqual(ctx.exception.code, contracts.ERR_DRAFT_VIOLATION)
        self.assertIn("W007", str(ctx.exception))

    def test_w001_missing_unterminated_and_accumulates_all_violations(self) -> None:
        bad_fm = os.path.join(DRAFTS_FIXTURES_DIR, "invalid_bad_frontmatter.md")
        self.assertIn("W001", {v["code"] for v in writeback.check_draft(bad_fm, self.starter)})

        no_fm = _write_text(
            os.path.join(self.staging_dir, "no-fm.md"),
            "# 沒有 frontmatter\n",
        )
        self.assertIn("W001", {v["code"] for v in writeback.check_draft(no_fm, self.starter)})

        # Combine W001..W008 in one adversarial file to verify full accumulation
        synth_repo = os.path.join(self.scratch, "combo-repo")
        kb_dir = os.path.join(synth_repo, "notes")
        os.makedirs(kb_dir, exist_ok=True)
        bad_url = "ht" + "tps://example.invalid/combo"
        combo_path = _write_text(
            os.path.join(kb_dir, "combo.md"),
            (
                "---\n"
                'doc_id: "ACME-002"\n'
                "status: approved\n"
                "status: draft\n"
                "approved_by: null\n"
                'bad_quote: "unterminated\n'
                "---\n\n"
                f"連結 {bad_url}\n"
            ),
        )
        combo_violations = writeback.check_draft(
            combo_path,
            self.acme,
            corpus=self.acme_corpus,
            staging_dir=self.staging_dir,
            repo_root=synth_repo,
        )
        combo_codes = {v["code"] for v in combo_violations}
        self.assertEqual(
            combo_codes,
            {"W001", "W002", "W003", "W004", "W005", "W006", "W007", "W008"},
        )
        for v in combo_violations:
            _assert_no_abs_paths(self, v["message"], (self.scratch, synth_repo))

    def test_adv_11_renamed_draft_status_profile_rejected(self) -> None:
        renamed_prof = copy.deepcopy(self.starter)
        renamed_prof["draft_status"] = "approved"
        renamed_prof["approved_status"] = "reviewed"
        renamed_prof["statuses"] = list(renamed_prof["statuses"]) + ["reviewed"]
        # Profile is schema-valid under generic profile rules, yet writeback must reject it
        self.assertEqual(profile.validate_profile(renamed_prof), [])

        fixture_approved = os.path.join(
            DRAFTS_FIXTURES_DIR, "invalid_approved_status.md"
        )
        with self.assertRaises(contracts.RagError) as check_ctx:
            writeback.check_draft(fixture_approved, renamed_prof)
        self.assertEqual(check_ctx.exception.code, contracts.ERR_PROFILE_VIOLATION)
        _assert_no_abs_paths(self, check_ctx.exception.format_stderr(), (self.scratch,))

        fixture_valid = os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md")
        with self.assertRaises(contracts.RagError) as valid_check_ctx:
            writeback.check_draft(fixture_valid, renamed_prof)
        self.assertEqual(valid_check_ctx.exception.code, contracts.ERR_PROFILE_VIOLATION)

        # CLI check and stage with renamed profile JSON must both fail non-zero
        renamed_prof_path = _write_text(
            os.path.join(self.scratch, "renamed.profile.json"),
            json.dumps(renamed_prof, ensure_ascii=False, indent=2) + "\n",
        )
        cli_check = subprocess.run(
            [
                sys.executable,
                RAG_DRAFT_CLI,
                "check",
                "--profile",
                renamed_prof_path,
                "--file",
                fixture_approved,
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(cli_check.returncode, 0)
        self.assertTrue(cli_check.stderr.startswith("PROFILE_VIOLATION:"))
        _assert_no_abs_paths(self, cli_check.stderr, (self.scratch,))

        cli_stage = subprocess.run(
            [
                sys.executable,
                RAG_DRAFT_CLI,
                "stage",
                "--profile",
                renamed_prof_path,
                "--staging-dir",
                os.path.join(self.scratch, "renamed-cli-staging"),
                "--doc-id",
                "starter-draft-bad-approved",
                "--input",
                fixture_approved,
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertNotEqual(cli_stage.returncode, 0)
        self.assertTrue(cli_stage.stderr.startswith("PROFILE_VIOLATION:"))
        _assert_no_abs_paths(self, cli_stage.stderr, (self.scratch,))
        self.assertFalse(
            os.path.exists(os.path.join(self.scratch, "renamed-cli-staging"))
        )

        renamed_staging = os.path.join(self.scratch, "renamed-staging")
        os.makedirs(renamed_staging, exist_ok=True)
        with open(fixture_approved, "r", encoding="utf-8") as handle:
            raw_approved = handle.read()
        fm_part = raw_approved.split("---", 2)[1]
        body_part = raw_approved.split("---", 2)[2]
        with self.assertRaises(contracts.RagError) as stage_ctx:
            writeback.stage_draft(
                renamed_prof,
                renamed_staging,
                "starter-draft-bad-approved",
                fm_part,
                body_part,
            )
        self.assertEqual(stage_ctx.exception.code, contracts.ERR_PROFILE_VIOLATION)
        _assert_no_abs_paths(self, stage_ctx.exception.format_stderr(), (self.scratch,))
        self.assertEqual(os.listdir(renamed_staging), [])

        # Also reject a valid profile omitting literal "draft" from statuses
        wip_prof = copy.deepcopy(self.starter)
        wip_prof["draft_status"] = "wip"
        wip_prof["statuses"] = ["wip", "approved", "superseded", "deprecated"]
        self.assertEqual(profile.validate_profile(wip_prof), [])
        with self.assertRaises(contracts.RagError) as wip_check_ctx:
            writeback.check_draft(fixture_approved, wip_prof)
        self.assertEqual(wip_check_ctx.exception.code, contracts.ERR_PROFILE_VIOLATION)
        with self.assertRaises(contracts.RagError) as wip_stage_ctx:
            writeback.stage_draft(
                wip_prof,
                renamed_staging,
                "starter-wip-bypass",
                'title: "wip"\nstatus: wip',
                "body\n",
            )
        self.assertEqual(wip_stage_ctx.exception.code, contracts.ERR_PROFILE_VIOLATION)
        self.assertEqual(os.listdir(renamed_staging), [])


class TestWritebackStaticGuardrails(unittest.TestCase):
    def test_writeback_source_forbids_delete_move_replace_and_uses_atomic_temp_link(self) -> None:
        with open(WRITEBACK_PATH, "r", encoding="utf-8") as handle:
            src = handle.read()

        forbidden_substrings = (
            "os.remove",
            "os.unlink",
            "shutil.rmtree",
            "os.replace",
            "shutil.move",
            "os.rename",
            "shutil",
        )
        for token in forbidden_substrings:
            self.assertNotIn(token, src, f"forbidden API '{token}' found in writeback.py")

        self.assertIn('_REQUIRED_DRAFT_STATUS: str = "draft"', src)
        self.assertIn('_EXACT_DRAFT_STATUS_LINE: str = "status: draft"', src)

        tree = ast.parse(src, filename=WRITEBACK_PATH)
        forbidden_attr_names = {
            "remove",
            "unlink",
            "rmtree",
            "replace",
            "move",
            "rename",
        }
        ntf_calls: list[ast.Call] = []
        fsync_calls: list[ast.Call] = []
        link_calls: list[ast.Call] = []

        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    self.assertNotEqual(alias.name, "shutil")
            elif isinstance(node, ast.ImportFrom):
                self.assertNotEqual(node.module, "shutil")
                for alias in node.names:
                    self.assertNotIn(alias.name, forbidden_attr_names)
            elif isinstance(node, ast.Call):
                func = node.func
                if isinstance(func, ast.Attribute) and func.attr in forbidden_attr_names:
                    # str.replace is only allowed for LF normalization on strings, never os.replace
                    if not (
                        func.attr == "replace"
                        and isinstance(func.value, ast.Name)
                        and func.value.id == "os"
                    ):
                        if func.attr != "replace":
                            self.fail(f"forbidden attribute call .{func.attr}() in writeback.py")
                    else:
                        self.fail("os.replace() forbidden in writeback.py")
                if (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "os"
                    and func.attr == "open"
                ):
                    self.fail("direct os.open() forbidden in writeback.py; use NamedTemporaryFile + os.link")
                if (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "tempfile"
                    and func.attr == "NamedTemporaryFile"
                ):
                    ntf_calls.append(node)
                if (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "os"
                    and func.attr == "fsync"
                ):
                    fsync_calls.append(node)
                if (
                    isinstance(func, ast.Attribute)
                    and isinstance(func.value, ast.Name)
                    and func.value.id == "os"
                    and func.attr == "link"
                ):
                    link_calls.append(node)

        self.assertEqual(len(ntf_calls), 1, "expected exactly one tempfile.NamedTemporaryFile call")
        kw_map = {kw.arg: kw.value for kw in ntf_calls[0].keywords if kw.arg}
        self.assertIn("delete", kw_map)
        self.assertIsInstance(kw_map["delete"], ast.Constant)
        self.assertIs(kw_map["delete"].value, True)
        self.assertEqual(len(fsync_calls), 1, "expected exactly one os.fsync call")
        self.assertEqual(len(link_calls), 1, "expected exactly one os.link call")


class TestRagDraftCliAndIsolation(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = _rag_testutil.scratch_dir(
            f"writeback-cli-{self.id().rsplit('.', 1)[-1]}"
        )
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)
        os.makedirs(self.scratch, exist_ok=True)
        self.staging_dir = os.path.join(self.scratch, "staging")
        os.makedirs(self.staging_dir, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)

    def _run_cli(self, *args: str) -> subprocess.CompletedProcess:
        return subprocess.run(
            [sys.executable, RAG_DRAFT_CLI, *args],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )

    def test_cli_check_exit_0_and_exit_1_without_abs_paths(self) -> None:
        ok_proc = self._run_cli(
            "check",
            "--profile",
            "starter",
            "--file",
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md"),
        )
        self.assertEqual(ok_proc.returncode, 0, ok_proc.stderr)
        self.assertEqual(json.loads(ok_proc.stdout), [])

        ok_acme_proc = self._run_cli(
            "check",
            "--profile",
            ACME_PROFILE_PATH,
            "--file",
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_acme_draft.md"),
            "--corpus-root",
            ACME_CORPUS_ROOT,
        )
        self.assertEqual(ok_acme_proc.returncode, 0, ok_acme_proc.stderr)
        self.assertEqual(json.loads(ok_acme_proc.stdout), [])

        bad_proc = self._run_cli(
            "check",
            "--profile",
            ACME_PROFILE_PATH,
            "--file",
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_acme_draft.md"),
            "--staging-dir",
            self.staging_dir,
            "--corpus-root",
            ACME_CORPUS_ROOT,
        )
        self.assertEqual(bad_proc.returncode, 1)
        payload = json.loads(bad_proc.stdout)
        self.assertIn("W005", {item["code"] for item in payload})
        _assert_no_abs_paths(self, bad_proc.stdout, (self.scratch,))
        _assert_no_abs_paths(self, bad_proc.stderr, (self.scratch,))

    def test_cli_stage_exit_0_exit_1_and_error_codes(self) -> None:
        ok_proc = self._run_cli(
            "stage",
            "--profile",
            "starter",
            "--staging-dir",
            self.staging_dir,
            "--doc-id",
            "starter-draft-guard",
            "--input",
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md"),
        )
        self.assertEqual(ok_proc.returncode, 0, ok_proc.stderr)
        staged_json = json.loads(ok_proc.stdout)
        self.assertTrue(staged_json["staged"])
        self.assertEqual(staged_json["doc_id"], "starter-draft-guard")
        _assert_no_abs_paths(self, ok_proc.stdout, (self.scratch,))

        # Re-staging same doc_id must fail exit 1 with single-line stderr, no abs paths
        dup_proc = self._run_cli(
            "stage",
            "--profile",
            "starter",
            "--staging-dir",
            self.staging_dir,
            "--doc-id",
            "starter-draft-guard",
            "--input",
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md"),
        )
        self.assertEqual(dup_proc.returncode, 1)
        self.assertEqual(len(dup_proc.stderr.strip().splitlines()), 1)
        self.assertTrue(dup_proc.stderr.startswith("DRAFT_VIOLATION:"))
        _assert_no_abs_paths(self, dup_proc.stderr, (self.scratch,))

        # Invalid draft input (embedded decision approved) -> exit 1
        ok_acme_proc = self._run_cli(
            "check",
            "--profile",
            ACME_PROFILE_PATH,
            "--file",
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_acme_draft.md"),
            "--corpus-root",
            ACME_CORPUS_ROOT,
        )
        self.assertEqual(ok_acme_proc.returncode, 0, ok_acme_proc.stderr)
        self.assertEqual(json.loads(ok_acme_proc.stdout), [])

        bad_proc = self._run_cli(
            "stage",
            "--profile",
            "starter",
            "--staging-dir",
            self.staging_dir,
            "--doc-id",
            "starter-draft-decision-bypass",
            "--input",
            os.path.join(DRAFTS_FIXTURES_DIR, "invalid_decision_approved.md"),
        )
        self.assertEqual(bad_proc.returncode, 1)
        self.assertEqual(len(bad_proc.stderr.strip().splitlines()), 1)
        self.assertIn("W002", bad_proc.stderr)
        self.assertIn("W003", bad_proc.stderr)
        _assert_no_abs_paths(self, bad_proc.stderr, (self.scratch,))

        # Usage error -> exit 64, single-line stderr, no abs paths
        usage_proc = self._run_cli("stage", "--profile", "starter")
        self.assertEqual(usage_proc.returncode, 64)
        self.assertEqual(len(usage_proc.stderr.strip().splitlines()), 1)
        self.assertTrue(usage_proc.stderr.startswith("USAGE_ERROR:"))
        _assert_no_abs_paths(self, usage_proc.stderr, (self.scratch,))

        # Unknown profile -> exit 4
        prof_proc = self._run_cli(
            "check",
            "--profile",
            os.path.join(self.scratch, "missing.profile.json"),
            "--file",
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md"),
        )
        self.assertEqual(prof_proc.returncode, 4)
        self.assertEqual(len(prof_proc.stderr.strip().splitlines()), 1)
        self.assertTrue(prof_proc.stderr.startswith("PROFILE_UNKNOWN:"))
        _assert_no_abs_paths(self, prof_proc.stderr, (self.scratch,))

    def test_staged_draft_outside_docs_does_not_affect_rag_index(self) -> None:
        if not _rag_testutil.fts5_available():
            self.skipTest("SQLite FTS5 unavailable in this Python build")
        synth_root = os.path.join(self.scratch, "synth-harness")
        os.makedirs(os.path.join(synth_root, "docs", "guides"), exist_ok=True)
        _write_text(
            os.path.join(synth_root, "docs", "guides", "sample.md"),
            (
                "---\n"
                'title: "合成知識庫基線"\n'
                'doc_id: "starter-base"\n'
                "document_type: guide\n"
                "status: draft\n"
                "owner: maintainer\n"
                "sources: []\n"
                "supersedes: []\n"
                'last_verified: "2026-10-01"\n'
                "sensitivity: internal\n"
                "---\n\n"
                "# 基線文件\n"
            ),
        )

        before_db = os.path.join(self.scratch, "before.sqlite")
        before = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "index",
                "--db",
                before_db,
                "--corpus",
                f"starter:{synth_root}",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(before.returncode, 0, before.stderr)
        before_summary = json.loads(before.stdout)

        starter = profile.load_profile("starter")
        synth_staging = os.path.join(synth_root, ".scratch", "starter-drafts")
        writeback.stage_draft(
            starter,
            synth_staging,
            "starter-draft-isolated",
            {
                "title": "暫存區隔離測試",
                "doc_id": "starter-draft-isolated",
                "document_type": "decision",
                "status": "draft",
                "owner": "maintainer",
                "sources": [],
                "supersedes": [],
                "last_verified": "2026-10-01",
                "sensitivity": "internal",
            },
            "此草稿放在 docs 外，不應影響 rag.py index。\n",
            repo_root=synth_root,
        )

        after_db = os.path.join(self.scratch, "after.sqlite")
        after = subprocess.run(
            [
                sys.executable,
                RAG_CLI,
                "index",
                "--db",
                after_db,
                "--corpus",
                f"starter:{synth_root}",
            ],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(after.returncode, 0, after.stderr)
        after_summary = json.loads(after.stdout)
        self.assertEqual(after_summary["fingerprint"], before_summary["fingerprint"])
        self.assertEqual(after_summary["doc_count"], before_summary["doc_count"])
        self.assertEqual(after_summary["chunk_count"], before_summary["chunk_count"])

        verify_after = subprocess.run(
            [sys.executable, RAG_CLI, "verify", "--db", after_db],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
        )
        self.assertEqual(verify_after.returncode, 0, verify_after.stderr)
        verify_payload = json.loads(verify_after.stdout)
        self.assertEqual(
            [d["doc_id"] for d in verify_payload["documents"]], ["starter-base"]
        )


class TestM9Hygiene(unittest.TestCase):
    def test_m9_deliverables_utf8_lf_no_bom_no_url_or_email(self) -> None:
        targets = [
            WRITEBACK_PATH,
            RAG_DRAFT_CLI,
            os.path.join(TESTS_DIR, "test_rag_writeback.py"),
        ]
        for dirpath, dirnames, filenames in os.walk(DRAFTS_FIXTURES_DIR):
            dirnames.sort()
            for fname in sorted(filenames):
                targets.append(os.path.join(dirpath, fname))

        self.assertGreaterEqual(len(targets), 10)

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
