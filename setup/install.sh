#!/usr/bin/env bash
# rag-harness installer: initialize local RAG index, install Claude/Codex skill symlinks,
# validate skills & hygiene (--check), and print workflow integration command.
# Usage:
#   bash setup/install.sh --init (--example | --profile <path> --kb <dir>) [--db <path>] [--home <dir>]
#   bash setup/install.sh --install [--home <dir>] [--example | --profile <path> --kb <dir>] [--db <path>]
#   bash setup/install.sh --uninstall [--home <dir>]
#   bash setup/install.sh --check [--root <dir>]
#   bash setup/install.sh --print-workflow-cmd [--home <dir>] [--db <path>]
#   bash setup/install.sh --help | -h
#
# Exit codes:
#   0  success
#   1  general runtime or preflight error
#   3  existing config file is unreadable or invalid JSON/schema
#   64 usage error
set -euo pipefail

HERE="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
ROOT="$(cd "${HERE}/.." && pwd -P)"

CONFIG_NAME=".rag-harness.json"
ROUTER_DIR="rag-harness-router"
HOME_DIR="${HOME:-}"

RAG_LIB_DIR="${ROOT}/setup/rag-lib"
RAG_PY="${RAG_LIB_DIR}/rag.py"
STARTER_PROFILE="${RAG_LIB_DIR}/profiles/starter.profile.json"
EXAMPLES_KB="${ROOT}/examples/knowledge"
AUDIT_HYGIENE_PY="${RAG_LIB_DIR}/tests/audit_hygiene.py"
WORKFLOW_URL="https://github.com/slam0504/workflow"

print_usage() {
  printf '%s\n' \
    "usage:" \
    "  install.sh --init (--example | --profile <path> --kb <dir>) [--db <path>] [--home <dir>]" \
    "  install.sh --install [--home <dir>] [--example | --profile <path> --kb <dir>] [--db <path>]" \
    "  install.sh --uninstall [--home <dir>]" \
    "  install.sh --check [--root <dir>]" \
    "  install.sh --print-workflow-cmd [--home <dir>] [--db <path>]" \
    "  install.sh --help | -h"
}

usage_error() {
  exit 64
}

mask_cli_token() {
  local tok="${1}"
  if [[ "${tok}" == *"/"* || "${tok}" == *"\\"* || "${tok}" == *":"* ]]; then
    printf '%s\n' "<path>"
  elif [[ "${tok}" != *$'\n'* && "${tok}" != *$'\r'* && "${tok}" =~ ^--?[A-Za-z0-9][A-Za-z0-9_-]*$ ]]; then
    printf '%s\n' "${tok}"
  else
    printf '%s\n' "<arg>"
  fi
}

abspath_py() {
  python3 -c 'import os, sys; print(os.path.abspath(sys.argv[1]))' "${1}"
}

resolve_profile_spec() {
  local raw="${1}"
  if [[ "${raw}" == *"/"* || "${raw}" == *"\\"* || "${raw}" == *.json || -f "${raw}" ]]; then
    abspath_py "${raw}"
  else
    printf '%s\n' "${raw}"
  fi
}

# ─── filesystem & config safety helpers ─────────────────────────────

# Read-only preflight: verify mkdir -p "$path" is safe (no file or dangling/non-dir
# symlink along the path, and nearest existing ancestor is a writable directory).
check_mkdir_path() {
  local path="${1}"
  local dir="${path}"
  while [[ ! -e "${dir}" && ! -L "${dir}" ]]; do
    local parent
    parent="$(dirname "${dir}")"
    if [[ "${parent}" == "${dir}" ]]; then
      echo "ERROR: cannot find any existing ancestor directory for ${path}." >&2
      return 1
    fi
    dir="${parent}"
  done
  if [[ ! -d "${dir}" ]]; then
    echo "ERROR: ${dir} exists and is not a directory (or is a dangling/non-dir symlink); cannot create ${path}." >&2
    return 1
  fi
  if [[ ! -w "${dir}" ]]; then
    echo "ERROR: ${dir} is not writable; cannot create ${path}." >&2
    return 1
  fi
  return 0
}

# Read-only preflight: reject overwriting an existing non-symlink target.
check_link_target() {
  local dest="${1}"
  if [[ -e "${dest}" && ! -L "${dest}" ]]; then
    echo "ERROR: ${dest} already exists and is not a symlink; refusing to overwrite." >&2
    return 1
  fi
  return 0
}

# Read-only preflight: reject db_path colliding with config_path, skill symlinks, or skills/.
check_db_not_colliding_with_config_or_links() {
  local db_path="${1}"
  local config_path="${2}"
  local claude_dest="${3}"
  local codex_dest="${4}"
  local skills_dir="${5}"
  python3 - "${db_path}" "${config_path}" "${claude_dest}" "${codex_dest}" "${skills_dir}" <<'PYEOF'
import os
import sys

db_raw, cfg_raw, claude_raw, codex_raw, skills_raw = sys.argv[1:6]


def canonical_path(raw_path):
    abs_p = os.path.abspath(raw_path)
    if os.path.lexists(abs_p):
        return os.path.realpath(abs_p)
    parent, base = os.path.split(abs_p)
    return os.path.join(os.path.realpath(parent), base)


def canonical_parent_base(raw_path):
    abs_p = os.path.abspath(raw_path)
    parent, base = os.path.split(abs_p)
    return os.path.realpath(parent), base


def norm_lower(path):
    return os.path.normcase(path).lower()


def path_variants_lower(raw_path):
    abs_p = os.path.abspath(raw_path)
    parent, base = os.path.split(abs_p)
    parent_real = os.path.realpath(parent)
    variants = [norm_lower(os.path.join(parent_real, base))]
    if os.path.lexists(abs_p):
        variants.append(norm_lower(os.path.realpath(abs_p)))
    return variants


def is_same_target(a_raw, b_raw):
    a_abs = os.path.abspath(a_raw)
    b_abs = os.path.abspath(b_raw)
    try:
        if os.path.exists(a_abs) and os.path.exists(b_abs) and os.path.samefile(a_abs, b_abs):
            return True
    except OSError:
        pass
    parent_a, base_a = canonical_parent_base(a_raw)
    parent_b, base_b = canonical_parent_base(b_raw)
    if (norm_lower(parent_a), base_a.lower()) == (norm_lower(parent_b), base_b.lower()):
        return True
    return norm_lower(canonical_path(a_raw)) == norm_lower(canonical_path(b_raw))


def is_same_or_within(target_raw, base_raw):
    if is_same_target(target_raw, base_raw):
        return True
    for target_norm in path_variants_lower(target_raw):
        for base_norm in path_variants_lower(base_raw):
            if target_norm == base_norm:
                return True
            try:
                if os.path.commonpath([base_norm, target_norm]) == base_norm:
                    return True
            except ValueError:
                pass
    return False


if is_same_target(db_raw, cfg_raw):
    sys.stderr.write("ERROR: --db path collides with config file %s\n" % cfg_raw)
    sys.exit(1)
if is_same_or_within(db_raw, claude_raw):
    sys.stderr.write("ERROR: --db path collides with Claude skill symlink %s\n" % claude_raw)
    sys.exit(1)
if is_same_or_within(db_raw, codex_raw):
    sys.stderr.write("ERROR: --db path collides with Codex skill symlink %s\n" % codex_raw)
    sys.exit(1)
if is_same_or_within(db_raw, skills_raw):
    sys.stderr.write("ERROR: --db path collides with skills directory %s\n" % skills_raw)
    sys.exit(1)
PYEOF
}

link_router() {
  local dest_parent="${1}"
  mkdir -p "${dest_parent}"
  local dest="${dest_parent}/${ROUTER_DIR}"
  python3 - "${dest}" "${ROOT}/skills" <<'PYEOF'
import fcntl
import os
import secrets
import sys

dest, target = sys.argv[1], sys.argv[2]
parent_dir = os.path.dirname(os.path.abspath(dest)) or "."
dir_fd = os.open(parent_dir, os.O_RDONLY)
try:
    fcntl.flock(dir_fd, fcntl.LOCK_EX)
    try:
        if os.path.lexists(dest) and not os.path.islink(dest):
            sys.stderr.write("ERROR: %s already exists and is not a symlink; refusing to overwrite.\n" % dest)
            sys.exit(1)
        tmp_link = None
        for _ in range(32):
            candidate = os.path.join(
                parent_dir,
                ".%s.tmp.%s" % (os.path.basename(dest), secrets.token_hex(8)),
            )
            try:
                os.symlink(target, candidate)
                tmp_link = candidate
                break
            except FileExistsError:
                continue
        if tmp_link is None:
            raise RuntimeError("failed to create temporary symlink in %s" % parent_dir)
        try:
            os.replace(tmp_link, dest)
        except BaseException:
            try:
                os.unlink(tmp_link)
            except OSError:
                pass
            raise
    finally:
        fcntl.flock(dir_fd, fcntl.LOCK_UN)
finally:
    os.close(dir_fd)

print("  %s -> %s" % (dest, target))
PYEOF
}

# Remove router symlink only when os.path.realpath(dest) matches os.path.realpath(ROOT/skills),
# inside a single parent-directory flock step.
unlink_router() {
  local dest_parent="${1}"
  local dest="${dest_parent}/${ROUTER_DIR}"
  local expected_skills="${ROOT}/skills"

  python3 - "${dest}" "${expected_skills}" <<'PYEOF'
import errno
import fcntl
import os
import stat
import sys

dest, expected = sys.argv[1], sys.argv[2]
parent_dir = os.path.dirname(os.path.abspath(dest)) or "."
try:
    dir_fd = os.open(parent_dir, os.O_RDONLY)
except OSError as exc:
    if exc.errno in (errno.ENOENT, errno.ENOTDIR):
        print("  skip: %s does not exist." % dest)
        sys.exit(0)
    print("  skip: %s parent directory unreadable (%s); preserving." % (dest, exc))
    sys.exit(0)

try:
    fcntl.flock(dir_fd, fcntl.LOCK_EX)
    try:
        try:
            st = os.lstat(dest)
        except FileNotFoundError:
            print("  skip: %s does not exist." % dest)
            sys.exit(0)
        except OSError as exc:
            print("  skip: %s cannot be inspected (%s); preserving." % (dest, exc))
            sys.exit(0)

        if not stat.S_ISLNK(st.st_mode):
            print("  skip: %s exists and is not a symlink; preserving." % dest)
            sys.exit(0)

        try:
            raw_target = os.readlink(dest)
        except OSError as exc:
            raw_target = "<unreadable: %s>" % exc

        dest_real = os.path.realpath(dest)
        expected_real = os.path.realpath(expected)
        if not (os.path.isdir(expected_real) and dest_real == expected_real):
            print(
                "  skip: %s points to %s (resolved: %s; expected: %s); preserving."
                % (dest, raw_target, dest_real, expected_real)
            )
            sys.exit(0)

        try:
            os.unlink(dest)
        except FileNotFoundError:
            print("  skip: %s does not exist." % dest)
            sys.exit(0)
        except OSError as exc:
            print("  skip: %s failed to unlink (%s); preserving." % (dest, exc))
            sys.exit(0)

        print("  removed: %s" % dest)
    finally:
        fcntl.flock(dir_fd, fcntl.LOCK_UN)
finally:
    os.close(dir_fd)
PYEOF
}

# Reject config path if it is a symlink or a non-regular file (e.g., directory).
config_is_safe() {
  local path="${1}"
  if [[ -L "${path}" ]]; then
    return 1
  fi
  if [[ -e "${path}" && ! -f "${path}" ]]; then
    return 1
  fi
  return 0
}

# Validate existing config JSON: missing -> empty stdout exit 0;
# valid dict with string-or-null fields -> normalized JSON stdout exit 0;
# unreadable / invalid JSON / wrong type -> stderr diagnostic exit 3.
config_read() {
  local path="${1}"
  [[ -e "${path}" ]] || return 0
  python3 - "${path}" <<'PYEOF'
import json, sys
path = sys.argv[1]


def _reject_constant(token):
    raise ValueError("non-standard JSON constant: %s" % token)


try:
    with open(path, encoding="utf-8") as f:
        raw = f.read()
except (OSError, UnicodeDecodeError) as e:
    sys.stderr.write("CONFIG_UNREADABLE: %s\n" % e)
    sys.exit(3)
try:
    cfg = json.loads(raw, parse_constant=_reject_constant)
except ValueError as e:
    sys.stderr.write("CONFIG_INVALID_JSON: %s\n" % e)
    sys.exit(3)
if not isinstance(cfg, dict):
    sys.stderr.write("CONFIG_NOT_OBJECT\n")
    sys.exit(3)
for key in ("harness_path", "profile_path", "kb_path", "db_path"):
    if key in cfg and cfg[key] is not None and not isinstance(cfg[key], str):
        sys.stderr.write("CONFIG_BAD_FIELD_TYPE: %s\n" % key)
        sys.exit(3)
sys.stdout.write(json.dumps(cfg, ensure_ascii=False, sort_keys=True, allow_nan=False))
PYEOF
}

config_field() {
  python3 -c '
import json, sys
raw, field = sys.argv[1], sys.argv[2]
cfg = json.loads(raw) if raw else {}
val = cfg.get(field)
sys.stdout.write(val if isinstance(val, str) else "")
' "${1}" "${2}"
}

write_config() {
  local config_path="${1}"
  local harness_path="${2}"
  local profile_path="${3}"
  local kb_path="${4}"
  local db_path="${5}"
  python3 - "${config_path}" "${harness_path}" "${profile_path}" "${kb_path}" "${db_path}" <<'PYEOF'
import fcntl, json, os, sys, tempfile
config_path, harness_path, profile_path, kb_path, db_path = sys.argv[1:6]
cfg = {
    "harness_path": harness_path,
    "profile_path": profile_path or None,
    "kb_path": kb_path or None,
    "db_path": db_path or None,
}
data = json.dumps(cfg, ensure_ascii=False, indent=2, sort_keys=True) + "\n"
d = os.path.dirname(os.path.abspath(config_path)) or "."
dir_fd = os.open(d, os.O_RDONLY)
try:
    fcntl.flock(dir_fd, fcntl.LOCK_EX)
    try:
        if os.path.islink(config_path) or (os.path.lexists(config_path) and not os.path.isfile(config_path)):
            sys.stderr.write("ERROR: %s is a symlink or non-regular file; refusing to modify.\n" % config_path)
            sys.exit(1)
        fd, tmp = tempfile.mkstemp(dir=d, prefix=".rag-harness.json.tmp.")
        try:
            with os.fdopen(fd, "w", encoding="utf-8", newline="\n") as f:
                f.write(data)
                f.flush()
                os.fsync(f.fileno())
            os.replace(tmp, config_path)
        except BaseException:
            try:
                os.unlink(tmp)
            except OSError:
                pass
            raise
    finally:
        fcntl.flock(dir_fd, fcntl.LOCK_UN)
finally:
    os.close(dir_fd)
PYEOF
}

validate_profile_py() {
  local profile_spec="${1}"
  python3 - "${RAG_LIB_DIR}" "${profile_spec}" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
from ragcore.contracts import RagError
from ragcore.profile import load_profile
try:
    load_profile(sys.argv[2])
except RagError as exc:
    sys.stderr.write("ERROR: invalid profile: %s\n" % exc)
    sys.exit(1)
PYEOF
}

read_existing_config_checked() {
  local config_path="${1}"
  if ! config_is_safe "${config_path}"; then
    echo "ERROR: ${config_path} is a symlink or non-regular file; refusing to modify." >&2
    return 1
  fi
  local err_file rc=0 out=""
  err_file="$(mktemp)"
  out="$(config_read "${config_path}" 2>"${err_file}")" || rc=$?
  if [[ "${rc}" -ne 0 ]]; then
    echo "ERROR: ${config_path} is invalid ($(cat "${err_file}")); refusing to overwrite." >&2
    rm -f "${err_file}"
    return "${rc}"
  fi
  rm -f "${err_file}"
  printf '%s' "${out}"
}

# Remove config in a single locked Python step only when all ownership & safety checks hold:
# 1) parent-dir flock(LOCK_EX), 2) O_NOFOLLOW open (not a symlink), 3) fstat S_ISREG,
# 4) strict RFC 8259 JSON dict with non-empty string harness_path,
# 5) os.path.realpath(harness_path) == os.path.realpath(ROOT),
# 6) pre-unlink lstat confirms S_ISREG and unchanged (st_dev, st_ino).
remove_config_if_owned() {
  local config_path="${1}"
  python3 - "${config_path}" "${ROOT}" <<'PYEOF'
import errno
import fcntl
import json
import os
import stat
import sys

config_path, expected_root = sys.argv[1], sys.argv[2]


def _reject_constant(token):
    raise ValueError("non-standard JSON constant: %s" % token)


parent_dir = os.path.dirname(os.path.abspath(config_path)) or "."
try:
    dir_fd = os.open(parent_dir, os.O_RDONLY)
except OSError as exc:
    if exc.errno in (errno.ENOENT, errno.ENOTDIR):
        print("  skip: %s does not exist." % config_path)
        sys.exit(0)
    print("  skip: %s parent directory unreadable (%s); preserving." % (config_path, exc))
    sys.exit(0)

try:
    fcntl.flock(dir_fd, fcntl.LOCK_EX)
    try:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(config_path, flags)
        except OSError as exc:
            if exc.errno == errno.ENOENT:
                print("  skip: %s does not exist." % config_path)
                sys.exit(0)
            if exc.errno in (errno.ELOOP, getattr(errno, "EMLINK", errno.ELOOP)) or os.path.islink(config_path):
                print("  skip: %s is a symlink; preserving." % config_path)
                sys.exit(0)
            print("  skip: %s is unreadable (%s); preserving." % (config_path, exc))
            sys.exit(0)

        try:
            st_fd = os.fstat(fd)
            if not stat.S_ISREG(st_fd.st_mode):
                print("  skip: %s is not a regular file; preserving." % config_path)
                sys.exit(0)
            st_pre = os.lstat(config_path)
            if stat.S_ISLNK(st_pre.st_mode):
                print("  skip: %s is a symlink; preserving." % config_path)
                sys.exit(0)
            with os.fdopen(fd, "r", encoding="utf-8") as handle:
                fd = -1
                raw = handle.read()
        except (OSError, UnicodeDecodeError) as exc:
            if fd != -1:
                try:
                    os.close(fd)
                except OSError:
                    pass
            print("  skip: %s is unreadable (%s); preserving." % (config_path, exc))
            sys.exit(0)

        try:
            cfg = json.loads(raw, parse_constant=_reject_constant)
        except ValueError as exc:
            print("  skip: %s is invalid JSON (%s); preserving." % (config_path, exc))
            sys.exit(0)

        if not isinstance(cfg, dict):
            print("  skip: %s top-level JSON is not an object; preserving." % config_path)
            sys.exit(0)

        harness_path = cfg.get("harness_path")
        if not isinstance(harness_path, str) or not harness_path.strip():
            print("  skip: %s missing or invalid non-empty string harness_path; preserving." % config_path)
            sys.exit(0)

        cfg_real = os.path.realpath(harness_path)
        root_real = os.path.realpath(expected_root)
        if cfg_real != root_real:
            print("  skip: %s harness_path %r (resolved: %s) does not match %s; preserving." % (config_path, harness_path, cfg_real, root_real))
            sys.exit(0)

        try:
            st_cur = os.lstat(config_path)
        except FileNotFoundError:
            print("  skip: %s does not exist." % config_path)
            sys.exit(0)
        except OSError as exc:
            print("  skip: %s cannot be verified before removal (%s); preserving." % (config_path, exc))
            sys.exit(0)

        if not stat.S_ISREG(st_cur.st_mode):
            print("  skip: %s is no longer a regular file; preserving." % config_path)
            sys.exit(0)

        if (st_cur.st_dev, st_cur.st_ino) != (st_fd.st_dev, st_fd.st_ino):
            print("  skip: %s inode changed during verification; preserving." % config_path)
            sys.exit(0)

        try:
            os.unlink(config_path)
        except FileNotFoundError:
            print("  skip: %s does not exist." % config_path)
            sys.exit(0)
        except OSError as exc:
            print("  skip: %s failed to unlink (%s); preserving." % (config_path, exc))
            sys.exit(0)

        print("  removed: %s" % config_path)
    finally:
        fcntl.flock(dir_fd, fcntl.LOCK_UN)
finally:
    os.close(dir_fd)
PYEOF
}

# ─── modes ──────────────────────────────────────────────────────────

run_init() {
  local use_example=0 profile_path="" kb_path="" db_path=""
  while [[ ${#} -gt 0 ]]; do
    case "${1}" in
      --example)
        use_example=1
        shift
        ;;
      --profile)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --profile requires a path." >&2; usage_error; }
        profile_path="${2}"
        shift 2
        ;;
      --kb)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --kb requires a directory." >&2; usage_error; }
        kb_path="${2}"
        shift 2
        ;;
      --db)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --db requires a path." >&2; usage_error; }
        db_path="${2}"
        shift 2
        ;;
      --home)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --home requires a directory." >&2; usage_error; }
        HOME_DIR="${2}"
        shift 2
        ;;
      -h|--help)
        print_usage
        exit 0
        ;;
      *)
        echo "ERROR: unknown --init option: $(mask_cli_token "${1}")" >&2
        usage_error
        ;;
    esac
  done

  if [[ "${use_example}" -eq 1 ]]; then
    if [[ -n "${profile_path}" || -n "${kb_path}" ]]; then
      echo "ERROR: --example cannot be combined with --profile or --kb." >&2
      usage_error
    fi
    profile_path="${STARTER_PROFILE}"
    kb_path="${EXAMPLES_KB}"
  else
    if [[ -z "${profile_path}" || -z "${kb_path}" ]]; then
      echo "ERROR: --init requires either --example or both --profile and --kb." >&2
      usage_error
    fi
    profile_path="$(resolve_profile_spec "${profile_path}")"
  fi

  [[ -n "${HOME_DIR}" ]] || { echo "ERROR: HOME is not set; pass --home <dir>." >&2; exit 64; }
  HOME_DIR="$(abspath_py "${HOME_DIR}")"

  if [[ -z "${db_path}" ]]; then
    db_path="${HOME_DIR}/.local/share/rag-harness/rag.sqlite"
  else
    db_path="$(abspath_py "${db_path}")"
  fi

  local config_path="${HOME_DIR}/${CONFIG_NAME}"
  local claude_dest="${HOME_DIR}/.claude/skills/${ROUTER_DIR}"
  local codex_dest="${HOME_DIR}/.agents/skills/${ROUTER_DIR}"
  local db_dir
  db_dir="$(dirname "${db_path}")"

  # Preflight checks before creating directories, building index, or writing config.
  check_mkdir_path "${HOME_DIR}" || exit 1
  check_mkdir_path "${db_dir}" || exit 1
  check_db_not_colliding_with_config_or_links "${db_path}" "${config_path}" "${claude_dest}" "${codex_dest}" "${ROOT}/skills" || exit 1
  if [[ -L "${db_path}" || ( -e "${db_path}" && ! -f "${db_path}" ) ]]; then
    echo "ERROR: ${db_path} is a symlink or non-regular file; refusing to use as index DB." >&2
    exit 1
  fi

  local cfg_rc=0
  read_existing_config_checked "${config_path}" >/dev/null || cfg_rc=$?
  if [[ "${cfg_rc}" -ne 0 ]]; then
    exit "${cfg_rc}"
  fi

  if [[ ! -d "${kb_path}" ]]; then
    echo "ERROR: knowledge base directory not found: ${kb_path}" >&2
    exit 1
  fi
  kb_path="$(abspath_py "${kb_path}")"

  validate_profile_py "${profile_path}" || exit 1

  mkdir -p "${HOME_DIR}"
  mkdir -p "${db_dir}"

  echo "=== rag-harness init ==="
  echo "Profile: ${profile_path}"
  echo "KB:      ${kb_path}"
  echo "DB:      ${db_path}"
  if ! python3 "${RAG_PY}" index --db "${db_path}" --corpus "${profile_path}:${kb_path}"; then
    echo "ERROR: failed to build RAG index at ${db_path}." >&2
    exit 1
  fi

  write_config "${config_path}" "${ROOT}" "${profile_path}" "${kb_path}" "${db_path}"
  echo "Config:  ${config_path}"
  echo "OK: initialized"
}

run_install() {
  local use_example=0 profile_path="" kb_path="" db_path=""
  local has_profile=0 has_kb=0 has_db=0
  while [[ ${#} -gt 0 ]]; do
    case "${1}" in
      --example)
        use_example=1
        shift
        ;;
      --profile)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --profile requires a path." >&2; usage_error; }
        profile_path="${2}"
        has_profile=1
        shift 2
        ;;
      --kb)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --kb requires a directory." >&2; usage_error; }
        kb_path="${2}"
        has_kb=1
        shift 2
        ;;
      --db)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --db requires a path." >&2; usage_error; }
        db_path="${2}"
        has_db=1
        shift 2
        ;;
      --home)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --home requires a directory." >&2; usage_error; }
        HOME_DIR="${2}"
        shift 2
        ;;
      -h|--help)
        print_usage
        exit 0
        ;;
      *)
        echo "ERROR: unknown --install option: $(mask_cli_token "${1}")" >&2
        usage_error
        ;;
    esac
  done

  if [[ "${use_example}" -eq 1 ]]; then
    if [[ "${has_profile}" -eq 1 || "${has_kb}" -eq 1 ]]; then
      echo "ERROR: --example cannot be combined with --profile or --kb." >&2
      usage_error
    fi
    profile_path="${STARTER_PROFILE}"
    kb_path="${EXAMPLES_KB}"
    has_profile=1
    has_kb=1
  elif [[ "${has_profile}" -ne "${has_kb}" ]]; then
    echo "ERROR: --profile and --kb must be provided together." >&2
    usage_error
  fi

  [[ -n "${HOME_DIR}" ]] || { echo "ERROR: HOME is not set; pass --home <dir>." >&2; exit 64; }
  HOME_DIR="$(abspath_py "${HOME_DIR}")"

  if [[ "${has_profile}" -eq 1 ]]; then
    profile_path="$(resolve_profile_spec "${profile_path}")"
  fi
  if [[ "${has_kb}" -eq 1 ]]; then
    if [[ ! -d "${kb_path}" ]]; then
      echo "ERROR: knowledge base directory not found: ${kb_path}" >&2
      exit 1
    fi
    kb_path="$(abspath_py "${kb_path}")"
  fi
  if [[ "${has_db}" -eq 1 ]]; then
    db_path="$(abspath_py "${db_path}")"
  fi

  local claude_parent="${HOME_DIR}/.claude/skills"
  local codex_parent="${HOME_DIR}/.agents/skills"
  local claude_dest="${claude_parent}/${ROUTER_DIR}"
  local codex_dest="${codex_parent}/${ROUTER_DIR}"
  local config_path="${HOME_DIR}/${CONFIG_NAME}"

  # Read-only preflight checks before touching filesystem.
  echo "=== rag-harness install: preflight ==="
  check_mkdir_path "${HOME_DIR}" || exit 1
  check_mkdir_path "${claude_parent}" || exit 1
  check_mkdir_path "${codex_parent}" || exit 1
  check_link_target "${claude_dest}" || exit 1
  check_link_target "${codex_dest}" || exit 1
  if [[ "${has_db}" -eq 1 ]]; then
    check_db_not_colliding_with_config_or_links "${db_path}" "${config_path}" "${claude_dest}" "${codex_dest}" "${ROOT}/skills" || exit 1
  fi

  local existing_cfg="" cfg_rc=0
  existing_cfg="$(read_existing_config_checked "${config_path}")" || cfg_rc=$?
  if [[ "${cfg_rc}" -ne 0 ]]; then
    exit "${cfg_rc}"
  fi

  if [[ "${has_profile}" -eq 1 ]]; then
    validate_profile_py "${profile_path}" || exit 1
  fi

  [[ "${has_profile}" -eq 1 ]] || profile_path="$(config_field "${existing_cfg}" profile_path)"
  [[ "${has_kb}" -eq 1 ]] || kb_path="$(config_field "${existing_cfg}" kb_path)"
  [[ "${has_db}" -eq 1 ]] || db_path="$(config_field "${existing_cfg}" db_path)"

  if [[ "${has_db}" -eq 0 && -n "${db_path}" ]]; then
    check_db_not_colliding_with_config_or_links "${db_path}" "${config_path}" "${claude_dest}" "${codex_dest}" "${ROOT}/skills" || exit 1
  fi

  echo "Preflight OK."
  echo ""
  echo "=== rag-harness install ==="
  echo "Harness: ${ROOT}"
  echo "HOME:    ${HOME_DIR}"

  mkdir -p "${HOME_DIR}"
  link_router "${claude_parent}"
  link_router "${codex_parent}"
  write_config "${config_path}" "${ROOT}" "${profile_path}" "${kb_path}" "${db_path}"
  echo "  config: ${config_path}"
  echo "OK: installed"
}

run_uninstall() {
  while [[ ${#} -gt 0 ]]; do
    case "${1}" in
      --home)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --home requires a directory." >&2; usage_error; }
        HOME_DIR="${2}"
        shift 2
        ;;
      -h|--help)
        print_usage
        exit 0
        ;;
      *)
        echo "ERROR: unknown --uninstall option: $(mask_cli_token "${1}")" >&2
        usage_error
        ;;
    esac
  done

  [[ -n "${HOME_DIR}" ]] || { echo "ERROR: HOME is not set; pass --home <dir>." >&2; exit 64; }
  HOME_DIR="$(abspath_py "${HOME_DIR}")"

  local claude_parent="${HOME_DIR}/.claude/skills"
  local codex_parent="${HOME_DIR}/.agents/skills"
  local config_path="${HOME_DIR}/${CONFIG_NAME}"

  echo "=== rag-harness uninstall ==="
  echo "Harness: ${ROOT}"
  echo "HOME:    ${HOME_DIR}"
  unlink_router "${claude_parent}"
  unlink_router "${codex_parent}"
  remove_config_if_owned "${config_path}"
  echo "OK: uninstall complete"
}

run_check() {
  local check_root="${ROOT}"
  while [[ ${#} -gt 0 ]]; do
    case "${1}" in
      --root)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --root requires a directory." >&2; usage_error; }
        check_root="${2}"
        shift 2
        ;;
      -h|--help)
        print_usage
        exit 0
        ;;
      *)
        echo "ERROR: unknown --check option: $(mask_cli_token "${1}")" >&2
        usage_error
        ;;
    esac
  done

  if [[ ! -d "${check_root}" ]]; then
    echo "ERROR: check root directory not found" >&2
    exit 1
  fi
  check_root="$(abspath_py "${check_root}")"

  local skills_dir="${check_root}/skills"
  if [[ ! -d "${skills_dir}" ]]; then
    echo "ERROR: missing skills directory" >&2
    exit 1
  fi

  local req_rel req_path
  for req_rel in \
    "SKILL.md" \
    "README.md" \
    "shared/ai-operations.md" \
    "_skill-template.md" \
    "_placeholder-template.md" \
    "agents/openai.yaml"
  do
    req_path="${skills_dir}/${req_rel}"
    if [[ ! -f "${req_path}" || ! -s "${req_path}" ]]; then
      echo "ERROR: required non-empty skill file missing: skills/${req_rel}" >&2
      exit 1
    fi
  done

  # Parse SKILL.md YAML frontmatter using ragcore.yamlsubset (folding '>' / '|' block scalars).
  python3 -c '
import re
import sys

sys.path.insert(0, sys.argv[1])
from ragcore import yamlsubset  # noqa: E402

skill_md_path = sys.argv[2]
check_root = sys.argv[3]
try:
    with open(skill_md_path, "r", encoding="utf-8") as handle:
        raw_text = handle.read()
except (OSError, UnicodeDecodeError) as exc:
    if isinstance(exc, UnicodeDecodeError):
        sys.stderr.write("ERROR: cannot read skills/SKILL.md: invalid UTF-8 encoding\n")
    else:
        reason = " ".join(str(exc.strerror or type(exc).__name__).splitlines()).strip()
        reason = reason.replace(check_root, "<root>")
        reason = re.sub(r"(?:[A-Za-z]:[\\/][^\s\x27\"]+|/(?:[^\s/\x27\"]+/)+[^\s/\x27\"]*)", "<path>", reason)
        sys.stderr.write("ERROR: cannot read skills/SKILL.md: %s\n" % reason)
    sys.exit(1)

lines = raw_text.splitlines()
if not lines or lines[0] != "---":
    sys.stderr.write("ERROR: skills/SKILL.md missing opening YAML frontmatter \x27---\x27\n")
    sys.exit(1)

end_idx = None
for idx in range(1, len(lines)):
    if lines[idx] == "---":
        end_idx = idx
        break
if end_idx is None:
    sys.stderr.write("ERROR: skills/SKILL.md missing closing YAML frontmatter \x27---\x27\n")
    sys.exit(1)

fm_lines = lines[1:end_idx]

# Pre-fold YAML block scalars (\x27>\x27, \x27>-\x27, \x27|\x27, \x27|-\x27) into single-line quoted scalars
# compatible with ragcore.yamlsubset (whose string unescaper accepts only \" and \\).
normalized_lines = []
i = 0
block_re = re.compile(r"^(\s*)([A-Za-z_][A-Za-z0-9_]*):\s*([>|][-+]?)\s*$")
while i < len(fm_lines):
    line = fm_lines[i]
    m = block_re.match(line)
    if m and "\t" not in m.group(1):
        base_indent = len(m.group(1))
        key = m.group(2)
        j = i + 1
        collected = []
        while j < len(fm_lines):
            nxt = fm_lines[j]
            if nxt.strip() == "":
                collected.append("")
                j += 1
                continue
            if "\t" in nxt[:len(nxt) - len(nxt.lstrip())]:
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
            escaped = joined.replace("\\", "\\\\").replace("\"", "\\\"")
            normalized_lines.append("%s%s: \"%s\"" % (m.group(1), key, escaped))
            i = j
    else:
        normalized_lines.append(line)
        i += 1

try:
    fm = yamlsubset.parse("\n".join(normalized_lines))
except yamlsubset.YamlError as exc:
    m_ln = re.match(r"^line\s+(\d+):", str(exc).strip())
    if m_ln:
        sys.stderr.write("ERROR: invalid skills/SKILL.md frontmatter (line %s): YAML syntax error\n" % m_ln.group(1))
    else:
        sys.stderr.write("ERROR: invalid skills/SKILL.md frontmatter: YAML syntax error\n")
    sys.exit(1)

if not isinstance(fm, dict):
    sys.stderr.write("ERROR: skills/SKILL.md frontmatter must be a mapping\n")
    sys.exit(1)

for field in ("name", "description"):
    val = fm.get(field)
    if not isinstance(val, str) or not val.strip():
        sys.stderr.write("ERROR: skills/SKILL.md frontmatter missing non-empty \x27%s\x27\n" % field)
        sys.exit(1)
' "${RAG_LIB_DIR}" "${skills_dir}/SKILL.md" "${check_root}"

  # Verify all skills/shared/*.md relative references in SKILL.md and shared/ai-operations.md exist and are non-empty.
  python3 -c '
import os
import re
import sys

check_root = sys.argv[1]
source_rels = sys.argv[2:]
ref_re = re.compile(r"skills/shared/[A-Za-z0-9_.-]+\.md")
shared_real_prefix = os.path.realpath(os.path.join(check_root, "skills", "shared")) + os.sep

refs = set()
for rel_src in source_rels:
    src_abs = os.path.join(check_root, rel_src)
    try:
        with open(src_abs, "r", encoding="utf-8") as handle:
            refs.update(ref_re.findall(handle.read()))
    except (OSError, UnicodeDecodeError) as exc:
        if isinstance(exc, UnicodeDecodeError):
            sys.stderr.write("ERROR: cannot read %s: invalid UTF-8 encoding\n" % rel_src)
        else:
            reason = " ".join(str(exc.strerror or type(exc).__name__).splitlines()).strip()
            reason = reason.replace(check_root, "<root>")
            reason = re.sub(r"(?:[A-Za-z]:[\\/][^\s\x27\"]+|/(?:[^\s/\x27\"]+/)+[^\s/\x27\"]*)", "<path>", reason)
            sys.stderr.write("ERROR: cannot read %s: %s\n" % (rel_src, reason))
        sys.exit(1)

for ref_rel in sorted(refs):
    target = os.path.join(check_root, ref_rel)
    target_real = os.path.realpath(target)
    if not target_real.startswith(shared_real_prefix) or not os.path.isfile(target) or os.path.getsize(target) <= 0:
        sys.stderr.write("ERROR: referenced non-empty skill sub-file missing: %s\n" % ref_rel)
        sys.exit(1)
' "${check_root}" "skills/SKILL.md" "skills/shared/ai-operations.md"

  # Run repository hygiene audit on CHECK_ROOT/skills using the main repo's audit_hygiene.py.
  if ! python3 "${AUDIT_HYGIENE_PY}" --root "${check_root}" --paths skills >/dev/null 2>&1; then
    echo "ERROR: skills/ failed audit_hygiene check" >&2
    exit 1
  fi

  local mcp_entry="${check_root}/setup/rag-lib/rag_mcp.py"
  local tw_entry="${check_root}/setup/rag-lib/teamwork/tw_adapter.py"
  if [[ ! -f "${mcp_entry}" || ! -r "${mcp_entry}" ]]; then
    echo "ERROR: missing or unreadable setup/rag-lib/rag_mcp.py" >&2
    exit 1
  fi
  if [[ ! -f "${tw_entry}" || ! -r "${tw_entry}" ]]; then
    echo "ERROR: missing or unreadable setup/rag-lib/teamwork/tw_adapter.py" >&2
    exit 1
  fi

  echo "OK: check passed (${check_root})"
}

run_print_workflow_cmd() {
  local db_path="" has_db=0
  while [[ ${#} -gt 0 ]]; do
    case "${1}" in
      --db)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --db requires a path." >&2; usage_error; }
        db_path="${2}"
        has_db=1
        shift 2
        ;;
      --home)
        [[ ${#} -ge 2 ]] || { echo "ERROR: --home requires a directory." >&2; usage_error; }
        HOME_DIR="${2}"
        shift 2
        ;;
      -h|--help)
        print_usage
        exit 0
        ;;
      *)
        echo "ERROR: unknown --print-workflow-cmd option: $(mask_cli_token "${1}")" >&2
        usage_error
        ;;
    esac
  done

  if [[ "${has_db}" -eq 1 ]]; then
    db_path="$(abspath_py "${db_path}")"
  else
    [[ -n "${HOME_DIR}" ]] || { echo "ERROR: HOME is not set; pass --home <dir> or --db <path>." >&2; exit 64; }
    HOME_DIR="$(abspath_py "${HOME_DIR}")"
    local config_path="${HOME_DIR}/${CONFIG_NAME}"
    local existing_cfg=""
    if config_is_safe "${config_path}" && [[ -e "${config_path}" ]]; then
      if existing_cfg="$(config_read "${config_path}" 2>/dev/null)"; then
        db_path="$(config_field "${existing_cfg}" db_path)"
      fi
    fi
    if [[ -z "${db_path}" ]]; then
      db_path="${HOME_DIR}/.local/share/rag-harness/rag.sqlite"
    fi
  fi

  printf '%s\n' \
    "Workflow integration (${WORKFLOW_URL}):" \
    "  Run the command below inside your cloned workflow directory to connect rag-harness:" \
    "" \
    "  bash install.sh --with-rag \"${ROOT}\" --rag-db \"${db_path}\""
}

# ─── main ───────────────────────────────────────────────────────────

MODE="${1:-}"
[[ -n "${MODE}" ]] || { echo "ERROR: missing required mode (--init, --install, --uninstall, --check, --print-workflow-cmd, or --help)" >&2; usage_error; }
shift || true

case "${MODE}" in
  --init)
    run_init ${@+"$@"}
    ;;
  --install)
    run_install ${@+"$@"}
    ;;
  --uninstall)
    run_uninstall ${@+"$@"}
    ;;
  --check)
    run_check ${@+"$@"}
    ;;
  --print-workflow-cmd)
    run_print_workflow_cmd ${@+"$@"}
    ;;
  -h|--help)
    print_usage
    exit 0
    ;;
  *)
    echo "ERROR: unknown mode: $(mask_cli_token "${MODE}")" >&2
    usage_error
    ;;
esac
