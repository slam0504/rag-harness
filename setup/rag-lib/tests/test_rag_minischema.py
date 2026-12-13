"""Unit tests for cohesive ragcore.minischema."""

from __future__ import annotations

import json
import os
import sys
import unittest

TESTS_DIR = os.path.dirname(os.path.abspath(__file__))
if TESTS_DIR not in sys.path:
    sys.path.insert(0, TESTS_DIR)

import _rag_testutil  # noqa: E402

REPO_ROOT = _rag_testutil.add_libs_to_path()

from ragcore import minischema as ms  # noqa: E402

PROFILE_SCHEMA_PATH = os.path.join(
    REPO_ROOT, "setup", "rag-lib", "profile.schema.json"
)

S = {
    "type": "object",
    "additionalProperties": False,
    "required": ["a"],
    "properties": {
        "a": {"type": "string", "pattern": "^x"},
        "b": {"type": ["string", "null"]},
        "n": {"type": "integer", "minimum": 1},
        "l": {
            "type": "array",
            "minItems": 1,
            "uniqueItems": True,
            "items": {"type": "string"},
        },
    },
    "allOf": [
        {"if": {"properties": {"a": {"const": "xx"}}}, "then": {"required": ["b"]}}
    ],
}


class TestMiniSchema(unittest.TestCase):
    def test_ok(self) -> None:
        self.assertEqual(ms.validate(S, {"a": "xy", "n": 2, "l": ["p"]}), [])

    def test_missing_required(self) -> None:
        self.assertIn("/: missing required a", ms.validate(S, {}))

    def test_pattern(self) -> None:
        self.assertIn("/a: pattern mismatch", ms.validate(S, {"a": "yx"}))

    def test_additional(self) -> None:
        self.assertIn("/: additional property z", ms.validate(S, {"a": "x", "z": 1}))

    def test_type_array_null(self) -> None:
        self.assertEqual(ms.validate(S, {"a": "x", "b": None}), [])

    def test_if_then(self) -> None:
        self.assertIn("/: missing required b", ms.validate(S, {"a": "xx"}))

    def test_unique_and_min(self) -> None:
        r = ms.validate(S, {"a": "x", "l": ["p", "p"], "n": 0})
        self.assertIn("/l: items not unique", r)
        self.assertIn("/n: below minimum", r)

    def test_not_and_enum(self) -> None:
        s = {"type": "string", "enum": ["a", "b"], "not": {"const": "b"}}
        self.assertEqual(ms.validate(s, "a"), [])
        self.assertIn("/: not-schema matched", ms.validate(s, "b"))
        self.assertIn("/: not in enum", ms.validate(s, "c"))

    def test_bool_is_not_integer(self) -> None:
        self.assertIn("/: type mismatch", ms.validate({"type": "integer"}, True))

    def test_const_mismatch(self) -> None:
        self.assertIn(
            "/kind: not const",
            ms.validate(
                {"type": "object", "properties": {"kind": {"const": "git_snapshot"}}},
                {"kind": "local_owner_doc"},
            ),
        )
        self.assertEqual(ms.validate({"const": "maintainer"}, "maintainer"), [])

    def test_length_bounds(self) -> None:
        s = {"type": "string", "minLength": 1, "maxLength": 3}
        self.assertIn("/: below minLength", ms.validate(s, ""))
        self.assertIn("/: above maxLength", ms.validate(s, "abcd"))
        self.assertEqual(ms.validate(s, "abc"), [])

    def test_anyof(self) -> None:
        s = {"anyOf": [{"type": "string"}, {"type": "null"}]}
        self.assertEqual(ms.validate(s, "x"), [])
        self.assertEqual(ms.validate(s, None), [])
        self.assertIn("/: anyOf failed", ms.validate(s, 5))

    def test_not_required_combo(self) -> None:
        s = {
            "type": "object",
            "not": {"anyOf": [{"required": ["path"]}, {"required": ["context"]}]},
        }
        self.assertEqual(ms.validate(s, {"step": "end"}), [])
        self.assertIn(
            "/: not-schema matched",
            ms.validate(s, {"step": "end", "path": "x"}),
        )

    def test_nested_pointer(self) -> None:
        s = {
            "type": "object",
            "properties": {
                "scope": {
                    "type": "object",
                    "properties": {"module": {"pattern": "^mod[0-9]{2}$"}},
                }
            },
        }
        self.assertIn(
            "/scope/module: pattern mismatch",
            ms.validate(s, {"scope": {"module": "bad"}}),
        )

    def test_check_shape_ok(self) -> None:
        self.assertEqual(ms.check_shape(S), [])
        with open(PROFILE_SCHEMA_PATH, encoding="utf-8") as f:
            schema = json.load(f)
        self.assertEqual(ms.check_shape(schema), [])

    def test_check_shape_rejects(self) -> None:
        cases = [
            {"type": "object", "properties": None},
            {"type": "strng"},
            {"required": "a"},
            {"allOf": {}},
            {"minimun": 1},
            {"pattern": "("},
            {"type": "object", "properties": {"x": {"type": "array", "items": 5}}},
        ]
        for s in cases:
            errs = ms.check_shape(s)
            self.assertTrue(errs, s)
            self.assertTrue(
                all(e.split(":", 1)[0].startswith("/") for e in errs), errs
            )


class SourceIdPattern(unittest.TestCase):
    """來源 id 允許 S 加兩位或三位數（S01～S999）；全為 0 的 S00、S000 不在範圍內。"""

    SCHEMA = {
        "type": "object",
        "additionalProperties": False,
        "required": ["id", "kind", "ref", "sha256", "role"],
        "properties": {
            "id": {"type": "string", "pattern": "^S(?!0+$)[0-9]{2,3}$"},
            "kind": {"const": "local_owner_doc"},
            "ref": {"type": "string", "minLength": 1},
            "sha256": {"type": "string", "pattern": "^[0-9a-f]{64}$"},
            "role": {"type": "string", "minLength": 1},
        },
    }

    def src(self, sid: str) -> dict[str, str]:
        return {
            "id": sid,
            "kind": "local_owner_doc",
            "ref": "doc_x.md",
            "sha256": "0" * 64,
            "role": "plan",
        }

    def test_two_and_three_digit_ids_accepted(self) -> None:
        for sid in ("S01", "S99", "S001", "S100", "S999"):
            self.assertEqual(ms.validate(self.SCHEMA, self.src(sid)), [], sid)

    def test_other_id_shapes_rejected(self) -> None:
        for sid in ("S1", "S1000", "s01", "S1a", "S00", "S000"):
            self.assertIn(
                "/id: pattern mismatch",
                ms.validate(self.SCHEMA, self.src(sid)),
                sid,
            )


if __name__ == "__main__":
    unittest.main()
