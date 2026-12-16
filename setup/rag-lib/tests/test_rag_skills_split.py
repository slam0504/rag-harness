"""BDD acceptance tests for skills on-demand delegation split and verify scope (RHO_S07_1)."""

from __future__ import annotations

import json
import os
from pathlib import Path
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

from ragcore import yamlsubset  # noqa: E402

PRE_SPLIT_RESIDENT_BYTES = 12827  # SKILL.md (4606) + shared/ai-operations.md (8221)
MAX_RESIDENT_BYTES = 10500

REQUIRED_SKILL_FILES = (
    "SKILL.md",
    "README.md",
    "shared/ai-operations.md",
    "_skill-template.md",
    "_placeholder-template.md",
    "agents/openai.yaml",
)

DELEGATION_REQUIRED_SECTIONS = (
    "規則與條文傳原文",
    "責任分配表",
    "任務單",
    "證據等級",
    "收回後核對",
)

_SHARED_MD_REF_RE = re.compile(r"skills/shared/[A-Za-z0-9_.-]+\.md")
_BLOCK_SCALAR_RE = re.compile(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*):\s*([>|][-+]?)\s*$")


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


def _parse_skill_frontmatter(raw_text: str) -> dict[str, object]:
    """Parse SKILL.md YAML frontmatter using ragcore.yamlsubset."""
    lines = raw_text.splitlines()
    if not lines or lines[0] != "---":
        raise AssertionError("skills/SKILL.md missing opening YAML frontmatter '---'")
    end_idx = None
    for idx in range(1, len(lines)):
        if lines[idx] == "---":
            end_idx = idx
            break
    if end_idx is None:
        raise AssertionError("skills/SKILL.md missing closing YAML frontmatter '---'")

    fm_lines = lines[1:end_idx]
    normalized_lines: list[str] = []
    i = 0
    while i < len(fm_lines):
        line = fm_lines[i]
        match = _BLOCK_SCALAR_RE.match(line)
        if match and "\t" not in match.group(1):
            base_indent = len(match.group(1))
            key = match.group(2)
            j = i + 1
            collected: list[str] = []
            while j < len(fm_lines):
                nxt = fm_lines[j]
                if nxt.strip() == "":
                    collected.append("")
                    j += 1
                    continue
                if "\t" in nxt[: len(nxt) - len(nxt.lstrip())]:
                    break
                nxt_indent = len(nxt) - len(nxt.lstrip(" "))
                if nxt_indent > base_indent:
                    collected.append(nxt.strip())
                    j += 1
                else:
                    break
            parts = [p for p in collected if p]
            if not parts:
                normalized_lines.append(line)
                i += 1
            else:
                joined = " ".join(parts)
                escaped = joined.replace("\\", "\\\\").replace('"', '\\"')
                normalized_lines.append(f'{match.group(1)}{key}: "{escaped}"')
                i = j
        else:
            normalized_lines.append(line)
            i += 1

    parsed = yamlsubset.parse("\n".join(normalized_lines))
    if not isinstance(parsed, dict):
        raise AssertionError("skills/SKILL.md frontmatter must parse as a mapping")
    return parsed


class TestRagSkillsOnDemandSplit(unittest.TestCase):
    def setUp(self) -> None:
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-rag-skills-split"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def test_RHO_S07_1_skills_on_demand_delegation_split_verify_scope_and_installer_check(
        self,
    ) -> None:
        record_data_source(
            "RHO_S07_1",
            "test_rag_skills_split.TestRagSkillsOnDemandSplit::test_RHO_S07_1_skills_on_demand_delegation_split_verify_scope_and_installer_check",
            "fake",
            "Read repo skills/ files, measure UTF-8 byte budget against pre-split baseline 12827, verify relative sub-file references and on-demand rag_verify scope, and execute setup/install.sh --check subprocess",
        )

        skills_dir = os.path.join(REPO_ROOT, "skills")

        # AC-ASSERT: RHO_S07_1 skills/ 6 個必備檔齊全非空且 SKILL.md YAML frontmatter 合法
        for rel_path in REQUIRED_SKILL_FILES:
            full_path = os.path.join(skills_dir, rel_path)
            self.assertTrue(
                os.path.isfile(full_path),
                f"Required skill file missing: skills/{rel_path}",
            )
            self.assertGreater(
                os.path.getsize(full_path),
                0,
                f"Required skill file is empty: skills/{rel_path}",
            )

        skill_md_path = os.path.join(skills_dir, "SKILL.md")
        ai_ops_path = os.path.join(skills_dir, "shared", "ai-operations.md")

        skill_raw_bytes = Path(skill_md_path).read_bytes()
        ai_ops_raw_bytes = Path(ai_ops_path).read_bytes()
        skill_text = skill_raw_bytes.decode("utf-8")
        ai_ops_text = ai_ops_raw_bytes.decode("utf-8")

        frontmatter = _parse_skill_frontmatter(skill_text)
        self.assertEqual(frontmatter.get("name"), "rag-harness-router")
        description = frontmatter.get("description")
        self.assertIsInstance(description, str)
        self.assertTrue(bool(str(description).strip()))

        # AC-ASSERT: RHO_S07_1 SKILL.md 與 shared/ai-operations.md 合計常駐位元組數低於拆分前基線且實質下降
        resident_bytes = len(skill_raw_bytes) + len(ai_ops_raw_bytes)
        self.assertLess(
            resident_bytes,
            PRE_SPLIT_RESIDENT_BYTES,
            f"Resident bytes ({resident_bytes}) must be strictly below pre-split baseline ({PRE_SPLIT_RESIDENT_BYTES})",
        )
        self.assertLessEqual(
            resident_bytes,
            MAX_RESIDENT_BYTES,
            f"Resident bytes ({resident_bytes}) must drop materially to <= {MAX_RESIDENT_BYTES}",
        )

        # AC-ASSERT: RHO_S07_1 按需委派子檔存在非空、相對路徑引用全數有效且保留完整委派規範核心段落
        delegation_rel = "skills/shared/delegation.md"
        delegation_path = os.path.join(REPO_ROOT, delegation_rel)
        self.assertTrue(
            os.path.isfile(delegation_path),
            f"On-demand delegation sub-file missing: {delegation_rel}",
        )
        self.assertGreater(
            os.path.getsize(delegation_path),
            0,
            f"On-demand delegation sub-file is empty: {delegation_rel}",
        )
        self.assertIn(
            delegation_rel,
            ai_ops_text,
            "skills/shared/ai-operations.md must reference skills/shared/delegation.md",
        )

        referenced_shared_files = sorted(
            set(_SHARED_MD_REF_RE.findall(skill_text + "\n" + ai_ops_text))
        )
        self.assertIn(delegation_rel, referenced_shared_files)
        for ref_rel in referenced_shared_files:
            ref_abs = os.path.join(REPO_ROOT, ref_rel)
            self.assertTrue(
                os.path.isfile(ref_abs),
                f"Referenced shared file does not exist: {ref_rel}",
            )
            self.assertGreater(
                os.path.getsize(ref_abs),
                0,
                f"Referenced shared file is empty: {ref_rel}",
            )

        delegation_text = Path(delegation_path).read_bytes().decode("utf-8")
        for section_kw in DELEGATION_REQUIRED_SECTIONS:
            self.assertIn(
                section_kw,
                delegation_text,
                f"skills/shared/delegation.md missing core section keyword: {section_kw}",
            )

        # AC-ASSERT: RHO_S07_1 SKILL.md 與 shared/ai-operations.md 明定按需 verify 範圍且不強制每次查詢無條件全庫驗證
        targeted_verify_tokens = (
            "doc_id",
            "--doc-id",
            "include_citation_eligibility",
            "--citation-eligibility",
            "check_stale",
            "--check-stale",
        )
        on_demand_tokens = ("按需", "定向", "僅對", "僅驗證")
        negation_tokens = ("不強制", "避免", "無須", "不必", "不應", "勿", "非必要")
        full_corpus_tokens = ("全庫", "全量", "整庫")

        for doc_label, doc_text in (
            ("skills/SKILL.md", skill_text),
            ("skills/shared/ai-operations.md", ai_ops_text),
        ):
            self.assertTrue(
                "rag_verify" in doc_text or "rag.py verify" in doc_text,
                f"{doc_label} must mention verify entry point",
            )
            self.assertTrue(
                any(tok in doc_text for tok in targeted_verify_tokens),
                f"{doc_label} must specify targeted verify options ({targeted_verify_tokens})",
            )
            self.assertTrue(
                any(tok in doc_text for tok in on_demand_tokens),
                f"{doc_label} must explicitly state on-demand/targeted verify scope",
            )
            self.assertTrue(
                any(neg in doc_text for neg in negation_tokens)
                and any(scope in doc_text for scope in full_corpus_tokens),
                f"{doc_label} must state avoiding/not forcing unconditional full-corpus verify on every query",
            )

        # AC-ASSERT: RHO_S07_1 setup/install.sh --check 正式 repo 回傳 0 且刪除按需子檔後對暫存副本檢核回傳 1
        install_sh = os.path.join(REPO_ROOT, "setup", "install.sh")
        ok_proc = subprocess.run(
            ["bash", install_sh, "--check"],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            ok_proc.returncode,
            0,
            f"setup/install.sh --check failed (rc={ok_proc.returncode}): {ok_proc.stderr}",
        )

        scratch_repo = os.path.join(self.work_dir, "repo-copy")
        shutil.copytree(skills_dir, os.path.join(scratch_repo, "skills"))
        for rel_entry in (
            os.path.join("setup", "rag-lib", "rag_mcp.py"),
            os.path.join("setup", "rag-lib", "teamwork", "tw_adapter.py"),
        ):
            src_entry = os.path.join(REPO_ROOT, rel_entry)
            dst_entry = os.path.join(scratch_repo, rel_entry)
            os.makedirs(os.path.dirname(dst_entry), exist_ok=True)
            shutil.copy2(src_entry, dst_entry)

        scratch_delegation = os.path.join(
            scratch_repo, "skills", "shared", "delegation.md"
        )
        if os.path.exists(scratch_delegation):
            os.remove(scratch_delegation)

        bad_proc = subprocess.run(
            ["bash", install_sh, "--check", "--root", scratch_repo],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            check=False,
        )
        self.assertEqual(
            bad_proc.returncode,
            1,
            f"Expected setup/install.sh --check --root <broken_copy> to exit 1, got {bad_proc.returncode}: {bad_proc.stdout} {bad_proc.stderr}",
        )


if __name__ == "__main__":
    unittest.main()
