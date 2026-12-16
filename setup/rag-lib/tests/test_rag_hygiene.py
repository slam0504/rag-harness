"""Unit and CLI integration tests for repository hygiene audit (M8)."""

from __future__ import annotations

import os
import shutil
import subprocess
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.repo_root()
AUDIT_SCRIPT = os.path.join(TESTS_DIR, "audit_hygiene.py")

_WHITELIST_URL = "https" + "://github.com/" + "slam" + "0504/workflow"
_AUTHOR = "slam" + "0504"


def _write_bytes(path: str, data: bytes) -> str:
    os.makedirs(os.path.dirname(path), exist_ok=True)
    with open(path, "wb") as handle:
        handle.write(data)
    return path


def _write_text(path: str, text: str) -> str:
    return _write_bytes(path, text.encode("utf-8"))


def _run_audit(*args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, AUDIT_SCRIPT, *args],
        cwd=REPO_ROOT,
        capture_output=True,
        text=True,
        encoding="utf-8",
    )


def _isolated_git_env(home_dir: str) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("GIT_")}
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


class TestAuditHygiene(unittest.TestCase):
    def setUp(self) -> None:
        self.work_dir = os.path.join(
            _rag_testutil.scratch_dir("test-hygiene"),
            self.id().rsplit(".", 1)[-1],
        )
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)
        os.makedirs(self.work_dir, exist_ok=True)

    def tearDown(self) -> None:
        if os.path.exists(self.work_dir):
            shutil.rmtree(self.work_dir)

    def _case_dir(self, name: str) -> str:
        path = os.path.join(self.work_dir, name)
        os.makedirs(path, exist_ok=True)
        return path

    # ------------------------------------------------------------------
    # Positive tests
    # ------------------------------------------------------------------

    def test_positive_clean_repo_license_and_whitelist_url(self) -> None:
        root = self._case_dir("clean")
        _write_text(
            os.path.join(root, "LICENSE"),
            f"MIT License\n\nCopyright (c) 2026 {_AUTHOR}\n",
        )
        _write_text(
            os.path.join(root, "README.md"),
            f"# Project\n\nCompatible with `{_WHITELIST_URL}`.\n",
        )
        _write_text(
            os.path.join(root, "profile.json"),
            (
                '{\n  "deny_patterns": [\n    "ht'
                + 'tps?://",\n    "[A-Za-z0-9._%+-]+'
                + '@[A-Za-z0-9.-]+\\\\.[A-Za-z]{2,63}"\n  ]\n}\n'
            ),
        )
        _write_bytes(os.path.join(root, "empty.py"), b"")
        # Excluded directories and artifacts must not fail the audit
        _write_bytes(os.path.join(root, ".scratch", "leak.txt"), b"bad\r\n")
        _write_bytes(os.path.join(root, "__pycache__", "mod.pyc"), b"\x00\xff")
        _write_bytes(os.path.join(root, "top.pyc"), b"\x00\xff")
        _write_bytes(os.path.join(root, "top.pyo"), b"\x00\xff")
        _write_bytes(os.path.join(root, "tmp.sqlite"), b"\x00\xff")
        _write_bytes(os.path.join(root, "tmp.sqlite-journal"), b"\x00\xff")
        _write_bytes(os.path.join(root, "tmp.sqlite-wal"), b"\x00\xff")
        _write_bytes(os.path.join(root, "tmp.sqlite-shm"), b"\x00\xff")
        _write_bytes(os.path.join(root, ".DS_Store"), b"\x00\xff")

        proc = _run_audit("--root", root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK:", proc.stdout)

    def test_positive_current_repository_passes_full_audit(self) -> None:
        proc = _run_audit("--root", REPO_ROOT)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK:", proc.stdout)

    def test_positive_linked_worktree_git_pointer_file_is_excluded(self) -> None:
        root = self._case_dir("linked-worktree")
        _write_text(os.path.join(root, "README.md"), "# Linked worktree\n")
        _write_text(
            os.path.join(root, ".git"),
            "gitdir: /Us" + "ers/dev/repo/.git/worktrees/wt1\n",
        )

        proc = _run_audit("--root", root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK:", proc.stdout)

    def test_positive_self_scan_with_paths(self) -> None:
        proc = _run_audit(
            "--root",
            REPO_ROOT,
            "--paths",
            "setup/rag-lib/tests/audit_hygiene.py",
            "setup/rag-lib/tests/test_rag_hygiene.py",
        )
        self.assertEqual(proc.returncode, 0, proc.stderr)

    def test_positive_git_history_no_commits_skips_gracefully(self) -> None:
        root = self._case_dir("git-empty")
        home_dir = self._case_dir("git-empty-home")
        env = _isolated_git_env(home_dir)
        _write_text(os.path.join(root, "README.md"), "# Clean\n")
        subprocess.run(["git", "-C", root, "init", "-q"], env=env, check=True)

        proc = _run_audit("--root", root, "--git-history")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("INFO:", proc.stdout)

    def test_positive_git_history_clean_commit_passes(self) -> None:
        root = self._case_dir("git-clean")
        home_dir = self._case_dir("git-clean-home")
        env = _isolated_git_env(home_dir)
        _write_text(os.path.join(root, "README.md"), "# Clean\n")
        subprocess.run(["git", "-C", root, "init", "-q"], env=env, check=True)
        git_cfg = [
            "-c",
            "user.name=maintainer",
            "-c",
            "user.email=" + "maintainer" + "@" + "users.noreply.github.com",
            "-c",
            "commit.gpgsign=false",
        ]
        subprocess.run(["git", "-C", root, *git_cfg, "add", "-A"], env=env, check=True)
        subprocess.run(
            ["git", "-C", root, *git_cfg, "commit", "-q", "-m", f"docs: link {_WHITELIST_URL}"],
            env=env,
            check=True,
        )

        proc = _run_audit("--root", root, "--git-history")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("1 commits checked", proc.stdout)

    def test_positive_normal_english_words_and_system_paths_not_flagged(self) -> None:
        root = self._case_dir("safe-words-paths")
        _write_text(
            os.path.join(root, "prose.md"),
            "burial ground, clasped and unclasp, curia, bm08, m080, xpcces.\n",
        )
        _write_text(
            os.path.join(root, "paths.txt"),
            "/bin/bash\n/usr/bin/env\n/dev/null\n/tmp/audit-work\n/private/audit-marker\n",
        )

        proc = _run_audit("--root", root)
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("OK:", proc.stdout)

    def test_positive_git_history_approved_author_emails_pass(self) -> None:
        root = self._case_dir("git-approved-emails")
        home_dir = self._case_dir("git-approved-emails-home")
        env = _isolated_git_env(home_dir)
        _write_text(os.path.join(root, "README.md"), "# Clean\n")
        subprocess.run(["git", "-C", root, "init", "-q"], env=env, check=True)

        author_gmail = _AUTHOR + "@" + "gmail.com"
        cfg_gmail = [
            "-c",
            f"user.name={_AUTHOR}",
            "-c",
            f"user.email={author_gmail}",
            "-c",
            "commit.gpgsign=false",
        ]
        subprocess.run(["git", "-C", root, *cfg_gmail, "add", "-A"], env=env, check=True)
        subprocess.run(
            [
                "git",
                "-C",
                root,
                *cfg_gmail,
                "commit",
                "-q",
                "-m",
                f"docs: reference {_WHITELIST_URL}",
            ],
            env=env,
            check=True,
        )

        _write_text(os.path.join(root, "NOTES.md"), "# Notes\n")
        noreply_email = "someone@" + "users.noreply.github.com"
        cfg_noreply = [
            "-c",
            "user.name=contributor",
            "-c",
            f"user.email={noreply_email}",
            "-c",
            "commit.gpgsign=false",
        ]
        subprocess.run(["git", "-C", root, *cfg_noreply, "add", "-A"], env=env, check=True)
        subprocess.run(
            ["git", "-C", root, *cfg_noreply, "commit", "-q", "-m", "docs: add notes"],
            env=env,
            check=True,
        )

        proc = _run_audit("--root", root, "--git-history")
        self.assertEqual(proc.returncode, 0, proc.stderr)
        self.assertIn("2 commits checked", proc.stdout)

    def test_positive_git_history_cli_allowed_author_email_override(self) -> None:
        root = self._case_dir("git-cli-email")
        home_dir = self._case_dir("git-cli-email-home")
        env = _isolated_git_env(home_dir)
        _write_text(os.path.join(root, "README.md"), "# Clean\n")
        subprocess.run(["git", "-C", root, "init", "-q"], env=env, check=True)

        custom_email = "custom.maintainer@" + "example.org"
        git_cfg = [
            "-c",
            "user.name=maintainer",
            "-c",
            f"user.email={custom_email}",
            "-c",
            "commit.gpgsign=false",
        ]
        subprocess.run(["git", "-C", root, *git_cfg, "add", "-A"], env=env, check=True)
        subprocess.run(
            ["git", "-C", root, *git_cfg, "commit", "-q", "-m", "chore: init"],
            env=env,
            check=True,
        )

        p_fail = _run_audit("--root", root, "--git-history")
        self.assertNotEqual(p_fail.returncode, 0)
        self.assertIn("GIT_IDENTITY_EMAIL", p_fail.stderr)

        p_ok = _run_audit(
            "--root",
            root,
            "--git-history",
            "--allowed-author-email",
            custom_email,
        )
        self.assertEqual(p_ok.returncode, 0, p_ok.stderr)
        self.assertIn("1 commits checked", p_ok.stdout)

    # ------------------------------------------------------------------
    # Negative tests
    # ------------------------------------------------------------------

    def test_negative_forbidden_terms(self) -> None:
        bad_terms = (
            "ur" + "ia",
            "ur" + "ia030",
            "ga" + "s-modules-private",
            "ga" + "s-harness",
            "cla" + "sp",
            "pcc" + "es",
            "\u8acb" + "\u6b3e",
            "\u767c" + "\u5305",
            "m" + "08",
            "m" + "09",
            "m" + "10",
            "m" + "13",
            "ai-" + "harness",
        )
        for idx, term in enumerate(bad_terms):
            root = self._case_dir(f"term-{idx}")
            _write_text(os.path.join(root, "doc.md"), f"prefix {term} suffix\n")
            proc = _run_audit("--root", root)
            self.assertNotEqual(proc.returncode, 0, f"expected failure for {term!r}")
            self.assertIn("doc.md:1: FORBIDDEN_TERM:", proc.stderr)

    def test_negative_underscore_bounded_forbidden_terms(self) -> None:
        bad_identifiers = (
            "team_" + ("ur" + "ia") + "_config",
            "my_" + ("m" + "09") + "_helper",
            "ga" + "s_harness",
            "my_" + ("ga" + "s_harness") + "_mod",
        )
        for idx, ident in enumerate(bad_identifiers):
            root = self._case_dir(f"underscore-term-{idx}")
            _write_text(os.path.join(root, "doc.md"), f"value = {ident}\n")
            proc = _run_audit("--root", root)
            self.assertNotEqual(proc.returncode, 0, f"expected failure for {ident!r}")
            self.assertIn("doc.md:1: FORBIDDEN_TERM:", proc.stderr)

    def test_negative_forbidden_filenames(self) -> None:
        bad_relpaths = (
            ("ur" + "ia") + "_notes.md",
            os.path.join("my_" + ("m" + "09") + "_dir", "guide.md"),
            ("\u8acb" + "\u6b3e") + "_notes.md",
            _AUTHOR + "_notes.md",
            os.path.join("sub", _AUTHOR, "LICENSE"),
            "contact-audit" + "@" + "example.org.md",
        )
        for idx, rel in enumerate(bad_relpaths):
            root = self._case_dir(f"bad-filename-{idx}")
            _write_text(os.path.join(root, rel), "# Clean body\n")
            proc = _run_audit("--root", root)
            self.assertNotEqual(proc.returncode, 0, f"expected failure for {rel!r}")
            self.assertIn(":0: FORBIDDEN_FILENAME:", proc.stderr)

    def test_negative_email_filename_rejected(self) -> None:
        root = self._case_dir("email-filename")
        email_filename = "contact-audit" + "@" + "example.org.md"
        _write_text(os.path.join(root, email_filename), "# Clean body\n")
        proc = _run_audit("--root", root)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn(f"{email_filename}:0: FORBIDDEN_FILENAME:", proc.stderr)
        self.assertIn("path contains email-like pattern", proc.stderr)

    def test_negative_unignored_sqlite3_is_audited_while_sqlite_is_excluded(self) -> None:
        root_bin = self._case_dir("sqlite3-binary")
        _write_bytes(os.path.join(root_bin, "demo.sqlite"), b"\x00\xff")
        _write_bytes(os.path.join(root_bin, "candidate.sqlite3"), b"\x00\xff")
        proc_bin = _run_audit("--root", root_bin)
        self.assertNotEqual(proc_bin.returncode, 0)
        self.assertIn("candidate.sqlite3:0: NON_UTF8:", proc_bin.stderr)
        self.assertNotIn("demo.sqlite", proc_bin.stderr)

        root_txt = self._case_dir("sqlite3-text")
        _write_bytes(os.path.join(root_txt, "demo.sqlite"), b"\x00\xff")
        _write_text(os.path.join(root_txt, "candidate.sqlite3"), "leak " + ("ur" + "ia"))
        proc_txt = _run_audit("--root", root_txt)
        self.assertNotEqual(proc_txt.returncode, 0)
        self.assertIn("candidate.sqlite3:1: NO_TRAILING_NEWLINE:", proc_txt.stderr)
        self.assertIn("candidate.sqlite3:1: FORBIDDEN_TERM:", proc_txt.stderr)
        self.assertNotIn("demo.sqlite", proc_txt.stderr)

    def test_negative_absolute_paths(self) -> None:
        bad_prefixes = (
            "/Us" + "ers/alice/proj",
            "/ho" + "me/bob/proj",
            "/opt/" + "local/private/demo",
            "/opt/" + "homebrew/bin/python3",
            "/var/" + "folders/xx/yy/tmp",
            "/private/" + "var/folders/xx",
            "/sr" + "v/example-private/demo",
            "/ro" + "ot/.ssh/config",
            "/Vol" + "umes/WorkDrive/repo",
            "/mn" + "t/data/repo",
            "/med" + "ia/usb/backup",
        )
        for idx, prefix in enumerate(bad_prefixes):
            root = self._case_dir(f"abs-{idx}")
            _write_text(os.path.join(root, "cfg.txt"), f"path={prefix}\n")
            proc = _run_audit("--root", root)
            self.assertNotEqual(proc.returncode, 0, f"expected failure for {prefix!r}")
            self.assertIn("cfg.txt:1: ABS_PATH:", proc.stderr)

    def test_negative_email_rejected(self) -> None:
        root = self._case_dir("email")
        bad_email = "dev.user" + "@" + "corp.example.com"
        _write_text(os.path.join(root, "notes.md"), f"contact {bad_email}\n")
        proc = _run_audit("--root", root)
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("notes.md:1: EMAIL:", proc.stderr)

    def test_negative_disallowed_urls_rejected(self) -> None:
        bad_urls = (
            "https" + "://example.com/path",
            "http" + "://internal.local/api",
            _WHITELIST_URL + "/issues",
            "https" + "://github.com/" + _AUTHOR + "/other-repo",
        )
        for idx, url in enumerate(bad_urls):
            root = self._case_dir(f"url-{idx}")
            _write_text(os.path.join(root, "links.md"), f"see {url}\n")
            proc = _run_audit("--root", root)
            self.assertNotEqual(proc.returncode, 0, f"expected failure for {url!r}")
            self.assertIn("links.md:1: DISALLOWED_URL:", proc.stderr)

    def test_negative_author_handle_outside_license_and_whitelist_url(self) -> None:
        root1 = self._case_dir("author-plain")
        _write_text(os.path.join(root1, "README.md"), f"Maintained by {_AUTHOR}.\n")
        proc1 = _run_audit("--root", root1)
        self.assertNotEqual(proc1.returncode, 0)
        self.assertIn("README.md:1: DISALLOWED_AUTHOR:", proc1.stderr)

        root2 = self._case_dir("author-mixed-line")
        _write_text(
            os.path.join(root2, "README.md"),
            f"Use {_WHITELIST_URL} created by {_AUTHOR}.\n",
        )
        proc2 = _run_audit("--root", root2)
        self.assertNotEqual(proc2.returncode, 0)
        self.assertIn("README.md:1: DISALLOWED_AUTHOR:", proc2.stderr)

        root3 = self._case_dir("author-nested-license")
        _write_text(os.path.join(root3, "sub", "LICENSE"), f"Author {_AUTHOR}\n")
        proc3 = _run_audit("--root", root3)
        self.assertNotEqual(proc3.returncode, 0)
        self.assertIn("sub/LICENSE:1: DISALLOWED_AUTHOR:", proc3.stderr)

    def test_negative_file_format_bom_crlf_and_missing_eof_newline(self) -> None:
        root_bom = self._case_dir("fmt-bom")
        _write_bytes(os.path.join(root_bom, "bom.txt"), b"\xef\xbb\xbfhello\n")
        p_bom = _run_audit("--root", root_bom)
        self.assertNotEqual(p_bom.returncode, 0)
        self.assertIn("bom.txt:1: UTF8_BOM:", p_bom.stderr)

        root_crlf = self._case_dir("fmt-crlf")
        _write_bytes(os.path.join(root_crlf, "crlf.txt"), b"line1\r\nline2\n")
        p_crlf = _run_audit("--root", root_crlf)
        self.assertNotEqual(p_crlf.returncode, 0)
        self.assertIn("crlf.txt:1: CRLF_OR_CR:", p_crlf.stderr)

        root_no_lf = self._case_dir("fmt-no-lf")
        _write_bytes(os.path.join(root_no_lf, "nolf.txt"), b"line1\nline2")
        p_no_lf = _run_audit("--root", root_no_lf)
        self.assertNotEqual(p_no_lf.returncode, 0)
        self.assertIn("nolf.txt:2: NO_TRAILING_NEWLINE:", p_no_lf.stderr)

    def test_negative_private_key_and_secret_prefixes(self) -> None:
        secrets = (
            ("SECRET_KEY", "-----BEG" + "IN RSA PRIVATE KEY-----"),
            ("SECRET_TOKEN", "gh" + "p_" + "AbCdEf1234567890"),
            ("SECRET_TOKEN", "github_" + "pat_" + "11AABBCCDD"),
            ("SECRET_TOKEN", "s" + "k-" + "AbCdEfGhIjKlMnOpQrSt"),
            ("SECRET_TOKEN", "AK" + "IA" + "0123456789ABCDEF"),
            ("SECRET_TOKEN", "AI" + "za" + "0123456789abcdef0123456789abcdef012"),
        )
        for idx, (rule, payload) in enumerate(secrets):
            root = self._case_dir(f"secret-{idx}")
            _write_text(os.path.join(root, "key.txt"), f"{payload}\n")
            proc = _run_audit("--root", root)
            self.assertNotEqual(proc.returncode, 0)
            self.assertIn(f"key.txt:1: {rule}:", proc.stderr)

    def test_negative_forbidden_existing_paths(self) -> None:
        forbidden_relpaths = (
            "know" + "ledge/readme.md",
            "setup/" + "check-lib/check.py",
            "setup/" + "query-lib/q.py",
            "setup/" + "review-lib/r.py",
            "docs/" + "superpowers/spec.md",
            "arch" + "ive/old.md",
            "setup/rag-lib/profiles/" + "ga" + "s.profile.json",
            "setup/rag-lib/tests/" + "test_rag_" + "ga" + "s_compat.py",
            "setup/rag-lib/tests/" + "guard_protected_" + "paths.sh",
        )
        for idx, rel in enumerate(forbidden_relpaths):
            root = self._case_dir(f"forb-path-{idx}")
            _write_text(os.path.join(root, rel.replace("/", os.sep)), "# clean\n")
            proc = _run_audit("--root", root)
            self.assertNotEqual(proc.returncode, 0, f"expected failure for {rel}")
            self.assertIn(":0: FORBIDDEN_PATH:", proc.stderr)

    def test_paths_option_scopes_audit(self) -> None:
        root = self._case_dir("scoped")
        _write_text(os.path.join(root, "allowed", "ok.md"), "# Clean\n")
        _write_text(
            os.path.join(root, "ignored", "bad.md"),
            "leak " + ("ur" + "ia") + "\n",
        )
        _write_text(os.path.join(root, "know" + "ledge", "doc.md"), "# Legacy\n")

        p_ok = _run_audit("--root", root, "--paths", "allowed")
        self.assertEqual(p_ok.returncode, 0, p_ok.stderr)

        p_bad = _run_audit("--root", root, "--paths", "ignored")
        self.assertNotEqual(p_bad.returncode, 0)
        self.assertIn("ignored/bad.md:1: FORBIDDEN_TERM:", p_bad.stderr)

    def test_negative_git_history_corp_email_and_bad_message(self) -> None:
        root = self._case_dir("git-bad")
        home_dir = self._case_dir("git-bad-home")
        env = _isolated_git_env(home_dir)
        _write_text(os.path.join(root, "README.md"), "# Clean\n")
        subprocess.run(["git", "-C", root, "init", "-q"], env=env, check=True)
        bad_corp = "chung" + "yo"
        git_cfg = [
            "-c",
            "user.name=dev",
            "-c",
            "user.email=" + "dev" + "@" + bad_corp + ".com.tw",
            "-c",
            "commit.gpgsign=false",
        ]
        subprocess.run(["git", "-C", root, *git_cfg, "add", "-A"], env=env, check=True)
        subprocess.run(
            [
                "git",
                "-C",
                root,
                *git_cfg,
                "commit",
                "-q",
                "-m",
                "bad path " + ("/Us" + "ers/dev/repo"),
            ],
            env=env,
            check=True,
        )

        proc = _run_audit("--root", root, "--git-history")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("GIT_IDENTITY_CORP", proc.stderr)
        self.assertIn("GIT_IDENTITY_EMAIL", proc.stderr)
        self.assertIn("ABS_PATH", proc.stderr)

    def test_negative_git_history_author_handle_in_message_rejected(self) -> None:
        root = self._case_dir("git-msg-author")
        home_dir = self._case_dir("git-msg-author-home")
        env = _isolated_git_env(home_dir)
        _write_text(os.path.join(root, "README.md"), "# Clean\n")
        subprocess.run(["git", "-C", root, "init", "-q"], env=env, check=True)
        git_cfg = [
            "-c",
            "user.name=maintainer",
            "-c",
            "user.email=" + "someone@" + "users.noreply.github.com",
            "-c",
            "commit.gpgsign=false",
        ]
        subprocess.run(["git", "-C", root, *git_cfg, "add", "-A"], env=env, check=True)
        subprocess.run(
            [
                "git",
                "-C",
                root,
                *git_cfg,
                "commit",
                "-q",
                "-m",
                f"feat: authored by {_AUTHOR}",
            ],
            env=env,
            check=True,
        )

        proc = _run_audit("--root", root, "--git-history")
        self.assertNotEqual(proc.returncode, 0)
        self.assertIn("DISALLOWED_AUTHOR", proc.stderr)

    def test_negative_git_history_random_gmail_and_unapproved_domains_rejected(
        self,
    ) -> None:
        bad_emails = (
            "random.person@" + "gmail.com",
            "dev@" + "outlook.com",
        )
        for idx, bad_email in enumerate(bad_emails):
            root = self._case_dir(f"git-bad-email-{idx}")
            home_dir = self._case_dir(f"git-bad-email-home-{idx}")
            env = _isolated_git_env(home_dir)
            _write_text(os.path.join(root, "README.md"), "# Clean\n")
            subprocess.run(["git", "-C", root, "init", "-q"], env=env, check=True)
            git_cfg = [
                "-c",
                "user.name=contributor",
                "-c",
                f"user.email={bad_email}",
                "-c",
                "commit.gpgsign=false",
            ]
            subprocess.run(["git", "-C", root, *git_cfg, "add", "-A"], env=env, check=True)
            subprocess.run(
                ["git", "-C", root, *git_cfg, "commit", "-q", "-m", "chore: clean msg"],
                env=env,
                check=True,
            )

            proc = _run_audit("--root", root, "--git-history")
            self.assertNotEqual(proc.returncode, 0, f"expected failure for {bad_email!r}")
            self.assertIn("GIT_IDENTITY_EMAIL", proc.stderr)


if __name__ == "__main__":
    unittest.main()
