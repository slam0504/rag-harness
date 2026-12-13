"""Scaffold and cohesive package boundary tests for generic-rag (M1)."""

from __future__ import annotations

import os
import sys
import unittest
from unittest import mock

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()
import ragcore  # noqa: E402
from ragcore import minischema, sourceverify, yamlsubset  # noqa: E402


class TestRagScaffold(unittest.TestCase):
    def test_python_version_at_least_3_9(self) -> None:
        self.assertGreaterEqual(sys.version_info[:2], (3, 9))

    def test_ragcore_version_defined(self) -> None:
        self.assertTrue(hasattr(ragcore, "__version__"))
        self.assertIsInstance(ragcore.__version__, str)
        self.assertEqual(ragcore.__version__, "0.1.0")

    def test_fts5_available(self) -> None:
        self.assertTrue(_rag_testutil.fts5_available())

    def test_add_libs_to_path_only_injects_rag_lib_and_scratch_dir(self) -> None:
        self.assertEqual(REPO_ROOT, _rag_testutil.repo_root())
        expected_rag_lib = os.path.abspath(os.path.join(REPO_ROOT, "setup", "rag-lib"))
        self.assertIn(expected_rag_lib, [os.path.abspath(p) for p in sys.path])

        setup_dir = os.path.abspath(os.path.join(REPO_ROOT, "setup"))
        setup_entries = {
            os.path.abspath(p)
            for p in sys.path
            if p and os.path.abspath(p).startswith(setup_dir + os.sep)
        }
        self.assertTrue(
            all(
                p == expected_rag_lib or p.startswith(expected_rag_lib + os.sep)
                for p in setup_entries
            ),
            f"unexpected setup entries outside rag-lib in sys.path: {setup_entries}",
        )

        with mock.patch.object(sys, "path", []) as patched_path:
            ret = _rag_testutil.add_libs_to_path()
            self.assertEqual(ret, REPO_ROOT)
            self.assertEqual(
                [os.path.abspath(p) for p in patched_path], [expected_rag_lib]
            )

        created = _rag_testutil.scratch_dir("m1-probe")
        self.assertTrue(os.path.isdir(created))
        self.assertTrue(
            created.endswith(os.path.join("generic-rag", "m1-probe"))
            or "RAG_SCRATCH" in os.environ
        )

    def test_cohesive_ragcore_submodules_importable(self) -> None:
        ragcore_dir = os.path.abspath(
            os.path.join(REPO_ROOT, "setup", "rag-lib", "ragcore")
        )
        for mod in (yamlsubset, minischema, sourceverify):
            mod_file = os.path.abspath(getattr(mod, "__file__", ""))
            self.assertTrue(
                mod_file.startswith(ragcore_dir + os.sep),
                f"{mod.__name__} loaded from unexpected path: {mod_file}",
            )
        self.assertTrue(callable(yamlsubset.parse))
        self.assertTrue(callable(minischema.validate))
        self.assertTrue(callable(minischema.check_shape))
        self.assertTrue(callable(sourceverify.verify_source))

    def test_no_guard_protected_paths_script(self) -> None:
        self.assertFalse(
            os.path.exists(os.path.join(TESTS_DIR, "guard_protected_paths.sh"))
        )


if __name__ == "__main__":
    unittest.main()
