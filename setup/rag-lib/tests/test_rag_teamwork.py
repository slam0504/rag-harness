"""Unit, subprocess, smoke, and static hygiene tests for teamwork-workflow adapter."""

from __future__ import annotations

import hashlib
import json
import os
import re
import shutil
import subprocess
import sys
import unittest
from typing import Any

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import indexer  # noqa: E402
from ragcore.contracts import canonical_json  # noqa: E402
from ragcore.profile import load_profile  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
TEAMWORK_DIR = os.path.join(RAG_LIB_DIR, "teamwork")
TW_ADAPTER = os.path.join(TEAMWORK_DIR, "tw_adapter.py")
INTEGRATION_MD = os.path.join(TEAMWORK_DIR, "INTEGRATION.md")
SMOKE_SCRIPT = os.path.join(TEAMWORK_DIR, "tw_smoke_test.sh")
TEST_FILE = os.path.join(TESTS_DIR, "test_rag_teamwork.py")

ACME_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "acme-notes.profile.json"
)
BETA_PROFILE_PATH = os.path.join(
    RAG_LIB_DIR, "fixtures", "profiles", "beta-ops.profile.json"
)
STARTER_PROFILE_PATH = os.path.join(RAG_LIB_DIR, "profiles", "starter.profile.json")
ACME_CORPUS_NOTES = os.path.join(RAG_LIB_DIR, "fixtures", "corpus-acme", "notes")
PROVENANCE_FIXTURES_DIR = os.path.join(RAG_LIB_DIR, "fixtures", "provenance")
DRAFTS_FIXTURES_DIR = os.path.join(RAG_LIB_DIR, "fixtures", "drafts")

_URL_PREFIX_HTTP = "http" + "://"
_URL_PREFIX_HTTPS = "https" + "://"
_EMAIL_RE = re.compile(r"[A-Za-z0-9._%+-]+@[A-Za-z0-9.-]+\.[A-Za-z]{2,63}")
_ABS_PATH_CHECK_RE = re.compile(
    r"(?:^|(?<=[\s'\"`=:(]))(?:[A-Za-z]:[\\/][^\s'\"`]+|/(?:[^\s/'\"`]+/)+[^\s/'\"`]*)"
)


def _write_text(path: str, content: str) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "w", encoding="utf-8", newline="\n") as handle:
        handle.write(content)
    return path


def _sha256_file(path: str) -> str:
    with open(path, "rb") as handle:
        return hashlib.sha256(handle.read()).hexdigest()


def _isolated_git_env(home_dir: str) -> dict[str, str]:
    env = {
        k: v
        for k, v in os.environ.items()
        if not k.startswith("GIT_")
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
            "GIT_CEILING_DIRECTORIES": os.path.dirname(home_dir),
        }
    )
    return env


def _run_adapter(
    args: list[str], *, env: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, TW_ADAPTER, *args],
        cwd=REPO_ROOT,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _assert_no_abs_paths(
    testcase: unittest.TestCase, text: str, extra: tuple[str, ...] = ()
) -> None:
    home_parent = os.path.dirname(os.path.expanduser("~"))
    markers: list[str] = [REPO_ROOT, "/tmp/", "/private/", "/var/", *extra]
    if len(home_parent) > 1:
        markers.append(home_parent + "/")
    for marker in markers:
        if marker:
            testcase.assertNotIn(marker, text)
    testcase.assertIsNone(_ABS_PATH_CHECK_RE.search(text), msg=f"path leak in: {text!r}")


class TestTeamworkSmokeAndStaticHygiene(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = _rag_testutil.scratch_dir(
            f"tw-hygiene-{self.id().rsplit('.', 1)[-1]}"
        )
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)
        os.makedirs(self.scratch, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)

    def test_smoke_script_runs_and_passes(self) -> None:
        fake_home = os.path.join(self.scratch, "absent-home")
        os.makedirs(fake_home, exist_ok=True)
        smoke_scratch = os.path.join(self.scratch, "smoke-run")
        env = dict(os.environ)
        env.pop("TW_SKILL_DIR", None)
        env["HOME"] = fake_home
        env["RAG_SCRATCH"] = smoke_scratch

        proc = subprocess.run(
            ["bash", SMOKE_SCRIPT],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"smoke script failed:\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
        )
        for marker in (
            "SKIPPED: TW_SKILL_DIR not set",
            "PASS: explorer",
            "PASS: planner",
            "PASS: builder",
            "PASS: auditor",
            "PASS: sentinel",
            "PASS: sentinel starter",
            "PASS: builder tamper exit 1",
            "PASS: auditor tamper exit 1",
            "PASS: sentinel approved draft exit 1",
            "PASS: sentinel starter decision draft exit 1",
            "OK: tw_smoke_test passed",
        ):
            self.assertIn(marker, proc.stdout)

    def test_smoke_script_verifies_skill_hash_when_dir_present(self) -> None:
        skill_dir = os.path.join(self.scratch, "tw-skill")
        _write_text(os.path.join(skill_dir, "SKILL.md"), "# Teamwork Workflow\n")
        smoke_scratch = os.path.join(self.scratch, "smoke-run")
        env = dict(os.environ)
        env["TW_SKILL_DIR"] = skill_dir
        env["RAG_SCRATCH"] = smoke_scratch

        proc = subprocess.run(
            ["bash", SMOKE_SCRIPT],
            cwd=REPO_ROOT,
            env=env,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(
            proc.returncode,
            0,
            msg=f"smoke with present skill dir failed:\n{proc.stdout}\n{proc.stderr}",
        )
        self.assertIn("SKILL_HASH_BEFORE:", proc.stdout)
        self.assertIn("PASS: TW_SKILL_DIR unchanged", proc.stdout)
        self.assertNotIn("SKIPPED: TW_SKILL_DIR", proc.stdout)

    def test_smoke_script_fails_on_unreadable_skill_dir(self) -> None:
        skill_dir = os.path.join(self.scratch, "unreadable-tw-skill")
        bad_file = _write_text(os.path.join(skill_dir, "SKILL.md"), "# Unreadable\n")
        smoke_scratch = os.path.join(self.scratch, "smoke-run")
        env = dict(os.environ)
        env["TW_SKILL_DIR"] = skill_dir
        env["RAG_SCRATCH"] = smoke_scratch

        os.chmod(bad_file, 0o000)
        try:
            proc = subprocess.run(
                ["bash", SMOKE_SCRIPT],
                cwd=REPO_ROOT,
                env=env,
                capture_output=True,
                text=True,
                encoding="utf-8",
            )
        finally:
            os.chmod(bad_file, 0o644)

        self.assertNotEqual(
            proc.returncode,
            0,
            msg=f"expected non-zero exit on unreadable skill file:\nstdout:\n{proc.stdout}\nstderr:\n{proc.stderr}",
        )
        self.assertNotIn("SKIPPED", proc.stdout)
        self.assertNotIn("ABSENT", proc.stdout)
        self.assertIn("ERROR:", proc.stderr)

    def test_tw_adapter_static_constraints(self) -> None:
        with open(TW_ADAPTER, "r", encoding="utf-8") as handle:
            src = handle.read()
        self.assertNotIn("gettempdir", src)
        self.assertIn("from __future__ import annotations", src)
        self.assertTrue(os.access(TW_ADAPTER, os.X_OK), "tw_adapter.py must be executable")

    def test_smoke_script_bash32_syntax_and_no_heredoc(self) -> None:
        self.assertTrue(
            os.access(SMOKE_SCRIPT, os.X_OK), "tw_smoke_test.sh must be executable"
        )
        with open(SMOKE_SCRIPT, "r", encoding="utf-8") as handle:
            src = handle.read()
        self.assertNotIn("<<", src, "tw_smoke_test.sh must not use here-docs (<< / <<<)")
        # Strip single-quoted python3 -c blocks and check all shell $ expansions use ${...} or $(...)
        shell_only = re.sub(r"'(?:[^']*)'", "''", src)
        bare_var_matches = re.findall(r"\$(?![{(])[A-Za-z0-9_?*@#!-]+", shell_only)
        self.assertEqual(
            bare_var_matches,
            [],
            msg=f"all shell variable expansions must use ${{...}}: {bare_var_matches}",
        )
        syntax = subprocess.run(
            ["bash", "-n", SMOKE_SCRIPT],
            cwd=REPO_ROOT,
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        self.assertEqual(syntax.returncode, 0, msg=syntax.stderr)

    def test_teamwork_files_encoding_lf_no_bom_no_url_or_email(self) -> None:
        for path in (TW_ADAPTER, INTEGRATION_MD, SMOKE_SCRIPT, TEST_FILE):
            with open(path, "rb") as handle:
                raw = handle.read()
            self.assertFalse(
                raw.startswith(b"\xef\xbb\xbf"), msg=f"UTF-8 BOM found in {path}"
            )
            self.assertNotIn(b"\r", raw, msg=f"CR/CRLF found in {path}")
            text = raw.decode("utf-8")
            self.assertNotIn(_URL_PREFIX_HTTP, text, msg=f"http URL found in {path}")
            if path == INTEGRATION_MD:
                url_re = re.compile(r"https?:" + r"//[^\s)>\]`\"']+")
                urls = [u.rstrip(".,;:") for u in url_re.findall(text)]
                self.assertEqual(
                    len(urls),
                    1,
                    msg=f"expected single whitelisted URL in {path}: {urls}",
                )
                self.assertRegex(
                    urls[0],
                    r"^" + re.escape(_URL_PREFIX_HTTPS) + r"github\.com/[a-z0-9-]+/workflow$",
                    msg=f"unexpected URL in {path}: {urls[0]}",
                )
            else:
                self.assertNotIn(_URL_PREFIX_HTTPS, text, msg=f"https URL found in {path}")
            self.assertIsNone(
                _EMAIL_RE.search(text), msg=f"email pattern found in {path}"
            )


class TestTeamworkAdapterRoles(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = _rag_testutil.scratch_dir(
            f"tw-roles-{self.id().rsplit('.', 1)[-1]}"
        )
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)
        os.makedirs(self.scratch, exist_ok=True)
        self._build_workspace()

    def tearDown(self) -> None:
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)

    def _build_workspace(self) -> None:
        self.home_dir = os.path.join(self.scratch, "home")
        os.makedirs(self.home_dir, exist_ok=True)
        self.docs_dir = os.path.join(self.scratch, "local_docs")
        shutil.copytree(os.path.join(PROVENANCE_FIXTURES_DIR, "docs"), self.docs_dir)
        self.owner_spec_path = os.path.join(self.docs_dir, "owner-spec.md")
        local_sha = _sha256_file(self.owner_spec_path)

        self.repo_dir = os.path.join(self.scratch, "synth_repo")
        shutil.copytree(os.path.join(PROVENANCE_FIXTURES_DIR, "repo-files"), self.repo_dir)
        self.env = _isolated_git_env(self.home_dir)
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
        subprocess.run(["git", "-C", self.repo_dir, "init", "-q"], env=self.env, check=True)
        subprocess.run(
            ["git", "-C", self.repo_dir, *git_cfg, "add", "-A"], env=self.env, check=True
        )
        subprocess.run(
            ["git", "-C", self.repo_dir, *git_cfg, "commit", "-q", "-m", "init"],
            env=self.env,
            check=True,
        )
        commit_sha = subprocess.run(
            ["git", "-C", self.repo_dir, "rev-parse", "HEAD"],
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.strip()
        tracked_files = subprocess.run(
            ["git", "-C", self.repo_dir, "ls-files"],
            env=self.env,
            capture_output=True,
            text=True,
            check=True,
        ).stdout.splitlines()
        sample_rel = next(
            (p for p in tracked_files if p.endswith("sample.js")),
            tracked_files[0],
        )
        blob = subprocess.run(
            ["git", "-C", self.repo_dir, "show", f"{commit_sha}:{sample_rel}"],
            env=self.env,
            capture_output=True,
            check=True,
        ).stdout
        git_sha = hashlib.sha256(blob).hexdigest()

        # ACME corpus (base notes + provenance docs + edge cases)
        self.acme_root = os.path.join(self.scratch, "acme_corpus")
        shutil.copytree(ACME_CORPUS_NOTES, os.path.join(self.acme_root, "notes"))
        prov_adr = os.path.join(PROVENANCE_FIXTURES_DIR, "corpus", "notes", "adr")
        for fname in sorted(os.listdir(prov_adr)):
            with open(os.path.join(prov_adr, fname), "r", encoding="utf-8") as fh:
                content = fh.read()
            content = (
                content.replace("__LOCAL_SHA256__", local_sha)
                .replace("__GIT_COMMIT__", commit_sha)
                .replace("__GIT_SHA256__", git_sha)
            )
            _write_text(os.path.join(self.acme_root, "notes", "adr", fname), content)

        # ACME-904 approved supersedes ACME-905 (whose own frontmatter status is approved)
        _write_text(
            os.path.join(self.acme_root, "notes", "adr", "ACME-904-superseder.md"),
            (
                "---\n"
                'title: "正式取代 ACME-905 之規範"\n'
                'doc_id: "ACME-904"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "acme-lead"\n'
                'supersedes: ["ACME-905"]\n'
                "---\n\n"
                "# ACME-904\n\n"
                "關鍵詞 tw_shared_planner_token。\n"
            ),
        )
        _write_text(
            os.path.join(self.acme_root, "notes", "adr", "ACME-905-superseded-target.md"),
            (
                "---\n"
                'title: "被 ACME-904 反向取代之規範"\n'
                'doc_id: "ACME-905"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "acme-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "owner_statement"\n'
                '    date: "2026-10-03"\n'
                '    channel: "meeting"\n'
                '    role: "legacy"\n'
                '    summary: "Replaced by ACME-904"\n'
                "---\n\n"
                "# ACME-905\n\n"
                "關鍵詞 tw_shared_planner_token。\n"
            ),
        )
        # ACME-906 approved with LINES_OUT_OF_RANGE
        _write_text(
            os.path.join(self.acme_root, "notes", "adr", "ACME-906-bad-lines.md"),
            (
                "---\n"
                'title: "行號越界測試文件"\n'
                'doc_id: "ACME-906"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "acme-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "local_owner_doc"\n'
                '    ref: "owner-spec.md"\n'
                '    lines: "L1-L999"\n'
                f'    sha256: "{local_sha}"\n'
                '    role: "bad-lines"\n'
                "---\n\n"
                "# ACME-906\n\n"
                "關鍵詞 tw_shared_planner_token 與 provenance_all_section。\n"
            ),
        )
        # Update ACME-901/902/903/005 with shared token by adding small extra notes or querying shared words
        _write_text(
            os.path.join(self.acme_root, "notes", "adr", "ACME-907-draft-item.md"),
            (
                "---\n"
                'title: "草稿規劃項目"\n'
                'doc_id: "ACME-907"\n'
                'document_type: "adr"\n'
                'status: "draft"\n'
                'owner: "acme-team"\n'
                "supersedes: []\n"
                "---\n\n"
                "# ACME-907\n\n"
                "關鍵詞 tw_shared_planner_token。\n"
            ),
        )
        _write_text(
            os.path.join(self.acme_root, "notes", "notes", "ACME-908-unverified.md"),
            (
                "---\n"
                'title: "缺少本機出處檔之核准文件"\n'
                'doc_id: "ACME-908"\n'
                'document_type: "note"\n'
                'status: "approved"\n'
                'owner: "acme-team"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "local_owner_doc"\n'
                '    ref: "missing-owner-file.md"\n'
                '    lines: "L1-L2"\n'
                '    role: "unverified"\n'
                "---\n\n"
                "# ACME-908\n\n"
                "關鍵詞 tw_shared_planner_token。\n"
            ),
        )

        # Beta-ops corpus (custom approved_status="published", inactive_statuses=["retired", "archived"])
        self.beta_root = os.path.join(self.scratch, "beta_corpus")
        _write_text(
            os.path.join(self.beta_root, "ops-kb", "BETA-OPS-01.md"),
            (
                "---\n"
                'title: "Beta 正式發布操作手冊"\n'
                'doc_id: "BETA-OPS-01"\n'
                'document_type: "playbook"\n'
                'status: "published"\n'
                'owner: "beta-sre"\n'
                'service: "billing"\n'
                "supersedes: []\n"
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "owner_statement"\n'
                '    date: "2026-10-01"\n'
                '    channel: "runbook-review"\n'
                '    role: "sre-signoff"\n'
                '    summary: "Published beta rule"\n'
                "---\n\n"
                "# BETA-OPS-01\n\n"
                "關鍵詞 tw_shared_planner_token。\n"
            ),
        )
        _write_text(
            os.path.join(self.beta_root, "ops-kb", "BETA-OPS-02.md"),
            (
                "---\n"
                'title: "Beta 已退役手冊"\n'
                'doc_id: "BETA-OPS-02"\n'
                'document_type: "sop"\n'
                'status: "retired"\n'
                'owner: "beta-oncall"\n'
                'service: "billing"\n'
                "supersedes: []\n"
                "---\n\n"
                "# BETA-OPS-02\n\n"
                "關鍵詞 tw_shared_planner_token。\n"
            ),
        )

        # Synthetic starter corpus with lowercase hyphenated doc_ids
        self.starter_root = os.path.join(self.scratch, "starter_corpus")
        _write_text(
            os.path.join(self.starter_root, "docs", "decisions", "starter-001.md"),
            (
                "---\n"
                'title: "Starter 決策基準"\n'
                'doc_id: "starter-001"\n'
                'document_type: "decision"\n'
                'status: "approved"\n'
                'owner: "maintainer"\n'
                "sources:\n"
                '  - id: "S01"\n'
                '    kind: "owner_statement"\n'
                '    date: "2026-10-01"\n'
                '    channel: "meeting"\n'
                '    role: "baseline"\n'
                '    summary: "Confirmed starter decision"\n'
                "supersedes: []\n"
                'last_verified: "2026-10-01"\n'
                'sensitivity: "internal"\n'
                "---\n\n"
                "# starter-001\n\n"
                "Starter 核心決策內容。\n"
            ),
        )
        _write_text(
            os.path.join(self.starter_root, "docs", "adr", "arch-decisions.md"),
            (
                "---\n"
                'title: "架構決策紀錄"\n'
                'doc_id: "arch-decisions"\n'
                'document_type: "adr"\n'
                'status: "approved"\n'
                'owner: "tech-lead"\n'
                "supersedes: []\n"
                "---\n\n"
                "# arch-decisions\n\n"
                "Architecture baseline decisions.\n"
            ),
        )

        self.db_path = os.path.join(self.scratch, "index.sqlite")
        indexer.build_index(
            self.db_path,
            [
                (load_profile(ACME_PROFILE_PATH), self.acme_root),
                (load_profile(BETA_PROFILE_PATH), self.beta_root),
                (load_profile(STARTER_PROFILE_PATH), self.starter_root),
            ],
        )

    def _run_json(
        self, args: list[str], *, expected_rc: int = 0
    ) -> dict[str, Any]:
        proc = _run_adapter(args, env=self.env)
        self.assertEqual(
            proc.returncode,
            expected_rc,
            msg=f"args={args}\nstdout={proc.stdout}\nstderr={proc.stderr}",
        )
        data = json.loads(proc.stdout)
        self.assertIsInstance(data, dict)
        return data

    def test_explorer_returns_verified_hits_and_handles_no_hits(self) -> None:
        data = self._run_json(
            [
                "explorer",
                "--db",
                self.db_path,
                "--text",
                "provenance_all_section",
                "--project",
                "acme-notes",
                "--limit",
                "5",
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ]
        )
        self.assertEqual(data["role"], "explorer")
        self.assertIs(data["ok"], True)
        payload = data["payload"]
        self.assertEqual(payload["result"], "HITS")
        hits = payload["hits"]
        doc_ids = [h["doc_id"] for h in hits]
        self.assertIn("ACME-901", doc_ids)
        hit_901 = next(h for h in hits if h["doc_id"] == "ACME-901")
        self.assertEqual(hit_901["verification_state"], "verified")
        self.assertTrue(hit_901["sources"])

        # Inactive (superseded/deprecated) docs are excluded by explorer (include_inactive=False)
        inactive_check = self._run_json(
            [
                "explorer",
                "--db",
                self.db_path,
                "--text",
                "純文字掃描",
                "--project",
                "acme-notes",
                "--limit",
                "10",
                "--docs-path",
                self.docs_dir,
            ]
        )
        inactive_doc_ids = [h["doc_id"] for h in inactive_check["payload"]["hits"]]
        self.assertNotIn("ACME-001", inactive_doc_ids)

        empty = self._run_json(
            [
                "explorer",
                "--db",
                self.db_path,
                "--text",
                "totally_missing_keyword_xyz",
            ]
        )
        self.assertEqual(empty["role"], "explorer")
        self.assertIs(empty["ok"], True)
        self.assertEqual(empty["payload"]["result"], "NO_HITS")
        self.assertEqual(empty["payload"]["hits"], [])

    def test_planner_splits_constraints_and_excluded_with_reasons(self) -> None:
        data = self._run_json(
            [
                "planner",
                "--db",
                self.db_path,
                "--text",
                "tw_shared_planner_token",
                "--limit",
                "20",
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ]
        )
        self.assertEqual(data["role"], "planner")
        self.assertIs(data["ok"], True)
        payload = data["payload"]

        constraints = {h["doc_id"]: h for h in payload["constraints"]}
        excluded = {h["doc_id"]: h for h in payload["excluded"]}

        # Approved + active + (verified or not-applicable), respecting project approved_status
        self.assertIn("ACME-904", constraints)
        self.assertIn("BETA-OPS-01", constraints)
        self.assertEqual(constraints["BETA-OPS-01"]["status"], "published")
        self.assertEqual(constraints["BETA-OPS-01"]["presentation"], "active")
        self.assertEqual(constraints["BETA-OPS-01"]["verification_state"], "not-applicable")

        # Excluded items with explicit reasons
        self.assertEqual(excluded["ACME-905"]["reason"], "superseded")
        self.assertEqual(excluded["ACME-907"]["reason"], "not_approved")
        self.assertEqual(excluded["BETA-OPS-02"]["reason"], "not_approved")
        self.assertEqual(excluded["ACME-906"]["reason"], "verification_failed")
        self.assertEqual(excluded["ACME-908"]["reason"], "verification_failed")

    def test_builder_preflight_pass_and_failure_modes(self) -> None:
        ok_data = self._run_json(
            [
                "builder",
                "--db",
                self.db_path,
                "--doc-id",
                "ACME-901",
                "--doc-id",
                "ACME-902",
                "--doc-id",
                "BETA-OPS-01",
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ],
            expected_rc=0,
        )
        self.assertEqual(ok_data["role"], "builder")
        self.assertIs(ok_data["ok"], True)
        self.assertEqual(ok_data["payload"]["failures"], [])

        # Missing doc_id
        miss = self._run_json(
            ["builder", "--db", self.db_path, "--doc-id", "ACME-999"],
            expected_rc=1,
        )
        self.assertIs(miss["ok"], False)
        self.assertEqual(miss["payload"]["failures"][0]["code"], "DOC_NOT_FOUND")

        # Superseded via frontmatter status + superseded via approved reverse link
        sup1 = self._run_json(
            ["builder", "--db", self.db_path, "--doc-id", "ACME-001"],
            expected_rc=1,
        )
        self.assertIs(sup1["ok"], False)
        self.assertEqual(sup1["payload"]["failures"][0]["code"], "DOC_SUPERSEDED")

        sup2 = self._run_json(
            ["builder", "--db", self.db_path, "--doc-id", "ACME-905"],
            expected_rc=1,
        )
        self.assertIs(sup2["ok"], False)
        self.assertEqual(sup2["payload"]["failures"][0]["code"], "DOC_SUPERSEDED")

        # Inactive (deprecated)
        inact = self._run_json(
            ["builder", "--db", self.db_path, "--doc-id", "ACME-005"],
            expected_rc=1,
        )
        self.assertIs(inact["ok"], False)
        self.assertEqual(inact["payload"]["failures"][0]["code"], "DOC_INACTIVE")

        # Lines out of range
        bad_lines = self._run_json(
            [
                "builder",
                "--db",
                self.db_path,
                "--doc-id",
                "ACME-906",
                "--docs-path",
                self.docs_dir,
            ],
            expected_rc=1,
        )
        self.assertIs(bad_lines["ok"], False)
        self.assertEqual(
            bad_lines["payload"]["failures"][0]["code"], "LINES_OUT_OF_RANGE"
        )

        # Source hash mismatch after 1-byte tamper
        with open(self.owner_spec_path, "rb") as fh:
            orig = bytearray(fh.read())
        orig[0] = ord("Z") if orig[0] != ord("Z") else ord("A")
        with open(self.owner_spec_path, "wb") as fh:
            fh.write(bytes(orig))

        tampered = self._run_json(
            [
                "builder",
                "--db",
                self.db_path,
                "--doc-id",
                "ACME-901",
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ],
            expected_rc=1,
        )
        self.assertIs(tampered["ok"], False)
        self.assertEqual(
            tampered["payload"]["failures"][0]["code"], "SOURCE_HASH_MISMATCH"
        )

    def test_auditor_citations_pass_and_failure_modes(self) -> None:
        report_ok = _write_text(
            os.path.join(self.scratch, "report_ok.md"),
            (
                "# 審查報告\n\n"
                "- 參考 ACME-901（含決策條目 ACME-DEC-901）與 [doc:ACME-902]。\n"
                "- 同時依據 BETA-OPS-01 與 starter 文件 starter-001 及 arch-decisions。\n"
                "- 雜湊演算法採用 SHA-256，編碼為 UTF-8。\n"
            ),
        )
        ok_data = self._run_json(
            [
                "auditor",
                "--db",
                self.db_path,
                "--report",
                report_ok,
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ],
            expected_rc=0,
        )
        self.assertEqual(ok_data["role"], "auditor")
        self.assertIs(ok_data["ok"], True)
        self.assertEqual(
            ok_data["payload"]["citations"],
            ["ACME-901", "ACME-902", "BETA-OPS-01", "arch-decisions", "starter-001"],
        )

        # Missing doc_ids (bare uppercase + bracketed lowercase)
        report_missing = _write_text(
            os.path.join(self.scratch, "report_missing.md"),
            "引用不存在文件 BETA-001 與 [doc:starter-missing]。\n",
        )
        miss = self._run_json(
            ["auditor", "--db", self.db_path, "--report", report_missing],
            expected_rc=1,
        )
        self.assertIs(miss["ok"], False)
        miss_ids = {f["doc_id"]: f["code"] for f in miss["payload"]["failures"]}
        self.assertEqual(miss_ids.get("BETA-001"), "DOC_NOT_FOUND")
        self.assertEqual(miss_ids.get("starter-missing"), "DOC_NOT_FOUND")

        # Missing doc_ids (doc_id: ID key-value & JSON doc_id field)
        report_kv_field = _write_text(
            os.path.join(self.scratch, "report_kv_field.md"),
            "引用不存在文件 doc_id: starter-missing。\n",
        )
        miss_kv = self._run_json(
            ["auditor", "--db", self.db_path, "--report", report_kv_field],
            expected_rc=1,
        )
        self.assertIs(miss_kv["ok"], False)
        miss_kv_ids = {f["doc_id"]: f["code"] for f in miss_kv["payload"]["failures"]}
        self.assertEqual(miss_kv_ids.get("starter-missing"), "DOC_NOT_FOUND")

        report_json_field = _write_text(
            os.path.join(self.scratch, "report_json_field.md"),
            '{"doc_id": "starter-missing"}\n',
        )
        miss_json = self._run_json(
            ["auditor", "--db", self.db_path, "--report", report_json_field],
            expected_rc=1,
        )
        self.assertIs(miss_json["ok"], False)
        miss_json_ids = {f["doc_id"]: f["code"] for f in miss_json["payload"]["failures"]}
        self.assertEqual(miss_json_ids.get("starter-missing"), "DOC_NOT_FOUND")

        # Bare unindexed lowercase hyphenated prose tokens must not be treated as citations
        report_prose = _write_text(
            os.path.join(self.scratch, "report_prose.md"),
            "本報告採用 read-only 模式執行 end-to-end 檢查，並引用 ACME-902。\n",
        )
        prose_res = self._run_json(
            [
                "auditor",
                "--db",
                self.db_path,
                "--report",
                report_prose,
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ],
            expected_rc=0,
        )
        self.assertEqual(prose_res["payload"]["citations"], ["ACME-902"])

        # Superseded doc_id
        report_superseded = _write_text(
            os.path.join(self.scratch, "report_superseded.md"),
            "引用已被取代文件 ACME-001 與 ACME-905。\n",
        )
        sup = self._run_json(
            ["auditor", "--db", self.db_path, "--report", report_superseded],
            expected_rc=1,
        )
        self.assertIs(sup["ok"], False)
        sup_ids = {f["doc_id"]: f["code"] for f in sup["payload"]["failures"]}
        self.assertEqual(sup_ids.get("ACME-001"), "DOC_SUPERSEDED")
        self.assertEqual(sup_ids.get("ACME-905"), "DOC_SUPERSEDED")

        # Tamper source -> report citing ACME-901 fails, while report citing only ACME-902 passes
        with open(self.owner_spec_path, "rb") as fh:
            orig = bytearray(fh.read())
        orig[-1] = ord("!") if orig[-1] != ord("!") else ord(".")
        with open(self.owner_spec_path, "wb") as fh:
            fh.write(bytes(orig))

        tampered = self._run_json(
            [
                "auditor",
                "--db",
                self.db_path,
                "--report",
                report_ok,
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ],
            expected_rc=1,
        )
        self.assertIs(tampered["ok"], False)
        self.assertEqual(
            tampered["payload"]["failures"][0]["code"], "SOURCE_HASH_MISMATCH"
        )

        report_902_only = _write_text(
            os.path.join(self.scratch, "report_902.md"),
            "本報告僅引用 ACME-902。\n",
        )
        clean_902 = self._run_json(
            [
                "auditor",
                "--db",
                self.db_path,
                "--report",
                report_902_only,
                "--docs-path",
                self.docs_dir,
                "--repo-path",
                self.repo_dir,
            ],
            expected_rc=0,
        )
        self.assertIs(clean_902["ok"], True)

    def test_sentinel_checks_valid_and_violating_drafts(self) -> None:
        staging_dir = os.path.join(self.scratch, "staging")
        os.makedirs(staging_dir, exist_ok=True)
        staged_ok = os.path.join(staging_dir, "ACME-099.md")
        shutil.copyfile(
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_acme_draft.md"), staged_ok
        )

        ok_data = self._run_json(
            [
                "sentinel",
                "--profile",
                ACME_PROFILE_PATH,
                "--file",
                staged_ok,
                "--staging-dir",
                staging_dir,
                "--corpus-root",
                self.acme_root,
            ],
            expected_rc=0,
        )
        self.assertEqual(ok_data["role"], "sentinel")
        self.assertIs(ok_data["ok"], True)
        self.assertEqual(ok_data["payload"]["violations"], [])

        # Valid starter draft fixture
        staged_starter_ok = os.path.join(staging_dir, "starter-draft-guard.md")
        shutil.copyfile(
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md"),
            staged_starter_ok,
        )
        starter_ok_data = self._run_json(
            [
                "sentinel",
                "--profile",
                "starter",
                "--file",
                staged_starter_ok,
                "--staging-dir",
                staging_dir,
                "--corpus-root",
                self.starter_root,
            ],
            expected_rc=0,
        )
        self.assertEqual(starter_ok_data["role"], "sentinel")
        self.assertIs(starter_ok_data["ok"], True)
        self.assertEqual(starter_ok_data["payload"]["profile"], "starter")
        self.assertEqual(starter_ok_data["payload"]["violations"], [])

        # W002 approved status
        bad_approved = os.path.join(staging_dir, "bad_approved.md")
        shutil.copyfile(
            os.path.join(DRAFTS_FIXTURES_DIR, "invalid_approved_status.md"),
            bad_approved,
        )
        res_approved = self._run_json(
            [
                "sentinel",
                "--profile",
                "starter",
                "--file",
                bad_approved,
                "--staging-dir",
                staging_dir,
            ],
            expected_rc=1,
        )
        self.assertIs(res_approved["ok"], False)
        self.assertIn("W002", res_approved["payload"]["violation_codes"])

        # W002 + W003 nested fenced decision block trying to approve inside draft
        bad_nested = os.path.join(staging_dir, "bad_nested_decision.md")
        shutil.copyfile(
            os.path.join(DRAFTS_FIXTURES_DIR, "invalid_decision_approved.md"),
            bad_nested,
        )
        res_nested = self._run_json(
            [
                "sentinel",
                "--profile",
                "starter",
                "--file",
                bad_nested,
                "--staging-dir",
                staging_dir,
            ],
            expected_rc=1,
        )
        self.assertIs(res_nested["ok"], False)
        self.assertIn("W002", res_nested["payload"]["violation_codes"])
        self.assertIn("W003", res_nested["payload"]["violation_codes"])

        # W003 approval metadata + W005 outside staging_dir
        bad_outside = os.path.join(self.scratch, "outside_approval.md")
        shutil.copyfile(
            os.path.join(DRAFTS_FIXTURES_DIR, "invalid_approval_metadata.md"),
            bad_outside,
        )
        res_outside = self._run_json(
            [
                "sentinel",
                "--profile",
                "starter",
                "--file",
                bad_outside,
                "--staging-dir",
                staging_dir,
                "--repo-root",
                self.scratch,
            ],
            expected_rc=1,
        )
        self.assertIs(res_outside["ok"], False)
        self.assertIn("W003", res_outside["payload"]["violation_codes"])
        self.assertIn("W005", res_outside["payload"]["violation_codes"])

    def test_adapter_contract_lock_subcommands_stdout_keys_and_exit_codes(self) -> None:
        if TEAMWORK_DIR not in sys.path:
            sys.path.insert(0, TEAMWORK_DIR)
        import tw_adapter  # noqa: E402

        parser = tw_adapter.build_parser()
        subparsers_actions = [
            act for act in parser._actions if hasattr(act, "choices") and isinstance(act.choices, dict)
        ]
        self.assertEqual(len(subparsers_actions), 1)
        self.assertEqual(
            set(subparsers_actions[0].choices.keys()),
            {"explorer", "planner", "builder", "auditor", "sentinel"},
        )

        # Verify strict stdout {"role", "ok", "payload"} top-level key set and exit 0 / 1
        staging_dir = os.path.join(self.scratch, "contract_staging")
        os.makedirs(staging_dir, exist_ok=True)
        staged_ok = os.path.join(staging_dir, "starter-draft-guard.md")
        shutil.copyfile(
            os.path.join(DRAFTS_FIXTURES_DIR, "valid_starter_draft.md"), staged_ok
        )
        staged_bad = os.path.join(staging_dir, "invalid_decision_approved.md")
        shutil.copyfile(
            os.path.join(DRAFTS_FIXTURES_DIR, "invalid_decision_approved.md"), staged_bad
        )
        report_ok = _write_text(
            os.path.join(self.scratch, "contract_report_ok.md"),
            "依據 starter-001 與 BETA-OPS-01。\n",
        )
        report_bad = _write_text(
            os.path.join(self.scratch, "contract_report_bad.md"),
            "依據 [doc:starter-missing]。\n",
        )

        cases: list[tuple[str, list[str], int, bool]] = [
            ("explorer", ["explorer", "--db", self.db_path, "--text", "starter-001"], 0, True),
            ("planner", ["planner", "--db", self.db_path, "--text", "tw_shared_planner_token"], 0, True),
            ("builder", ["builder", "--db", self.db_path, "--doc-id", "starter-001"], 0, True),
            ("builder", ["builder", "--db", self.db_path, "--doc-id", "starter-missing"], 1, False),
            ("auditor", ["auditor", "--db", self.db_path, "--report", report_ok], 0, True),
            ("auditor", ["auditor", "--db", self.db_path, "--report", report_bad], 1, False),
            (
                "sentinel",
                ["sentinel", "--profile", "starter", "--file", staged_ok, "--staging-dir", staging_dir],
                0,
                True,
            ),
            (
                "sentinel",
                ["sentinel", "--profile", "starter", "--file", staged_bad, "--staging-dir", staging_dir],
                1,
                False,
            ),
        ]
        for expected_role, argv, expected_rc, expected_ok in cases:
            proc = _run_adapter(argv, env=self.env)
            self.assertEqual(
                proc.returncode,
                expected_rc,
                msg=f"argv={argv}\nstdout={proc.stdout}\nstderr={proc.stderr}",
            )
            self.assertEqual(proc.stderr, "")
            self.assertTrue(proc.stdout.endswith("\n"))
            parsed = json.loads(proc.stdout)
            self.assertEqual(proc.stdout, canonical_json(parsed) + "\n")
            self.assertEqual(set(parsed.keys()), {"role", "ok", "payload"})
            self.assertEqual(parsed["role"], expected_role)
            self.assertIs(parsed["ok"], expected_ok)
            self.assertIsInstance(parsed["payload"], dict)

        # Exit 2: INDEX_UNAVAILABLE / SOURCE_UNAVAILABLE
        missing_db = os.path.join(self.scratch, "contract_missing.sqlite")
        p_idx = _run_adapter(["explorer", "--db", missing_db, "--text", "x"])
        self.assertEqual(p_idx.returncode, 2)
        self.assertEqual(p_idx.stdout, "")
        self.assertEqual(len(p_idx.stderr.strip().splitlines()), 1)
        self.assertTrue(p_idx.stderr.startswith("INDEX_UNAVAILABLE:"))
        _assert_no_abs_paths(self, p_idx.stderr, extra=(self.scratch,))

        missing_draft = os.path.join(staging_dir, "missing_draft.md")
        p_src = _run_adapter(
            [
                "sentinel",
                "--profile",
                "starter",
                "--file",
                missing_draft,
                "--staging-dir",
                staging_dir,
            ]
        )
        self.assertEqual(p_src.returncode, 2)
        self.assertEqual(p_src.stdout, "")
        self.assertEqual(len(p_src.stderr.strip().splitlines()), 1)
        self.assertTrue(p_src.stderr.startswith("SOURCE_UNAVAILABLE:"))
        _assert_no_abs_paths(self, p_src.stderr, extra=(self.scratch,))

        # Exit 3: CORPUS_PARSE_ERROR (non-UTF-8 report)
        bad_utf8_report = os.path.join(self.scratch, "bad_utf8_report.md")
        with open(bad_utf8_report, "wb") as handle:
            handle.write(b"\xff\xfe\x00\x00invalid-utf8")
        p_parse = _run_adapter(["auditor", "--db", self.db_path, "--report", bad_utf8_report])
        self.assertEqual(p_parse.returncode, 3)
        self.assertEqual(p_parse.stdout, "")
        self.assertEqual(len(p_parse.stderr.strip().splitlines()), 1)
        self.assertTrue(p_parse.stderr.startswith("CORPUS_PARSE_ERROR:"))
        _assert_no_abs_paths(self, p_parse.stderr, extra=(self.scratch,))

        # Exit 4: PROFILE_UNKNOWN / PROFILE_INVALID
        p_prof_unknown = _run_adapter(
            [
                "sentinel",
                "--profile",
                "unknown-contract-profile",
                "--file",
                staged_ok,
                "--staging-dir",
                staging_dir,
            ]
        )
        self.assertEqual(p_prof_unknown.returncode, 4)
        self.assertEqual(p_prof_unknown.stdout, "")
        self.assertEqual(len(p_prof_unknown.stderr.strip().splitlines()), 1)
        self.assertTrue(p_prof_unknown.stderr.startswith("PROFILE_UNKNOWN:"))
        _assert_no_abs_paths(self, p_prof_unknown.stderr, extra=(self.scratch,))

        bad_prof_file = _write_text(
            os.path.join(self.scratch, "bad.profile.json"),
            "{not valid json",
        )
        p_prof_invalid = _run_adapter(
            [
                "sentinel",
                "--profile",
                bad_prof_file,
                "--file",
                staged_ok,
                "--staging-dir",
                staging_dir,
            ]
        )
        self.assertEqual(p_prof_invalid.returncode, 4)
        self.assertEqual(p_prof_invalid.stdout, "")
        self.assertEqual(len(p_prof_invalid.stderr.strip().splitlines()), 1)
        self.assertTrue(p_prof_invalid.stderr.startswith("PROFILE_INVALID:"))
        _assert_no_abs_paths(self, p_prof_invalid.stderr, extra=(self.scratch,))

        # Exit 64: USAGE_ERROR
        for bad_argv in ([], ["unknown-role"], ["builder", "--db", self.db_path]):
            p_usage = _run_adapter(bad_argv)
            self.assertEqual(p_usage.returncode, 64)
            self.assertEqual(p_usage.stdout, "")
            self.assertEqual(len(p_usage.stderr.strip().splitlines()), 1)
            self.assertTrue(p_usage.stderr.startswith("USAGE_ERROR:"))
            _assert_no_abs_paths(self, p_usage.stderr, extra=(self.scratch,))

    def test_error_hygiene_single_line_stderr_no_abs_paths(self) -> None:
        missing_db = os.path.join(self.scratch, "missing.sqlite")
        p1 = _run_adapter(["explorer", "--db", missing_db, "--text", "x"])
        self.assertEqual(p1.returncode, 2)
        self.assertEqual(p1.stdout, "")
        lines1 = p1.stderr.strip().splitlines()
        self.assertEqual(len(lines1), 1)
        self.assertTrue(lines1[0].startswith("INDEX_UNAVAILABLE:"))
        _assert_no_abs_paths(self, p1.stderr, extra=(self.scratch,))

        missing_report = os.path.join(self.scratch, "no_report.md")
        p2 = _run_adapter(
            ["auditor", "--db", self.db_path, "--report", missing_report]
        )
        self.assertEqual(p2.returncode, 2)
        lines2 = p2.stderr.strip().splitlines()
        self.assertEqual(len(lines2), 1)
        self.assertTrue(lines2[0].startswith("SOURCE_UNAVAILABLE:"))
        _assert_no_abs_paths(self, p2.stderr, extra=(self.scratch,))

        p3 = _run_adapter(["builder", "--db", self.db_path])
        self.assertEqual(p3.returncode, 64)
        lines3 = p3.stderr.strip().splitlines()
        self.assertEqual(len(lines3), 1)
        self.assertTrue(lines3[0].startswith("USAGE_ERROR:"))
        _assert_no_abs_paths(self, p3.stderr, extra=(self.scratch,))


if __name__ == "__main__":
    unittest.main()
