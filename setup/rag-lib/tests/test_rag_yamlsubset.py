"""Unit tests for cohesive ragcore.yamlsubset."""

from __future__ import annotations

import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

_rag_testutil.add_libs_to_path()

from ragcore import yamlsubset as y  # noqa: E402


class TestYamlSubset(unittest.TestCase):
    def test_scalars(self) -> None:
        d = y.parse('a: hello\nb: "q \\"x\\""\nc: null\nd: 12\ne: true\nf: "2026-09-04"\n')
        self.assertEqual(
            d,
            {"a": "hello", "b": 'q "x"', "c": None, "d": 12, "e": True, "f": "2026-09-04"},
        )

    def test_flow_list(self) -> None:
        self.assertEqual(y.parse("s: [S01, S02]\nt: []\n"), {"s": ["S01", "S02"], "t": []})

    def test_block_list_of_maps(self) -> None:
        d = y.parse("sources:\n  - id: S01\n    kind: x\n  - id: S02\n    kind: y\n")
        self.assertEqual(
            d["sources"],
            [{"id": "S01", "kind": "x"}, {"id": "S02", "kind": "y"}],
        )

    def test_nested_map(self) -> None:
        self.assertEqual(
            y.parse("scope:\n  module: mod01\n  area: search\n"),
            {"scope": {"module": "mod01", "area": "search"}},
        )

    def test_comment_and_blank(self) -> None:
        self.assertEqual(y.parse("# c\na: 1\n\nb: 2\n"), {"a": 1, "b": 2})

    def test_bad_indent(self) -> None:
        with self.assertRaises(y.YamlError) as cm:
            y.parse("a:\n   b: 1\n")
        self.assertEqual(cm.exception.line, 2)

    def test_duplicate_key(self) -> None:
        with self.assertRaises(y.YamlError):
            y.parse("a: 1\na: 2\n")

    def test_tab_rejected(self) -> None:
        with self.assertRaises(y.YamlError):
            y.parse("a:\n\tb: 1\n")

    def test_flow_list_quoted_comma(self) -> None:
        self.assertEqual(
            y.parse('s: [S01, "a, b", "c\\"d"]\n'),
            {"s": ["S01", "a, b", 'c"d']},
        )

    def test_flow_list_bad(self) -> None:
        with self.assertRaises(y.YamlError):
            y.parse('s: [S01, "unterminated]\n')


if __name__ == "__main__":
    unittest.main()
