"""YAML 子集 parser（stdlib only）。支援：兩空格縮排、key: value、純量、"..."、null、int、bool、
flow list [a, b]、block list（- 純量 / - key: value 開頭的 map）、巢狀 map、行首 # 註解。"""
import re

class YamlError(Exception):
    def __init__(self, message, line):
        super().__init__(f"line {line}: {message}")
        self.message = message
        self.line = line

_KEY = re.compile(r'^([A-Za-z_][A-Za-z0-9_]*):(?:\s+(.*))?$')

def _scalar(tok, line):
    tok = tok.strip()
    if tok == "":
        raise YamlError("empty scalar", line)
    if tok.startswith('"'):
        if not tok.endswith('"') or len(tok) < 2:
            raise YamlError("unterminated quoted string", line)
        body = tok[1:-1]
        out, i = [], 0
        while i < len(body):
            ch = body[i]
            if ch == "\\":
                if i + 1 >= len(body) or body[i + 1] not in '"\\':
                    raise YamlError("bad escape", line)
                out.append(body[i + 1]); i += 2
            elif ch == '"':
                raise YamlError("unescaped quote", line)
            else:
                out.append(ch); i += 1
        return "".join(out)
    if tok == "null": return None
    if tok == "true": return True
    if tok == "false": return False
    if re.fullmatch(r"-?(0|[1-9][0-9]*)", tok): return int(tok)
    if tok[0] in "[]{}&*!|>%@`'" or tok.endswith(":"):
        raise YamlError(f"unsupported scalar {tok!r}", line)
    return tok

def _flow_list(tok, line):
    inner = tok[1:-1].strip()
    if inner == "": return []
    parts = []
    buf = []
    in_quotes = False
    i = 0
    while i < len(inner):
        ch = inner[i]
        if ch == '"':
            in_quotes = not in_quotes
            buf.append(ch)
            i += 1
        elif ch == "\\" and in_quotes and i + 1 < len(inner):
            buf.append(ch)
            buf.append(inner[i + 1])
            i += 2
        elif ch == "," and not in_quotes:
            parts.append("".join(buf))
            buf = []
            i += 1
        else:
            buf.append(ch)
            i += 1
    parts.append("".join(buf))
    return [_scalar(p, line) for p in parts]

def parse(text):
    lines = text.split("\n")
    items = []  # (indent, content, lineno)
    for n, raw in enumerate(lines, 1):
        if "\t" in raw[:len(raw) - len(raw.lstrip())]:
            raise YamlError("tab indentation", n)
        s = raw.rstrip()
        if s.strip() == "" or s.lstrip().startswith("#"):
            continue
        indent = len(s) - len(s.lstrip(" "))
        if indent % 2:
            raise YamlError("indent must be multiple of 2", n)
        items.append((indent, s.strip(), n))
    pos = [0]

    def parse_map(indent):
        d = {}
        while pos[0] < len(items):
            ind, c, n = items[pos[0]]
            if ind < indent: break
            if ind > indent: raise YamlError("unexpected indent", n)
            m = _KEY.match(c)
            if not m: raise YamlError(f"expected key: value, got {c!r}", n)
            key, val = m.group(1), m.group(2)
            if key in d: raise YamlError(f"duplicate key {key}", n)
            pos[0] += 1
            if val is None or val == "":
                if pos[0] < len(items) and items[pos[0]][0] > indent:
                    nind, nc, _ = items[pos[0]]
                    d[key] = parse_list(nind) if nc.startswith("- ") or nc == "-" else parse_map(nind)
                else:
                    raise YamlError(f"key {key} has no value", n)
            elif val.startswith("["):
                if not val.endswith("]"): raise YamlError("bad flow list", n)
                d[key] = _flow_list(val, n)
            else:
                d[key] = _scalar(val, n)
        return d

    def parse_list(indent):
        out = []
        while pos[0] < len(items):
            ind, c, n = items[pos[0]]
            if ind < indent: break
            if ind > indent: raise YamlError("unexpected indent", n)
            if c == "-": raise YamlError("empty list item", n)
            if not c.startswith("- "): raise YamlError("expected list item", n)
            body = c[2:]
            m = _KEY.match(body)
            if m:
                # 把 "- key: value" 視為縮排 indent+2 的 map 第一行
                items[pos[0]] = (indent + 2, body, n)
                out.append(parse_map(indent + 2))
            else:
                pos[0] += 1
                out.append(_flow_list(body, n) if body.startswith("[") else _scalar(body, n))
        return out

    if not items: return {}
    if items[0][0] != 0: raise YamlError("top level must not be indented", items[0][2])
    result = parse_map(0)
    if pos[0] != len(items): raise YamlError("trailing content", items[pos[0]][2])
    return result
