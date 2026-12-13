"""Unit tests for profile.schema.json, profiles, and ragcore.profile (M2)."""

from __future__ import annotations

import copy
import json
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

from ragcore import contracts, minischema, profile  # noqa: E402

RAG_LIB_DIR = os.path.join(REPO_ROOT, "setup", "rag-lib")
PROFILE_SCHEMA_PATH = os.path.join(RAG_LIB_DIR, "profile.schema.json")
STARTER_PROFILE_PATH = os.path.join(RAG_LIB_DIR, "profiles", "starter.profile.json")
FIXTURES_PROFILES_DIR = os.path.join(RAG_LIB_DIR, "fixtures", "profiles")


class TestProfileSchemaAndBuiltins(unittest.TestCase):
    def test_profile_schema_passes_minischema_check_shape(self) -> None:
        with open(PROFILE_SCHEMA_PATH, "r", encoding="utf-8") as handle:
            raw_text = handle.read()
        self.assertNotIn("$schema", raw_text)
        self.assertIsNone(re.search("https?" + "://", raw_text))
        schema = json.loads(raw_text)
        self.assertEqual(minischema.check_shape(schema), [])

    def test_starter_profile_matches_schema(self) -> None:
        with open(PROFILE_SCHEMA_PATH, "r", encoding="utf-8") as handle:
            schema = json.load(handle)
        with open(STARTER_PROFILE_PATH, "r", encoding="utf-8") as handle:
            starter_raw = json.load(handle)
        self.assertEqual(minischema.validate(schema, starter_raw), [])

        starter = profile.load_profile("starter")
        self.assertEqual(starter, starter_raw)
        self.assertEqual(starter["project_id"], "starter")
        self.assertEqual(starter["profile_version"], 1)
        self.assertEqual(starter["knowledge_roots"], ["docs"])
        self.assertEqual(
            starter["document_types"], ["adr", "decision", "runbook", "guide"]
        )
        self.assertEqual(starter["owners"], ["maintainer", "tech-lead"])
        self.assertEqual(starter["doc_id_pattern"], "^[a-z0-9][a-z0-9-]*$")
        self.assertEqual(starter["chunking"]["fenced_entry_langs"], ["decision"])
        self.assertEqual(
            starter["config_binding"],
            {
                "file": "~/.rag-harness.json",
                "docs_path_key": "kb_path",
                "repo_path_key": "harness_path",
            },
        )

    def test_custom_profiles_load_and_support_multi_project(self) -> None:
        acme_path = os.path.join(FIXTURES_PROFILES_DIR, "acme-notes.profile.json")
        beta_path = os.path.join(FIXTURES_PROFILES_DIR, "beta-ops.profile.json")

        acme = profile.load_profile(acme_path)
        beta = profile.load_profile(beta_path)

        self.assertEqual(acme["project_id"], "acme-notes")
        self.assertEqual(acme["owners"], ["acme-team", "acme-lead"])
        self.assertEqual(acme["doc_id_pattern"], "^ACME-[0-9]{3}$")
        self.assertEqual(acme["document_types"], ["adr", "runbook", "note"])
        self.assertIn("superseded", acme["statuses"])

        self.assertEqual(beta["project_id"], "beta-ops")
        self.assertEqual(beta["approved_status"], "published")
        self.assertNotEqual(acme["project_id"], beta["project_id"])
        self.assertNotEqual(acme["owners"], beta["owners"])
        self.assertNotEqual(acme["document_types"], beta["document_types"])


class TestFrontmatterValidation(unittest.TestCase):
    def setUp(self) -> None:
        self.starter = profile.load_profile("starter")
        self.acme = profile.load_profile(
            os.path.join(FIXTURES_PROFILES_DIR, "acme-notes.profile.json")
        )
        self.beta = profile.load_profile(
            os.path.join(FIXTURES_PROFILES_DIR, "beta-ops.profile.json")
        )

    def test_valid_frontmatter_and_unknown_keys_allowed(self) -> None:
        starter_fm = {
            "harness_type": "rule",
            "title": "測試決策",
            "doc_id": "mod01-decisions",
            "document_type": "decision",
            "status": "draft",
            "owner": "maintainer",
            "sources": [],
            "supersedes": [],
            "last_verified": "2026-10-01",
            "sensitivity": "internal",
            "unknown_extra_key": "must-be-ignored",
            "another_custom_dict": {"nested": [1, 2]},
        }
        self.assertEqual(profile.validate_frontmatter(self.starter, starter_fm), [])

        acme_fm = {
            "title": "Use SQLite FTS5",
            "doc_id": "ACME-001",
            "document_type": "adr",
            "status": "superseded",
            "owner": "acme-team",
            "custom_tag": "architecture",
        }
        self.assertEqual(profile.validate_frontmatter(self.acme, acme_fm), [])

        beta_fm = {
            "title": "Restart Playbook",
            "doc_id": "BETA-API-01",
            "document_type": "playbook",
            "status": "published",
            "owner": "beta-sre",
            "service": "api-gateway",
            "extra_metric": 99,
        }
        self.assertEqual(profile.validate_frontmatter(self.beta, beta_fm), [])

    def test_frontmatter_violations_include_field_and_no_abs_paths(self) -> None:
        bad_fm = {
            "title": "   ",
            "doc_id": "bad_id",
            "document_type": "not-a-type",
            "status": "invalid-status",
            "owner": "stranger",
        }
        errs = profile.validate_frontmatter(self.acme, bad_fm)
        self.assertGreaterEqual(len(errs), 5)
        joined = "\n".join(errs)
        for field_name in ("title", "doc_id", "document_type", "status", "owner"):
            self.assertIn(field_name, joined)
        for err in errs:
            self.assertTrue(err.startswith("PROFILE_VIOLATION:"))
            self.assertNotIn(REPO_ROOT, err)
            self.assertNotIn("/tmp/", err)
            self.assertNotIn("/private/", err)
            self.assertNotIn(os.path.expanduser("~"), err)

        # Deterministic ordering on repeated calls
        self.assertEqual(errs, profile.validate_frontmatter(self.acme, bad_fm))

        # Missing required fields
        missing_errs = profile.validate_frontmatter(self.acme, {"doc_id": "ACME-001"})
        self.assertEqual(
            [e for e in missing_errs if "missing required field" in e],
            [
                "PROFILE_VIOLATION: missing required field 'title'",
                "PROFILE_VIOLATION: missing required field 'document_type'",
                "PROFILE_VIOLATION: missing required field 'status'",
                "PROFILE_VIOLATION: missing required field 'owner'",
            ],
        )

        # Non-dict frontmatter and non-string doc_id / trailing newline
        self.assertEqual(
            profile.validate_frontmatter(self.acme, ["not", "dict"]),
            ["PROFILE_VIOLATION: frontmatter must be an object"],
        )
        newline_errs = profile.validate_frontmatter(
            self.acme,
            {
                "title": "ok",
                "doc_id": "ACME-001\n",
                "document_type": "adr",
                "status": "draft",
                "owner": "acme-team",
            },
        )
        self.assertEqual(len(newline_errs), 1)
        self.assertIn("doc_id", newline_errs[0])

        int_errs = profile.validate_frontmatter(
            self.acme,
            {
                "title": "ok",
                "doc_id": 123,
                "document_type": "adr",
                "status": "draft",
                "owner": "acme-team",
            },
        )
        self.assertEqual(len(int_errs), 1)
        self.assertIn("doc_id", int_errs[0])

    def test_frontmatter_violations_never_echo_path_values(self) -> None:
        path_markers = [
            ("/private/audit-marker", ("/private/audit-marker", "/private/")),
            (r"C:\private\audit-marker\doc.md", (r"C:\private", "audit-marker", "\\")),
            ("nested/dir/audit-marker", ("nested/dir/audit-marker", "audit-marker", "/")),
        ]
        for bad_val, forbidden_fragments in path_markers:
            fm = {
                "title": "Use SQLite FTS5",
                "doc_id": bad_val,
                "owner": bad_val,
                "document_type": bad_val,
                "status": bad_val,
            }
            errs = profile.validate_frontmatter(self.acme, fm)
            self.assertEqual(len(errs), 4)
            joined = "\n".join(errs)
            for field_name in ("doc_id", "owner", "document_type", "status"):
                self.assertIn(field_name, joined)
            for err in errs:
                self.assertTrue(err.startswith("PROFILE_VIOLATION:"))
                self.assertNotIn(bad_val, err)
                for fragment in forbidden_fragments:
                    self.assertNotIn(fragment, err)


class TestProfileNegativeCases(unittest.TestCase):
    def setUp(self) -> None:
        self.scratch = _rag_testutil.scratch_dir("test-profile-neg")
        self.base_profile = profile.load_profile("starter")

    def tearDown(self) -> None:
        if os.path.exists(self.scratch):
            shutil.rmtree(self.scratch)

    def _write_profile(self, name: str, data: object) -> str:
        path = os.path.join(self.scratch, name)
        with open(path, "w", encoding="utf-8", newline="\n") as handle:
            if isinstance(data, str):
                handle.write(data)
            else:
                json.dump(data, handle)
        return path

    def test_unknown_builtin_and_missing_file_raise_profile_unknown(self) -> None:
        for bad_name in ("nonexistent-profile", "", "../starter", "."):
            with self.assertRaises(contracts.RagError) as ctx:
                profile.load_profile(bad_name)
            self.assertEqual(ctx.exception.code, "PROFILE_UNKNOWN")
            self.assertEqual(ctx.exception.exit_code, 4)

        missing_abs = os.path.join(self.scratch, "does-not-exist.profile.json")
        with self.assertRaises(contracts.RagError) as ctx:
            profile.load_profile(missing_abs)
        self.assertEqual(ctx.exception.code, "PROFILE_UNKNOWN")
        self.assertEqual(ctx.exception.exit_code, 4)
        self.assertNotIn(self.scratch, str(ctx.exception))
        self.assertNotIn(self.scratch, ctx.exception.format_stderr())

        with self.assertRaises(contracts.RagError) as ctx:
            profile.load_profile("/private/nonexistent/foo.profile.json")
        self.assertEqual(ctx.exception.code, "PROFILE_UNKNOWN")
        self.assertEqual(ctx.exception.exit_code, 4)
        self.assertNotIn("/private/nonexistent", str(ctx.exception))
        self.assertNotIn("/private/nonexistent", ctx.exception.format_stderr())

        with self.assertRaises(contracts.RagError) as ctx:
            profile.load_profile(r"C:\private\nonexistent\foo.profile.json")
        self.assertEqual(ctx.exception.code, "PROFILE_UNKNOWN")
        self.assertEqual(ctx.exception.exit_code, 4)
        self.assertNotIn("C:", str(ctx.exception))
        self.assertNotIn("nonexistent", str(ctx.exception))

    def test_broken_json_raises_profile_invalid_without_abs_path(self) -> None:
        bad_json_path = self._write_profile("broken.profile.json", "{not-json")
        with self.assertRaises(contracts.RagError) as ctx:
            profile.load_profile(bad_json_path)
        self.assertEqual(ctx.exception.code, "PROFILE_INVALID")
        self.assertEqual(ctx.exception.exit_code, 4)
        self.assertNotIn(self.scratch, str(ctx.exception))

    def test_missing_required_fields_rejected(self) -> None:
        for required_key in (
            "profile_version",
            "project_id",
            "display_name",
            "knowledge_roots",
            "doc_globs",
            "exclude_globs",
            "owners",
            "doc_id_pattern",
            "document_types",
            "statuses",
            "inactive_statuses",
            "approved_status",
            "draft_status",
            "required_frontmatter",
            "hashable_source_kinds",
        ):
            mutated = copy.deepcopy(self.base_profile)
            del mutated[required_key]
            errs = profile.validate_profile(mutated)
            self.assertTrue(errs, f"expected error when removing {required_key}")

            bad_path = self._write_profile(f"missing-{required_key}.profile.json", mutated)
            with self.assertRaises(contracts.RagError) as ctx:
                profile.load_profile(bad_path)
            self.assertEqual(ctx.exception.code, "PROFILE_INVALID")
            self.assertEqual(ctx.exception.exit_code, 4)

    def test_invalid_regex_patterns_rejected(self) -> None:
        bad_doc_id = copy.deepcopy(self.base_profile)
        bad_doc_id["doc_id_pattern"] = "[unclosed"
        errs = profile.validate_profile(bad_doc_id)
        self.assertTrue(any("doc_id_pattern" in e for e in errs))
        p1 = self._write_profile("bad-regex.profile.json", bad_doc_id)
        with self.assertRaises(contracts.RagError) as ctx:
            profile.load_profile(p1)
        self.assertEqual(ctx.exception.code, "PROFILE_INVALID")
        self.assertEqual(ctx.exception.exit_code, 4)

        bad_deny = copy.deepcopy(self.base_profile)
        bad_deny["deny_patterns"] = ["(unclosed"]
        errs_deny = profile.validate_profile(bad_deny)
        self.assertTrue(any("deny_patterns" in e for e in errs_deny))

    def test_invalid_project_id_and_status_semantics_rejected(self) -> None:
        for bad_pid in ("STARTER", "bad_id", "-leading", "trailing-", ""):
            mutated = copy.deepcopy(self.base_profile)
            mutated["project_id"] = bad_pid
            errs = profile.validate_profile(mutated)
            self.assertTrue(errs, f"expected project_id error for {bad_pid!r}")

        bad_approved = copy.deepcopy(self.base_profile)
        bad_approved["approved_status"] = "nonexistent"
        self.assertTrue(profile.validate_profile(bad_approved))

        same_status = copy.deepcopy(self.base_profile)
        same_status["draft_status"] = same_status["approved_status"]
        self.assertTrue(profile.validate_profile(same_status))

        # Absolute knowledge_roots must fail schema pattern
        abs_root = copy.deepcopy(self.base_profile)
        abs_root["knowledge_roots"] = ["/abs/knowledge"]
        self.assertTrue(profile.validate_profile(abs_root))

    def test_error_diagnostics_never_leak_path_marker(self) -> None:
        marker = "/private/audit-marker"

        # (a) required_frontmatter containing a path marker
        bad_req = copy.deepcopy(self.base_profile)
        bad_req["required_frontmatter"] = list(bad_req["required_frontmatter"]) + [marker]
        req_errs = profile.validate_profile(bad_req)
        self.assertTrue(req_errs)
        for err in req_errs:
            self.assertNotIn(marker, err)

        fm_errs = profile.validate_frontmatter(bad_req, {})
        self.assertIn(
            "PROFILE_VIOLATION: missing required field '<invalid-field-name>'",
            fm_errs,
        )
        for err in fm_errs:
            self.assertNotIn(marker, err)

        # (b) profile dict with unknown additional property containing a path marker
        bad_extra = copy.deepcopy(self.base_profile)
        bad_extra[marker] = 1
        extra_errs = profile.validate_profile(bad_extra)
        self.assertIn("/: additional property not allowed", extra_errs)
        for err in extra_errs:
            self.assertNotIn(marker, err)

        extra_path = self._write_profile("extra-prop.profile.json", bad_extra)
        with self.assertRaises(contracts.RagError) as extra_ctx:
            profile.load_profile(extra_path)
        self.assertEqual(extra_ctx.exception.code, "PROFILE_INVALID")
        self.assertNotIn(marker, str(extra_ctx.exception))
        self.assertNotIn(marker, extra_ctx.exception.format_stderr())

        # (c) invalid doc_id_pattern regex embedding a path marker
        bad_regex = copy.deepcopy(self.base_profile)
        bad_regex["doc_id_pattern"] = f"(?P<{marker}>a)"
        regex_errs = profile.validate_profile(bad_regex)
        self.assertIn("/doc_id_pattern: invalid regex", regex_errs)
        for err in regex_errs:
            self.assertNotIn(marker, err)

        regex_path = self._write_profile("bad-group-regex.profile.json", bad_regex)
        with self.assertRaises(contracts.RagError) as regex_ctx:
            profile.load_profile(regex_path)
        self.assertEqual(regex_ctx.exception.code, "PROFILE_INVALID")
        self.assertNotIn(marker, str(regex_ctx.exception))
        self.assertNotIn(marker, regex_ctx.exception.format_stderr())

        with self.assertRaises(contracts.RagError) as fm_regex_ctx:
            profile.validate_frontmatter(bad_regex, {})
        self.assertEqual(fm_regex_ctx.exception.code, "PROFILE_INVALID")
        self.assertNotIn(marker, str(fm_regex_ctx.exception))


class TestM2Hygiene(unittest.TestCase):
    def test_m2_deliverables_utf8_lf_no_bom_no_url_or_email(self) -> None:
        targets = [
            os.path.join(RAG_LIB_DIR, "ragcore", "contracts.py"),
            os.path.join(RAG_LIB_DIR, "ragcore", "profile.py"),
            os.path.join(RAG_LIB_DIR, "profile.schema.json"),
            STARTER_PROFILE_PATH,
            os.path.join(FIXTURES_PROFILES_DIR, "acme-notes.profile.json"),
            os.path.join(FIXTURES_PROFILES_DIR, "beta-ops.profile.json"),
            os.path.join(TESTS_DIR, "test_rag_contracts.py"),
            os.path.join(TESTS_DIR, "test_rag_profile.py"),
        ]
        contracts_md = os.path.join(RAG_LIB_DIR, "CONTRACTS.md")
        if os.path.isfile(contracts_md):
            targets.append(contracts_md)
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
