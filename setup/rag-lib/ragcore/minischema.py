"""mini JSON Schema 驗證器（子集），stdlib only。"""
import re

def _type_ok(t, v):
    if t == "object": return isinstance(v, dict)
    if t == "array": return isinstance(v, list)
    if t == "string": return isinstance(v, str)
    if t == "integer": return isinstance(v, int) and not isinstance(v, bool)
    if t == "number": return isinstance(v, (int, float)) and not isinstance(v, bool)
    if t == "boolean": return isinstance(v, bool)
    if t == "null": return v is None
    raise ValueError(f"unknown type {t}")

def validate(schema, value, path=""):
    errs = []
    p = path or "/"
    if "type" in schema:
        ts = schema["type"] if isinstance(schema["type"], list) else [schema["type"]]
        if not any(_type_ok(t, value) for t in ts):
            errs.append(f"{p}: type mismatch"); return errs
    if "const" in schema and value != schema["const"]:
        errs.append(f"{p}: not const")
    if "enum" in schema and value not in schema["enum"]:
        errs.append(f"{p}: not in enum")
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errs.append(f"{p}: pattern mismatch")
        if "minLength" in schema and len(value) < schema["minLength"]:
            errs.append(f"{p}: below minLength")
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errs.append(f"{p}: above maxLength")
    if isinstance(value, (int, float)) and not isinstance(value, bool):
        if "minimum" in schema and value < schema["minimum"]:
            errs.append(f"{p}: below minimum")
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errs.append(f"{p}: below minItems")
        if schema.get("uniqueItems"):
            seen = []
            for it in value:
                if it in seen: errs.append(f"{p}: items not unique"); break
                seen.append(it)
        if "items" in schema:
            for i, it in enumerate(value):
                errs += validate(schema["items"], it, f"{path}/{i}")
    if isinstance(value, dict):
        for r in schema.get("required", []):
            if r not in value: errs.append(f"{p}: missing required {r}")
        props = schema.get("properties", {})
        for k, v in value.items():
            if k in props:
                errs += validate(props[k], v, f"{path}/{k}")
            elif schema.get("additionalProperties") is False:
                errs.append(f"{p}: additional property {k}")
    if "not" in schema and not validate(schema["not"], value, path):
        errs.append(f"{p}: not-schema matched")
    for sub in schema.get("allOf", []):
        errs += validate(sub, value, path)
    if "anyOf" in schema and all(validate(sub, value, path) for sub in schema["anyOf"]):
        errs.append(f"{p}: anyOf failed")
    if "if" in schema:
        if not validate(schema["if"], value, path):
            errs += validate(schema.get("then", {}), value, path)
    return errs

_SHAPE_KEYS = {
    "type", "const", "enum", "pattern", "minLength", "maxLength", "minimum",
    "minItems", "uniqueItems", "items", "properties", "required",
    "additionalProperties", "not", "allOf", "anyOf", "if", "then", "$schema", "$id",
}
_SHAPE_TYPES = {"object", "array", "string", "integer", "number", "boolean", "null"}

def _join(path, seg):
    return path + str(seg) if path.endswith("/") else f"{path}/{seg}"

def check_shape(schema, path="/"):
    """遞迴驗證本模組理解的 schema 子集之「形狀」（非資料驗證）。回傳錯誤字串列表，空表合法。"""
    errs = []
    if not isinstance(schema, dict):
        return [f"{path}: not a schema object"]
    for k in schema:
        if k not in _SHAPE_KEYS:
            errs.append(f"{path}: unknown keyword {k}")
    if "type" in schema:
        t = schema["type"]
        if isinstance(t, str):
            if t not in _SHAPE_TYPES: errs.append(f"{path}: unknown type {t}")
        elif isinstance(t, list) and t and all(isinstance(x, str) and x in _SHAPE_TYPES for x in t):
            pass
        else:
            errs.append(f"{path}: type must be a string or non-empty list of known types")
    if "enum" in schema:
        e = schema["enum"]
        if not isinstance(e, list) or not e:
            errs.append(f"{path}: enum must be a non-empty list")
    if "pattern" in schema:
        pat = schema["pattern"]
        if not isinstance(pat, str):
            errs.append(f"{path}: pattern must be a string")
        else:
            try:
                re.compile(pat)
            except re.error:
                errs.append(f"{path}: pattern does not compile")
    for key in ("minLength", "maxLength", "minimum", "minItems"):
        if key in schema and (not isinstance(schema[key], int) or isinstance(schema[key], bool)):
            errs.append(f"{path}: {key} must be an int")
    for key in ("uniqueItems", "additionalProperties"):
        if key in schema and not isinstance(schema[key], bool):
            errs.append(f"{path}: {key} must be a bool")
    if "required" in schema:
        req = schema["required"]
        if not isinstance(req, list) or not all(isinstance(x, str) for x in req):
            errs.append(f"{path}: required must be a list of strings")
        elif len(set(req)) != len(req):
            errs.append(f"{path}: required has duplicate entries")
    if "properties" in schema:
        props = schema["properties"]
        if not isinstance(props, dict):
            errs.append(f"{path}: properties must be an object")
        else:
            for k, v in props.items():
                errs += check_shape(v, _join(_join(path, "properties"), k))
    for key in ("items", "not", "if", "then"):
        if key in schema:
            errs += check_shape(schema[key], _join(path, key))
    for key in ("allOf", "anyOf"):
        if key in schema:
            lst = schema[key]
            if not isinstance(lst, list) or not lst:
                errs.append(f"{path}: {key} must be a non-empty list")
            else:
                for i, sub in enumerate(lst):
                    errs += check_shape(sub, _join(_join(path, key), i))
    return errs
