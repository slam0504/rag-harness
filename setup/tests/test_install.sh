#!/usr/bin/env bash
# Installer test suite for setup/install.sh (compatible with macOS /bin/bash 3.2).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd -P)"
INSTALL_SH="${REPO_ROOT}/setup/install.sh"
RAG_PY="${REPO_ROOT}/setup/rag-lib/rag.py"
RAG_LIB_DIR="${REPO_ROOT}/setup/rag-lib"
ACME_PROFILE="${RAG_LIB_DIR}/fixtures/profiles/acme-notes.profile.json"
ACME_CORPUS="${RAG_LIB_DIR}/fixtures/corpus-acme"
STARTER_PROFILE="${RAG_LIB_DIR}/profiles/starter.profile.json"
EXAMPLES_KB="${REPO_ROOT}/examples/knowledge"

SCRATCH_BASE="${REPO_ROOT}/.scratch/test-install-$$"
mkdir -p "${SCRATCH_BASE}"

cleanup() {
  rm -rf "${SCRATCH_BASE}"
  rmdir "${REPO_ROOT}/.scratch" 2>/dev/null || true
}
trap cleanup EXIT

PASS_COUNT=0
FAIL_COUNT=0
LAST_RC=0

pass() {
  PASS_COUNT=$((PASS_COUNT + 1))
  printf '  PASS: %s\n' "${1}"
}

fail() {
  FAIL_COUNT=$((FAIL_COUNT + 1))
  printf '  FAIL: %s\n' "${1}" >&2
  exit 1
}

run_cmd() {
  local out_file="${1}"
  local err_file="${2}"
  shift 2
  LAST_RC=0
  "$@" >"${out_file}" 2>"${err_file}" || LAST_RC=$?
}

assert_rc() {
  local expected="${1}"
  local label="${2}"
  local err_file="${3}"
  if [[ "${LAST_RC}" -ne "${expected}" ]]; then
    printf '  stderr: %s\n' "$(cat "${err_file}" 2>/dev/null || true)" >&2
    fail "${label}: expected exit ${expected}, got ${LAST_RC}"
  fi
}

snapshot_real_home() {
  local real_home="${1}"
  python3 - "${real_home}" <<'PYEOF'
import json
import os
import sys

home = sys.argv[1]
if not home:
    print("NO_HOME")
    sys.exit(0)

targets = [
    os.path.join(home, ".rag-harness.json"),
    os.path.join(home, ".claude", "skills", "rag-harness-router"),
    os.path.join(home, ".agents", "skills", "rag-harness-router"),
]
snap = {}
for p in targets:
    if not os.path.lexists(p):
        snap[p] = "MISSING"
    else:
        st = os.lstat(p)
        snap[p] = {
            "mode": st.st_mode,
            "size": st.st_size,
            "mtime_ns": st.st_mtime_ns,
            "link": os.readlink(p) if os.path.islink(p) else None,
        }
print(json.dumps(snap, sort_keys=True))
PYEOF
}

REAL_HOME_BEFORE="$(snapshot_real_home "${HOME:-}")"

echo "=== Running test_install.sh ==="

# ─── Test 1: --init --example ──────────────────────────────────────
T1_DIR="${SCRATCH_BASE}/t1"
T1_HOME="${T1_DIR}/home"
mkdir -p "${T1_DIR}"
run_cmd "${T1_DIR}/out.txt" "${T1_DIR}/err.txt" \
  bash "${INSTALL_SH}" --init --example --home "${T1_HOME}"
assert_rc 0 "T1 --init --example" "${T1_DIR}/err.txt"

T1_DB="${T1_HOME}/.local/share/rag-harness/rag.sqlite"
T1_CFG="${T1_HOME}/.rag-harness.json"
[[ -f "${T1_DB}" ]] || fail "T1 missing default sqlite db"
[[ -f "${T1_CFG}" && ! -L "${T1_CFG}" ]] || fail "T1 missing regular config file"

python3 - "${T1_CFG}" "${REPO_ROOT}" "${STARTER_PROFILE}" "${EXAMPLES_KB}" "${T1_DB}" <<'PYEOF'
import json
import sys

cfg_path, exp_harness, exp_profile, exp_kb, exp_db = sys.argv[1:6]
with open(cfg_path, "r", encoding="utf-8") as handle:
    cfg = json.load(handle)
assert set(cfg.keys()) == {"harness_path", "profile_path", "kb_path", "db_path"}, cfg
assert cfg["harness_path"] == exp_harness, cfg
assert cfg["profile_path"] == exp_profile, cfg
assert cfg["kb_path"] == exp_kb, cfg
assert cfg["db_path"] == exp_db, cfg
PYEOF

T1_QUERY_TOKEN="$(python3 - "${RAG_LIB_DIR}" "${EXAMPLES_KB}" <<'PYEOF'
import sys
sys.path.insert(0, sys.argv[1])
from ragcore import corpus, profile
from ragcore.tokenize import tokenize

prof = profile.load_profile("starter")
loaded = corpus.load_corpus(prof, sys.argv[2])
inactive = set(prof.get("inactive_statuses", ()))
active_ids = {d.doc_id for d in loaded["documents"] if d.status not in inactive}
for chunk in loaded["chunks"]:
    if chunk.doc_id in active_ids:
        toks = tokenize(chunk.text)
        if toks:
            print(toks[0])
            sys.exit(0)
sys.exit(1)
PYEOF
)"

run_cmd "${T1_DIR}/q_out.json" "${T1_DIR}/q_err.txt" \
  python3 "${RAG_PY}" query --db "${T1_DB}" --text "${T1_QUERY_TOKEN}"
assert_rc 0 "T1 rag.py query" "${T1_DIR}/q_err.txt"

python3 - "${T1_DIR}/q_out.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as handle:
    payload = json.load(handle)
assert payload.get("result") == "HITS", payload
assert len(payload.get("hits", [])) >= 1, payload
PYEOF
pass "T1 --init --example builds index, writes 4-field config, and queries HITS"

# ─── Test 2: --init with custom --profile / --kb / --db ─────────────
T2_DIR="${SCRATCH_BASE}/t2"
T2_HOME="${T2_DIR}/home"
T2_DB="${T2_DIR}/custom/acme.sqlite"
mkdir -p "${T2_DIR}"
run_cmd "${T2_DIR}/out.txt" "${T2_DIR}/err.txt" \
  bash "${INSTALL_SH}" --init --profile "${ACME_PROFILE}" --kb "${ACME_CORPUS}" --db "${T2_DB}" --home "${T2_HOME}"
assert_rc 0 "T2 --init custom" "${T2_DIR}/err.txt"
[[ -f "${T2_DB}" ]] || fail "T2 missing custom sqlite db"

python3 - "${T2_HOME}/.rag-harness.json" "${REPO_ROOT}" "${ACME_PROFILE}" "${ACME_CORPUS}" "${T2_DB}" <<'PYEOF'
import json, sys
cfg_path, exp_harness, exp_profile, exp_kb, exp_db = sys.argv[1:6]
with open(cfg_path, "r", encoding="utf-8") as handle:
    cfg = json.load(handle)
assert cfg == {
    "harness_path": exp_harness,
    "profile_path": exp_profile,
    "kb_path": exp_kb,
    "db_path": exp_db,
}, cfg
PYEOF

run_cmd "${T2_DIR}/q_out.json" "${T2_DIR}/q_err.txt" \
  python3 "${RAG_PY}" query --db "${T2_DB}" --text "FTS5"
assert_rc 0 "T2 rag.py query" "${T2_DIR}/q_err.txt"
python3 - "${T2_DIR}/q_out.json" <<'PYEOF'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as handle:
    payload = json.load(handle)
assert payload.get("result") == "HITS", payload
PYEOF
pass "T2 --init custom profile, kb, and db succeeds"

# ─── Test 3: --install idempotency and preserving existing fields ───
T3_DIR="${SCRATCH_BASE}/t3"
T3_HOME="${T3_DIR}/home"
T3_DB="${T3_DIR}/db/acme.sqlite"
mkdir -p "${T3_DIR}"

run_cmd "${T3_DIR}/init_out.txt" "${T3_DIR}/init_err.txt" \
  bash "${INSTALL_SH}" --init --profile "${ACME_PROFILE}" --kb "${ACME_CORPUS}" --db "${T3_DB}" --home "${T3_HOME}"
assert_rc 0 "T3 initial --init" "${T3_DIR}/init_err.txt"

run_cmd "${T3_DIR}/inst1_out.txt" "${T3_DIR}/inst1_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T3_HOME}"
assert_rc 0 "T3 first --install" "${T3_DIR}/inst1_err.txt"

CLAUDE_LINK="${T3_HOME}/.claude/skills/rag-harness-router"
CODEX_LINK="${T3_HOME}/.agents/skills/rag-harness-router"
[[ -L "${CLAUDE_LINK}" ]] || fail "T3 missing Claude symlink"
[[ -L "${CODEX_LINK}" ]] || fail "T3 missing Codex symlink"
[[ "$(readlink "${CLAUDE_LINK}")" == "${REPO_ROOT}/skills" ]] || fail "T3 Claude symlink target mismatch"
[[ "$(readlink "${CODEX_LINK}")" == "${REPO_ROOT}/skills" ]] || fail "T3 Codex symlink target mismatch"

# Rerun --install (idempotent) and verify fields preserved
run_cmd "${T3_DIR}/inst2_out.txt" "${T3_DIR}/inst2_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T3_HOME}"
assert_rc 0 "T3 second --install" "${T3_DIR}/inst2_err.txt"
[[ "$(readlink "${CLAUDE_LINK}")" == "${REPO_ROOT}/skills" ]] || fail "T3 rerun Claude symlink target mismatch"
[[ "$(readlink "${CODEX_LINK}")" == "${REPO_ROOT}/skills" ]] || fail "T3 rerun Codex symlink target mismatch"

python3 - "${T3_HOME}/.rag-harness.json" "${REPO_ROOT}" "${ACME_PROFILE}" "${ACME_CORPUS}" "${T3_DB}" <<'PYEOF'
import json, sys
cfg_path, exp_harness, exp_profile, exp_kb, exp_db = sys.argv[1:6]
with open(cfg_path, "r", encoding="utf-8") as handle:
    cfg = json.load(handle)
assert cfg == {
    "harness_path": exp_harness,
    "profile_path": exp_profile,
    "kb_path": exp_kb,
    "db_path": exp_db,
}, cfg
PYEOF

# Also verify HOME env override without --home flag
T3_ENV_HOME="${T3_DIR}/env_home"
mkdir -p "${T3_ENV_HOME}"
run_cmd "${T3_DIR}/env_out.txt" "${T3_DIR}/env_err.txt" \
  env HOME="${T3_ENV_HOME}" bash "${INSTALL_SH}" --install
assert_rc 0 "T3 HOME env --install" "${T3_DIR}/env_err.txt"
[[ -L "${T3_ENV_HOME}/.claude/skills/rag-harness-router" ]] || fail "T3 HOME env missing Claude symlink"
[[ -L "${T3_ENV_HOME}/.agents/skills/rag-harness-router" ]] || fail "T3 HOME env missing Codex symlink"
python3 - "${T3_ENV_HOME}/.rag-harness.json" "${REPO_ROOT}" <<'PYEOF'
import json, sys
with open(sys.argv[1], "r", encoding="utf-8") as handle:
    cfg = json.load(handle)
assert cfg == {
    "harness_path": sys.argv[2],
    "profile_path": None,
    "kb_path": None,
    "db_path": None,
}, cfg
PYEOF
pass "T3 --install creates symlinks, is idempotent, and preserves existing config fields"

# ─── Test 4: non-symlink conflict rejected (exit 1) ─────────────────
T4_DIR="${SCRATCH_BASE}/t4"
T4_HOME="${T4_DIR}/home"
T4_CLAUDE_DIR="${T4_HOME}/.claude/skills/rag-harness-router"
mkdir -p "${T4_CLAUDE_DIR}"
printf '%s\n' "do-not-overwrite" > "${T4_CLAUDE_DIR}/sentinel.txt"

run_cmd "${T4_DIR}/out.txt" "${T4_DIR}/err.txt" \
  bash "${INSTALL_SH}" --install --home "${T4_HOME}"
assert_rc 1 "T4 non-symlink dir conflict" "${T4_DIR}/err.txt"
[[ -d "${T4_CLAUDE_DIR}" && ! -L "${T4_CLAUDE_DIR}" ]] || fail "T4 non-symlink dir was altered"
[[ "$(cat "${T4_CLAUDE_DIR}/sentinel.txt")" == "do-not-overwrite" ]] || fail "T4 sentinel overwritten"
[[ ! -e "${T4_HOME}/.agents/skills/rag-harness-router" ]] || fail "T4 preflight should abort before creating Codex link"
[[ ! -e "${T4_HOME}/.rag-harness.json" ]] || fail "T4 preflight should abort before writing config"

T4_HOME_FILE="${T4_DIR}/home_file"
mkdir -p "${T4_HOME_FILE}/.agents/skills"
printf '%s\n' "file-sentinel" > "${T4_HOME_FILE}/.agents/skills/rag-harness-router"
run_cmd "${T4_DIR}/f_out.txt" "${T4_DIR}/f_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T4_HOME_FILE}"
assert_rc 1 "T4 non-symlink file conflict" "${T4_DIR}/f_err.txt"
[[ -f "${T4_HOME_FILE}/.agents/skills/rag-harness-router" && ! -L "${T4_HOME_FILE}/.agents/skills/rag-harness-router" ]] || fail "T4 file conflict altered"
[[ "$(cat "${T4_HOME_FILE}/.agents/skills/rag-harness-router")" == "file-sentinel" ]] || fail "T4 file sentinel overwritten"
pass "T4 non-symlink conflicts rejected (exit 1) with originals preserved"

# ─── Test 5: invalid JSON (exit 3) & symlink config (exit 1) ────────
T5_DIR="${SCRATCH_BASE}/t5"
T5_HOME_BAD="${T5_DIR}/home_bad"
mkdir -p "${T5_HOME_BAD}"
printf '%s' "{invalid-json" > "${T5_HOME_BAD}/.rag-harness.json"

run_cmd "${T5_DIR}/bad_inst_out.txt" "${T5_DIR}/bad_inst_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T5_HOME_BAD}"
assert_rc 3 "T5 invalid JSON --install" "${T5_DIR}/bad_inst_err.txt"
[[ "$(cat "${T5_HOME_BAD}/.rag-harness.json")" == "{invalid-json" ]] || fail "T5 invalid JSON overwritten on --install"
[[ ! -e "${T5_HOME_BAD}/.claude/skills/rag-harness-router" ]] || fail "T5 symlink created despite invalid JSON"

run_cmd "${T5_DIR}/bad_init_out.txt" "${T5_DIR}/bad_init_err.txt" \
  bash "${INSTALL_SH}" --init --example --home "${T5_HOME_BAD}"
assert_rc 3 "T5 invalid JSON --init" "${T5_DIR}/bad_init_err.txt"
[[ "$(cat "${T5_HOME_BAD}/.rag-harness.json")" == "{invalid-json" ]] || fail "T5 invalid JSON overwritten on --init"

T5_HOME_TYPE="${T5_DIR}/home_bad_type"
mkdir -p "${T5_HOME_TYPE}"
printf '{"db_path": 123}\n' > "${T5_HOME_TYPE}/.rag-harness.json"
run_cmd "${T5_DIR}/type_out.txt" "${T5_DIR}/type_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T5_HOME_TYPE}"
assert_rc 3 "T5 bad field type --install" "${T5_DIR}/type_err.txt"

T5_HOME_SYM="${T5_DIR}/home_sym"
mkdir -p "${T5_HOME_SYM}"
printf '{}\n' > "${T5_DIR}/sym_target.json"
ln -s "${T5_DIR}/sym_target.json" "${T5_HOME_SYM}/.rag-harness.json"
run_cmd "${T5_DIR}/sym_out.txt" "${T5_DIR}/sym_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T5_HOME_SYM}"
assert_rc 1 "T5 symlink config --install" "${T5_DIR}/sym_err.txt"
[[ -L "${T5_HOME_SYM}/.rag-harness.json" ]] || fail "T5 symlink config altered"
[[ "$(cat "${T5_DIR}/sym_target.json")" == "{}" ]] || fail "T5 symlink target overwritten"

T5_HOME_NAN="${T5_DIR}/home_nan"
mkdir -p "${T5_HOME_NAN}"
T5_NAN_RAW="{\"harness_path\": \"${REPO_ROOT}\", \"nan_val\": NaN}"
printf '%s\n' "${T5_NAN_RAW}" > "${T5_HOME_NAN}/.rag-harness.json"
run_cmd "${T5_DIR}/nan_out.txt" "${T5_DIR}/nan_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T5_HOME_NAN}"
assert_rc 3 "T5 NaN JSON --install" "${T5_DIR}/nan_err.txt"
[[ "$(cat "${T5_HOME_NAN}/.rag-harness.json")" == "${T5_NAN_RAW}" ]] || fail "T5 NaN JSON overwritten on --install"
[[ ! -e "${T5_HOME_NAN}/.claude/skills/rag-harness-router" ]] || fail "T5 symlink created despite NaN JSON"

T5_HOME_INF="${T5_DIR}/home_inf"
mkdir -p "${T5_HOME_INF}"
T5_INF_RAW="{\"harness_path\": \"${REPO_ROOT}\", \"inf_val\": Infinity}"
printf '%s\n' "${T5_INF_RAW}" > "${T5_HOME_INF}/.rag-harness.json"
run_cmd "${T5_DIR}/inf_out.txt" "${T5_DIR}/inf_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T5_HOME_INF}"
assert_rc 3 "T5 Infinity JSON --install" "${T5_DIR}/inf_err.txt"
[[ "$(cat "${T5_HOME_INF}/.rag-harness.json")" == "${T5_INF_RAW}" ]] || fail "T5 Infinity JSON overwritten on --install"
[[ ! -e "${T5_HOME_INF}/.claude/skills/rag-harness-router" ]] || fail "T5 symlink created despite Infinity JSON"

T5_HOME_NEGINF="${T5_DIR}/home_neginf"
mkdir -p "${T5_HOME_NEGINF}"
T5_NEGINF_RAW="{\"harness_path\": \"${REPO_ROOT}\", \"ninf_val\": -Infinity}"
printf '%s\n' "${T5_NEGINF_RAW}" > "${T5_HOME_NEGINF}/.rag-harness.json"
run_cmd "${T5_DIR}/neginf_out.txt" "${T5_DIR}/neginf_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T5_HOME_NEGINF}"
assert_rc 3 "T5 -Infinity JSON --install" "${T5_DIR}/neginf_err.txt"
[[ "$(cat "${T5_HOME_NEGINF}/.rag-harness.json")" == "${T5_NEGINF_RAW}" ]] || fail "T5 -Infinity JSON overwritten on --install"
[[ ! -e "${T5_HOME_NEGINF}/.claude/skills/rag-harness-router" ]] || fail "T5 symlink created despite -Infinity JSON"

pass "T5 invalid/non-RFC8259 JSON rejected (exit 3) and symlink config rejected (exit 1)"

# ─── Test 6: --check on real repo passes (exit 0) ──────────────────
T6_DIR="${SCRATCH_BASE}/t6"
mkdir -p "${T6_DIR}"
run_cmd "${T6_DIR}/out.txt" "${T6_DIR}/err.txt" \
  bash "${INSTALL_SH}" --check
assert_rc 0 "T6 --check real repo" "${T6_DIR}/err.txt"
grep -q "OK" "${T6_DIR}/out.txt" || fail "T6 --check output missing OK"
pass "T6 --check passes on real repo"

# ─── Test 7: --check --root <scratch-copy> negative tests ────────────
T7_DIR="${SCRATCH_BASE}/t7"
make_check_copy() {
  local dest="${1}"
  mkdir -p "${dest}/setup/rag-lib/teamwork"
  cp -R "${REPO_ROOT}/skills" "${dest}/skills"
  cp "${RAG_LIB_DIR}/rag_mcp.py" "${dest}/setup/rag-lib/rag_mcp.py"
  cp "${RAG_LIB_DIR}/teamwork/tw_adapter.py" "${dest}/setup/rag-lib/teamwork/tw_adapter.py"
}

# 7a: baseline copy passes
T7_BASE="${T7_DIR}/base"
make_check_copy "${T7_BASE}"
run_cmd "${T7_DIR}/base_out.txt" "${T7_DIR}/base_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_BASE}"
assert_rc 0 "T7 baseline scratch copy" "${T7_DIR}/base_err.txt"

# 7b: missing required skill file
T7_MISSING_SKILL="${T7_DIR}/missing_skill"
make_check_copy "${T7_MISSING_SKILL}"
rm -f "${T7_MISSING_SKILL}/skills/agents/openai.yaml"
run_cmd "${T7_DIR}/ms_out.txt" "${T7_DIR}/ms_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_MISSING_SKILL}"
assert_rc 1 "T7a missing required skill file" "${T7_DIR}/ms_err.txt"

# 7c: SKILL.md missing description
T7_NO_DESC="${T7_DIR}/no_desc"
make_check_copy "${T7_NO_DESC}"
cat > "${T7_NO_DESC}/skills/SKILL.md" <<'EOF'
---
harness_type: rule
name: rag-harness-router
---

# rag-harness-router
EOF
run_cmd "${T7_DIR}/nd_out.txt" "${T7_DIR}/nd_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_NO_DESC}"
assert_rc 1 "T7b SKILL.md missing description" "${T7_DIR}/nd_err.txt"

# 7d: skills/ contains forbidden term (constructed via concatenation)
T7_LEAK="${T7_DIR}/leak"
make_check_copy "${T7_LEAK}"
FORBIDDEN_WORD="ga""s-harness"
printf 'leaked term: %s\n' "${FORBIDDEN_WORD}" > "${T7_LEAK}/skills/leak.md"
run_cmd "${T7_DIR}/lk_out.txt" "${T7_DIR}/lk_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_LEAK}"
assert_rc 1 "T7c skills/ contains forbidden term" "${T7_DIR}/lk_err.txt"

# 7e: missing rag_mcp.py
T7_NO_MCP="${T7_DIR}/no_mcp"
make_check_copy "${T7_NO_MCP}"
rm -f "${T7_NO_MCP}/setup/rag-lib/rag_mcp.py"
run_cmd "${T7_DIR}/nm_out.txt" "${T7_DIR}/nm_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_NO_MCP}"
assert_rc 1 "T7d missing rag_mcp.py" "${T7_DIR}/nm_err.txt"

# 7f: missing tw_adapter.py
T7_NO_TW="${T7_DIR}/no_tw"
make_check_copy "${T7_NO_TW}"
rm -f "${T7_NO_TW}/setup/rag-lib/teamwork/tw_adapter.py"
run_cmd "${T7_DIR}/ntw_out.txt" "${T7_DIR}/ntw_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_NO_TW}"
assert_rc 1 "T7e missing tw_adapter.py" "${T7_DIR}/ntw_err.txt"

# 7g: missing referenced shared sub-file
T7_NO_DELEGATION="${T7_DIR}/no_delegation"
make_check_copy "${T7_NO_DELEGATION}"
rm -f "${T7_NO_DELEGATION}/skills/shared/delegation.md"
run_cmd "${T7_DIR}/ndel_out.txt" "${T7_DIR}/ndel_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_NO_DELEGATION}"
assert_rc 1 "T7f missing referenced shared sub-file" "${T7_DIR}/ndel_err.txt"
grep -qF "ERROR: referenced non-empty skill sub-file missing: skills/shared/delegation.md" "${T7_DIR}/ndel_err.txt" \
  || fail "T7f missing referenced sub-file diagnostic"

# 7h: invalid UTF-8 in skills/shared/ai-operations.md and skills/SKILL.md (single-line, no abs paths)
T7_BAD_UTF8_AIOPS="${T7_DIR}/bad_utf8_aiops"
make_check_copy "${T7_BAD_UTF8_AIOPS}"
printf 'bad\377\376utf8\n' > "${T7_BAD_UTF8_AIOPS}/skills/shared/ai-operations.md"
run_cmd "${T7_DIR}/bu_ai_out.txt" "${T7_DIR}/bu_ai_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_BAD_UTF8_AIOPS}"
assert_rc 1 "T7h invalid UTF-8 in skills/shared/ai-operations.md" "${T7_DIR}/bu_ai_err.txt"
[[ "$(wc -l < "${T7_DIR}/bu_ai_err.txt" | tr -d ' ')" == "1" ]] || fail "T7h ai-operations.md stderr not single-line"
grep -qF "ERROR: cannot read skills/shared/ai-operations.md:" "${T7_DIR}/bu_ai_err.txt" \
  || fail "T7h ai-operations.md missing masked relative error"
! grep -qF "${T7_DIR}" "${T7_DIR}/bu_ai_err.txt" || fail "T7h ai-operations.md leaked T7_DIR"
! grep -qE '(^|[[:space:]:])/[^[:space:]]+/' "${T7_DIR}/bu_ai_err.txt" || fail "T7h ai-operations.md leaked absolute path"

T7_BAD_UTF8_SKILL="${T7_DIR}/bad_utf8_skill"
make_check_copy "${T7_BAD_UTF8_SKILL}"
printf 'bad\377\376utf8\n' > "${T7_BAD_UTF8_SKILL}/skills/SKILL.md"
run_cmd "${T7_DIR}/bu_sk_out.txt" "${T7_DIR}/bu_sk_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_BAD_UTF8_SKILL}"
assert_rc 1 "T7h invalid UTF-8 in skills/SKILL.md" "${T7_DIR}/bu_sk_err.txt"
[[ "$(wc -l < "${T7_DIR}/bu_sk_err.txt" | tr -d ' ')" == "1" ]] || fail "T7h SKILL.md stderr not single-line"
grep -qF "ERROR: cannot read skills/SKILL.md:" "${T7_DIR}/bu_sk_err.txt" \
  || fail "T7h SKILL.md missing masked relative error"
! grep -qF "${T7_DIR}" "${T7_DIR}/bu_sk_err.txt" || fail "T7h SKILL.md leaked T7_DIR"
! grep -qE '(^|[[:space:]:])/[^[:space:]]+/' "${T7_DIR}/bu_sk_err.txt" || fail "T7h SKILL.md leaked absolute path"

# 7i: unreadable skills/shared/ai-operations.md (single-line, no abs paths; non-root only)
if [[ "$(id -u)" -ne 0 ]]; then
  T7_UNREADABLE="${T7_DIR}/unreadable_aiops"
  make_check_copy "${T7_UNREADABLE}"
  chmod 000 "${T7_UNREADABLE}/skills/shared/ai-operations.md"
  run_cmd "${T7_DIR}/ur_out.txt" "${T7_DIR}/ur_err.txt" \
    bash "${INSTALL_SH}" --check --root "${T7_UNREADABLE}"
  chmod 644 "${T7_UNREADABLE}/skills/shared/ai-operations.md"
  assert_rc 1 "T7i unreadable skills/shared/ai-operations.md" "${T7_DIR}/ur_err.txt"
  [[ "$(wc -l < "${T7_DIR}/ur_err.txt" | tr -d ' ')" == "1" ]] || fail "T7i stderr not single-line"
  grep -qF "ERROR: cannot read skills/shared/ai-operations.md:" "${T7_DIR}/ur_err.txt" \
    || fail "T7i missing masked relative error"
  ! grep -qF "${T7_DIR}" "${T7_DIR}/ur_err.txt" || fail "T7i leaked T7_DIR"
  ! grep -qE '(^|[[:space:]:])/[^[:space:]]+/' "${T7_DIR}/ur_err.txt" || fail "T7i leaked absolute path"
fi

# 7j: invalid single-quoted YAML scalar with external absolute path in SKILL.md frontmatter
T7_BAD_YAML="${T7_DIR}/bad_yaml"
make_check_copy "${T7_BAD_YAML}"
T7_EXT_SECRET_PATH="${T7_DIR}/external-secret/notes"
cat > "${T7_BAD_YAML}/skills/SKILL.md" <<EOF
---
harness_type: rule
name: rag-harness-router
description: '${T7_EXT_SECRET_PATH}'
---

# rag-harness-router
EOF
run_cmd "${T7_DIR}/by_out.txt" "${T7_DIR}/by_err.txt" \
  bash "${INSTALL_SH}" --check --root "${T7_BAD_YAML}"
assert_rc 1 "T7j invalid YAML scalar with external path" "${T7_DIR}/by_err.txt"
[[ "$(wc -l < "${T7_DIR}/by_err.txt" | tr -d ' ')" == "1" ]] || fail "T7j stderr not single-line"
grep -qF "ERROR: invalid skills/SKILL.md frontmatter" "${T7_DIR}/by_err.txt" \
  || fail "T7j missing frontmatter error diagnostic"
! grep -qF "external-secret" "${T7_DIR}/by_err.txt" || fail "T7j leaked external-secret scalar"
! grep -qF "${T7_DIR}" "${T7_DIR}/by_err.txt" || fail "T7j leaked T7_DIR"
! grep -qE '(^|[[:space:]:"'\''])/[^[:space:]]+/' "${T7_DIR}/by_err.txt" || fail "T7j leaked absolute path"
pass "T7 --check --root negative tests all exit 1"

# ─── Test 8: --print-workflow-cmd ──────────────────────────────────
T8_DIR="${SCRATCH_BASE}/t8"
T8_HOME="${T8_DIR}/home"
mkdir -p "${T8_HOME}"
WF_HANDLE="slam""0504"
WF_URL="https""://github.com/${WF_HANDLE}/workflow"

# Fallback default DB path
run_cmd "${T8_DIR}/def_out.txt" "${T8_DIR}/def_err.txt" \
  bash "${INSTALL_SH}" --print-workflow-cmd --home "${T8_HOME}"
assert_rc 0 "T8 --print-workflow-cmd default" "${T8_DIR}/def_err.txt"
grep -q -- "--with-rag" "${T8_DIR}/def_out.txt" || fail "T8 missing --with-rag"
grep -q -- "--rag-db" "${T8_DIR}/def_out.txt" || fail "T8 missing --rag-db"
grep -qF "${WF_URL}" "${T8_DIR}/def_out.txt" || fail "T8 missing workflow URL"
grep -qF "${T8_HOME}/.local/share/rag-harness/rag.sqlite" "${T8_DIR}/def_out.txt" || fail "T8 missing default db path"

# Read db_path from ~/.rag-harness.json
T8_CFG_DB="${T8_DIR}/from-cfg.sqlite"
python3 - "${T8_HOME}/.rag-harness.json" "${REPO_ROOT}" "${T8_CFG_DB}" <<'PYEOF'
import json, sys
with open(sys.argv[1], "w", encoding="utf-8") as handle:
    json.dump({"harness_path": sys.argv[2], "db_path": sys.argv[3]}, handle)
PYEOF
run_cmd "${T8_DIR}/cfg_out.txt" "${T8_DIR}/cfg_err.txt" \
  bash "${INSTALL_SH}" --print-workflow-cmd --home "${T8_HOME}"
assert_rc 0 "T8 --print-workflow-cmd from config" "${T8_DIR}/cfg_err.txt"
grep -qF "${T8_CFG_DB}" "${T8_DIR}/cfg_out.txt" || fail "T8 missing db_path from config"

# Override with --db
T8_OVR_DB="${T8_DIR}/override.sqlite"
run_cmd "${T8_DIR}/ovr_out.txt" "${T8_DIR}/ovr_err.txt" \
  bash "${INSTALL_SH}" --print-workflow-cmd --home "${T8_HOME}" --db "${T8_OVR_DB}"
assert_rc 0 "T8 --print-workflow-cmd --db override" "${T8_DIR}/ovr_err.txt"
grep -qF "${T8_OVR_DB}" "${T8_DIR}/ovr_out.txt" || fail "T8 missing overridden db_path"
pass "T8 --print-workflow-cmd outputs --with-rag, --rag-db, and whitelisted URL"

# ─── Test 9: usage errors (exit 64) and --help (exit 0) ────────────
T9_DIR="${SCRATCH_BASE}/t9"
mkdir -p "${T9_DIR}"

run_cmd "${T9_DIR}/noargs_out.txt" "${T9_DIR}/noargs_err.txt" \
  bash "${INSTALL_SH}"
assert_rc 64 "T9 no arguments" "${T9_DIR}/noargs_err.txt"
[[ "$(wc -l < "${T9_DIR}/noargs_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 noargs stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/noargs_err.txt" || fail "T9 noargs missing ERROR:"

run_cmd "${T9_DIR}/unk_out.txt" "${T9_DIR}/unk_err.txt" \
  bash "${INSTALL_SH}" --unknown-mode
assert_rc 64 "T9 unknown mode" "${T9_DIR}/unk_err.txt"
[[ "$(wc -l < "${T9_DIR}/unk_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 unknown mode stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/unk_err.txt" || fail "T9 unknown mode missing ERROR:"

run_cmd "${T9_DIR}/nokb_out.txt" "${T9_DIR}/nokb_err.txt" \
  bash "${INSTALL_SH}" --init --profile "${ACME_PROFILE}" --home "${T9_DIR}/home"
assert_rc 64 "T9 --init missing --kb" "${T9_DIR}/nokb_err.txt"

run_cmd "${T9_DIR}/nosrc_out.txt" "${T9_DIR}/nosrc_err.txt" \
  bash "${INSTALL_SH}" --init --home "${T9_DIR}/home"
assert_rc 64 "T9 --init missing --example/--profile+--kb" "${T9_DIR}/nosrc_err.txt"

run_cmd "${T9_DIR}/mix_out.txt" "${T9_DIR}/mix_err.txt" \
  bash "${INSTALL_SH}" --init --example --profile "${ACME_PROFILE}" --kb "${ACME_CORPUS}" --home "${T9_DIR}/home"
assert_rc 64 "T9 --init --example mixed with --profile" "${T9_DIR}/mix_err.txt"

run_cmd "${T9_DIR}/chkarg_out.txt" "${T9_DIR}/chkarg_err.txt" \
  bash "${INSTALL_SH}" --check --root
assert_rc 64 "T9 --check --root missing value" "${T9_DIR}/chkarg_err.txt"
[[ "$(wc -l < "${T9_DIR}/chkarg_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 --check --root missing value stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/chkarg_err.txt" || fail "T9 --check --root missing value missing ERROR:"

run_cmd "${T9_DIR}/uninst_unk_out.txt" "${T9_DIR}/uninst_unk_err.txt" \
  bash "${INSTALL_SH}" --uninstall --unknown-opt
assert_rc 64 "T9 --uninstall unknown option" "${T9_DIR}/uninst_unk_err.txt"
[[ "$(wc -l < "${T9_DIR}/uninst_unk_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 --uninstall unknown option stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/uninst_unk_err.txt" || fail "T9 --uninstall unknown option missing ERROR:"

run_cmd "${T9_DIR}/chk_unk_out.txt" "${T9_DIR}/chk_unk_err.txt" \
  bash "${INSTALL_SH}" --check --unknown-flag
assert_rc 64 "T9 --check unknown flag" "${T9_DIR}/chk_unk_err.txt"
[[ "$(wc -l < "${T9_DIR}/chk_unk_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 --check unknown flag stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/chk_unk_err.txt" || fail "T9 --check unknown flag missing ERROR:"
! grep -qF "${T9_DIR}" "${T9_DIR}/chk_unk_err.txt" || fail "T9 --check unknown flag leaked T9_DIR"
! grep -qE '(^|[[:space:]:"'\''])/[^[:space:]]+/' "${T9_DIR}/chk_unk_err.txt" || fail "T9 --check unknown flag leaked absolute path"

run_cmd "${T9_DIR}/chk_path_out.txt" "${T9_DIR}/chk_path_err.txt" \
  bash "${INSTALL_SH}" --check "${T9_DIR}/private-arg"
assert_rc 64 "T9 --check path argument masked" "${T9_DIR}/chk_path_err.txt"
[[ "$(wc -l < "${T9_DIR}/chk_path_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 --check path arg stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/chk_path_err.txt" || fail "T9 --check path arg missing ERROR:"
! grep -qF "${T9_DIR}" "${T9_DIR}/chk_path_err.txt" || fail "T9 --check path arg leaked T9_DIR"
! grep -qF "private-arg" "${T9_DIR}/chk_path_err.txt" || fail "T9 --check path arg leaked private-arg"
! grep -qE '(^|[[:space:]:"'\''])/[^[:space:]]+/' "${T9_DIR}/chk_path_err.txt" || fail "T9 --check path arg leaked absolute path"

run_cmd "${T9_DIR}/chk_nl_out.txt" "${T9_DIR}/chk_nl_err.txt" \
  bash "${INSTALL_SH}" --check $'--unknown\nsecond-line'
assert_rc 64 "T9 --check newline unknown option" "${T9_DIR}/chk_nl_err.txt"
[[ "$(wc -l < "${T9_DIR}/chk_nl_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 --check newline unknown option stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/chk_nl_err.txt" || fail "T9 --check newline unknown option missing ERROR:"
! grep -qF "second-line" "${T9_DIR}/chk_nl_err.txt" || fail "T9 --check newline unknown option leaked second-line"
! grep -qE '(^|[[:space:]:"'\''])/[^[:space:]]+/' "${T9_DIR}/chk_nl_err.txt" || fail "T9 --check newline unknown option leaked path"

run_cmd "${T9_DIR}/mode_nl_out.txt" "${T9_DIR}/mode_nl_err.txt" \
  bash "${INSTALL_SH}" $'--bad\nmode'
assert_rc 64 "T9 newline unknown mode" "${T9_DIR}/mode_nl_err.txt"
[[ "$(wc -l < "${T9_DIR}/mode_nl_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 newline unknown mode stderr not single-line"
grep -qF "ERROR: unknown mode: <arg>" "${T9_DIR}/mode_nl_err.txt" || fail "T9 newline unknown mode missing masked ERROR:"
! grep -qF -- "--bad" "${T9_DIR}/mode_nl_err.txt" || fail "T9 newline unknown mode leaked --bad"
! grep -qE '^mode$' "${T9_DIR}/mode_nl_err.txt" || fail "T9 newline unknown mode leaked second line"
! grep -qE '(^|[[:space:]:"'\''])/[^[:space:]]+/' "${T9_DIR}/mode_nl_err.txt" || fail "T9 newline unknown mode leaked path"

run_cmd "${T9_DIR}/chk_path_nl_out.txt" "${T9_DIR}/chk_path_nl_err.txt" \
  bash "${INSTALL_SH}" --check $'/tmp-probe\nsecond-line'
assert_rc 64 "T9 --check path+newline argument" "${T9_DIR}/chk_path_nl_err.txt"
[[ "$(wc -l < "${T9_DIR}/chk_path_nl_err.txt" | tr -d ' ')" == "1" ]] || fail "T9 --check path+newline stderr not single-line"
grep -qF "ERROR:" "${T9_DIR}/chk_path_nl_err.txt" || fail "T9 --check path+newline missing ERROR:"
! grep -qF "second-line" "${T9_DIR}/chk_path_nl_err.txt" || fail "T9 --check path+newline leaked second-line"
! grep -qF "tmp-probe" "${T9_DIR}/chk_path_nl_err.txt" || fail "T9 --check path+newline leaked tmp-probe"
! grep -qE '(^|[[:space:]:"'\''])/[^[:space:]]+/' "${T9_DIR}/chk_path_nl_err.txt" || fail "T9 --check path+newline leaked path"

run_cmd "${T9_DIR}/help_out.txt" "${T9_DIR}/help_err.txt" \
  bash "${INSTALL_SH}" --help
assert_rc 0 "T9 --help" "${T9_DIR}/help_err.txt"
grep -q -- "--init" "${T9_DIR}/help_out.txt" || fail "T9 --help missing --init"
grep -q -- "--uninstall" "${T9_DIR}/help_out.txt" || fail "T9 --help missing --uninstall"
pass "T9 usage errors exit 64 and --help exits 0"

# ─── Test 10: --uninstall ownership-verified safe removal ──────────
T10_DIR="${SCRATCH_BASE}/t10"
mkdir -p "${T10_DIR}"

sha256_py() {
  python3 -c 'import hashlib, sys; print(hashlib.sha256(open(sys.argv[1], "rb").read()).hexdigest())' "${1}"
}

# 10a: Owned install -> uninstall removes symlinks & config, preserves neighbors & sqlite DB
T10A_HOME="${T10_DIR}/home_owned"
run_cmd "${T10_DIR}/a_init_out.txt" "${T10_DIR}/a_init_err.txt" \
  bash "${INSTALL_SH}" --init --example --home "${T10A_HOME}"
assert_rc 0 "T10a --init --example" "${T10_DIR}/a_init_err.txt"

run_cmd "${T10_DIR}/a_inst_out.txt" "${T10_DIR}/a_inst_err.txt" \
  bash "${INSTALL_SH}" --install --home "${T10A_HOME}"
assert_rc 0 "T10a --install" "${T10_DIR}/a_inst_err.txt"

mkdir -p "${T10A_HOME}/.claude/skills/other-skill" "${T10A_HOME}/.agents/skills/other-agent-skill"
printf '%s\n' "claude-neighbor-keep" > "${T10A_HOME}/.claude/skills/other-skill/sentinel.txt"
printf '%s\n' "codex-neighbor-keep" > "${T10A_HOME}/.agents/skills/other-agent-skill/sentinel.txt"
T10A_DB="${T10A_HOME}/.local/share/rag-harness/rag.sqlite"
T10A_DB_SHA_BEFORE="$(sha256_py "${T10A_DB}")"

run_cmd "${T10_DIR}/a_uninst_out.txt" "${T10_DIR}/a_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10A_HOME}"
assert_rc 0 "T10a --uninstall" "${T10_DIR}/a_uninst_err.txt"

[[ ! -e "${T10A_HOME}/.claude/skills/rag-harness-router" && ! -L "${T10A_HOME}/.claude/skills/rag-harness-router" ]] || fail "T10a Claude symlink was not removed"
[[ ! -e "${T10A_HOME}/.agents/skills/rag-harness-router" && ! -L "${T10A_HOME}/.agents/skills/rag-harness-router" ]] || fail "T10a Codex symlink was not removed"
[[ ! -e "${T10A_HOME}/.rag-harness.json" && ! -L "${T10A_HOME}/.rag-harness.json" ]] || fail "T10a config was not removed"
[[ -d "${T10A_HOME}/.claude/skills" ]] || fail "T10a .claude/skills parent dir was removed"
[[ -d "${T10A_HOME}/.agents/skills" ]] || fail "T10a .agents/skills parent dir was removed"
[[ "$(cat "${T10A_HOME}/.claude/skills/other-skill/sentinel.txt")" == "claude-neighbor-keep" ]] || fail "T10a Claude neighbor sentinel altered"
[[ "$(cat "${T10A_HOME}/.agents/skills/other-agent-skill/sentinel.txt")" == "codex-neighbor-keep" ]] || fail "T10a Codex neighbor sentinel altered"
[[ -f "${T10A_DB}" ]] || fail "T10a sqlite db was removed"
[[ "$(sha256_py "${T10A_DB}")" == "${T10A_DB_SHA_BEFORE}" ]] || fail "T10a sqlite db content changed"
grep -q "removed: ${T10A_HOME}/.claude/skills/rag-harness-router" "${T10_DIR}/a_uninst_out.txt" || fail "T10a missing Claude removal message"
grep -q "removed: ${T10A_HOME}/.agents/skills/rag-harness-router" "${T10_DIR}/a_uninst_out.txt" || fail "T10a missing Codex removal message"
grep -q "removed: ${T10A_HOME}/.rag-harness.json" "${T10_DIR}/a_uninst_out.txt" || fail "T10a missing config removal message"
pass "T10a --uninstall removes owned symlinks/config and preserves neighbor sentinels & sqlite DB"

# 10b: Idempotent re-run of --uninstall
run_cmd "${T10_DIR}/b_uninst_out.txt" "${T10_DIR}/b_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10A_HOME}"
assert_rc 0 "T10b idempotent --uninstall" "${T10_DIR}/b_uninst_err.txt"
grep -q "does not exist" "${T10_DIR}/b_uninst_out.txt" || fail "T10b missing skip reason"
[[ "$(cat "${T10A_HOME}/.claude/skills/other-skill/sentinel.txt")" == "claude-neighbor-keep" ]] || fail "T10b Claude neighbor sentinel altered"
[[ "$(cat "${T10A_HOME}/.agents/skills/other-agent-skill/sentinel.txt")" == "codex-neighbor-keep" ]] || fail "T10b Codex neighbor sentinel altered"
[[ "$(sha256_py "${T10A_DB}")" == "${T10A_DB_SHA_BEFORE}" ]] || fail "T10b sqlite db altered"
pass "T10b repeated --uninstall is idempotent and exits 0"

# 10c: Foreign symlink (points elsewhere + dangling symlink) preserved
T10C_HOME="${T10_DIR}/home_foreign_sym"
T10C_FOREIGN="${T10_DIR}/foreign_skills"
mkdir -p "${T10C_FOREIGN}" "${T10C_HOME}/.claude/skills" "${T10C_HOME}/.agents/skills"
printf '%s\n' "foreign-target-sentinel" > "${T10C_FOREIGN}/sentinel.txt"
ln -s "${T10C_FOREIGN}" "${T10C_HOME}/.claude/skills/rag-harness-router"
ln -s "${T10_DIR}/dangling_target" "${T10C_HOME}/.agents/skills/rag-harness-router"

run_cmd "${T10_DIR}/c_uninst_out.txt" "${T10_DIR}/c_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10C_HOME}"
assert_rc 0 "T10c foreign symlink --uninstall" "${T10_DIR}/c_uninst_err.txt"
[[ -L "${T10C_HOME}/.claude/skills/rag-harness-router" ]] || fail "T10c foreign Claude symlink removed"
[[ "$(readlink "${T10C_HOME}/.claude/skills/rag-harness-router")" == "${T10C_FOREIGN}" ]] || fail "T10c foreign Claude symlink target changed"
[[ -L "${T10C_HOME}/.agents/skills/rag-harness-router" ]] || fail "T10c dangling Codex symlink removed"
[[ "$(readlink "${T10C_HOME}/.agents/skills/rag-harness-router")" == "${T10_DIR}/dangling_target" ]] || fail "T10c dangling Codex symlink target changed"
[[ "$(cat "${T10C_FOREIGN}/sentinel.txt")" == "foreign-target-sentinel" ]] || fail "T10c foreign target sentinel altered"
grep -q "skip: ${T10C_HOME}/.claude/skills/rag-harness-router" "${T10_DIR}/c_uninst_out.txt" || fail "T10c missing Claude skip message"
grep -q "skip: ${T10C_HOME}/.agents/skills/rag-harness-router" "${T10_DIR}/c_uninst_out.txt" || fail "T10c missing Codex skip message"
pass "T10c foreign and dangling symlinks preserved"

# 10d: Non-symlink real directory and real file at rag-harness-router preserved
T10D_HOME="${T10_DIR}/home_nonsym"
mkdir -p "${T10D_HOME}/.claude/skills/rag-harness-router" "${T10D_HOME}/.agents/skills"
printf '%s\n' "real-dir-sentinel" > "${T10D_HOME}/.claude/skills/rag-harness-router/sentinel.txt"
printf '%s\n' "real-file-sentinel" > "${T10D_HOME}/.agents/skills/rag-harness-router"

run_cmd "${T10_DIR}/d_uninst_out.txt" "${T10_DIR}/d_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10D_HOME}"
assert_rc 0 "T10d non-symlink --uninstall" "${T10_DIR}/d_uninst_err.txt"
[[ -d "${T10D_HOME}/.claude/skills/rag-harness-router" && ! -L "${T10D_HOME}/.claude/skills/rag-harness-router" ]] || fail "T10d real dir removed"
[[ "$(cat "${T10D_HOME}/.claude/skills/rag-harness-router/sentinel.txt")" == "real-dir-sentinel" ]] || fail "T10d real dir sentinel altered"
[[ -f "${T10D_HOME}/.agents/skills/rag-harness-router" && ! -L "${T10D_HOME}/.agents/skills/rag-harness-router" ]] || fail "T10d real file removed"
[[ "$(cat "${T10D_HOME}/.agents/skills/rag-harness-router")" == "real-file-sentinel" ]] || fail "T10d real file sentinel altered"
grep -q "not a symlink" "${T10_DIR}/d_uninst_out.txt" || fail "T10d missing non-symlink skip reason"
pass "T10d non-symlink dir and file preserved"

# 10e: Config owned by another checkout preserved
T10E_HOME="${T10_DIR}/home_other_checkout"
T10E_OTHER_REPO="${T10_DIR}/other_checkout_repo"
mkdir -p "${T10E_HOME}" "${T10E_OTHER_REPO}"
T10E_CFG_RAW="{\"harness_path\": \"${T10E_OTHER_REPO}\", \"db_path\": \"${T10_DIR}/other.sqlite\"}"
printf '%s\n' "${T10E_CFG_RAW}" > "${T10E_HOME}/.rag-harness.json"

run_cmd "${T10_DIR}/e_uninst_out.txt" "${T10_DIR}/e_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10E_HOME}"
assert_rc 0 "T10e other checkout config --uninstall" "${T10_DIR}/e_uninst_err.txt"
[[ -f "${T10E_HOME}/.rag-harness.json" && ! -L "${T10E_HOME}/.rag-harness.json" ]] || fail "T10e other checkout config removed"
[[ "$(cat "${T10E_HOME}/.rag-harness.json")" == "${T10E_CFG_RAW}" ]] || fail "T10e other checkout config content altered"
grep -q "does not match" "${T10_DIR}/e_uninst_out.txt" || fail "T10e missing ownership mismatch skip reason"
pass "T10e config owned by another checkout preserved"

# 10f: Config containing invalid JSON preserved
T10F_HOME="${T10_DIR}/home_bad_json"
mkdir -p "${T10F_HOME}"
printf '%s' "{invalid-json-preserve" > "${T10F_HOME}/.rag-harness.json"

run_cmd "${T10_DIR}/f_uninst_out.txt" "${T10_DIR}/f_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10F_HOME}"
assert_rc 0 "T10f invalid JSON config --uninstall" "${T10_DIR}/f_uninst_err.txt"
[[ -f "${T10F_HOME}/.rag-harness.json" && ! -L "${T10F_HOME}/.rag-harness.json" ]] || fail "T10f invalid JSON config removed"
[[ "$(cat "${T10F_HOME}/.rag-harness.json")" == "{invalid-json-preserve" ]] || fail "T10f invalid JSON config content altered"
grep -q "invalid JSON" "${T10_DIR}/f_uninst_out.txt" || fail "T10f missing invalid JSON skip reason"
pass "T10f invalid JSON config preserved"

# 10g: Config as symlink pointing to a sentinel file preserved (even if target has matching harness_path)
T10G_HOME="${T10_DIR}/home_sym_cfg"
mkdir -p "${T10G_HOME}"
T10G_TARGET="${T10_DIR}/cfg_sentinel_target.json"
printf '{"harness_path": "%s"}\n' "${REPO_ROOT}" > "${T10G_TARGET}"
T10G_TARGET_SHA="$(sha256_py "${T10G_TARGET}")"
ln -s "${T10G_TARGET}" "${T10G_HOME}/.rag-harness.json"

run_cmd "${T10_DIR}/g_uninst_out.txt" "${T10_DIR}/g_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10G_HOME}"
assert_rc 0 "T10g symlink config --uninstall" "${T10_DIR}/g_uninst_err.txt"
[[ -L "${T10G_HOME}/.rag-harness.json" ]] || fail "T10g symlink config removed"
[[ -f "${T10G_TARGET}" ]] || fail "T10g symlink target sentinel removed"
[[ "$(sha256_py "${T10G_TARGET}")" == "${T10G_TARGET_SHA}" ]] || fail "T10g symlink target sentinel content altered"
grep -q "is a symlink" "${T10_DIR}/g_uninst_out.txt" || fail "T10g missing symlink skip reason"
pass "T10g symlink config and target sentinel preserved"

# 10h: Config containing NaN (even with matching harness_path) preserved
T10H_HOME="${T10_DIR}/home_nan_cfg"
mkdir -p "${T10H_HOME}"
T10H_RAW="{\"harness_path\": \"${REPO_ROOT}\", \"bad\": NaN}"
printf '%s\n' "${T10H_RAW}" > "${T10H_HOME}/.rag-harness.json"

run_cmd "${T10_DIR}/h_uninst_out.txt" "${T10_DIR}/h_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10H_HOME}"
assert_rc 0 "T10h NaN config --uninstall" "${T10_DIR}/h_uninst_err.txt"
[[ -f "${T10H_HOME}/.rag-harness.json" && ! -L "${T10H_HOME}/.rag-harness.json" ]] || fail "T10h NaN config removed"
[[ "$(cat "${T10H_HOME}/.rag-harness.json")" == "${T10H_RAW}" ]] || fail "T10h NaN config content altered"
grep -q "invalid JSON" "${T10_DIR}/h_uninst_out.txt" || fail "T10h missing invalid JSON skip reason"
pass "T10h NaN config preserved even with matching harness_path"

# 10i: Config containing Infinity (even with matching harness_path) preserved
T10I_HOME="${T10_DIR}/home_inf_cfg"
mkdir -p "${T10I_HOME}"
T10I_RAW="{\"harness_path\": \"${REPO_ROOT}\", \"bad\": Infinity}"
printf '%s\n' "${T10I_RAW}" > "${T10I_HOME}/.rag-harness.json"

run_cmd "${T10_DIR}/i_uninst_out.txt" "${T10_DIR}/i_uninst_err.txt" \
  bash "${INSTALL_SH}" --uninstall --home "${T10I_HOME}"
assert_rc 0 "T10i Infinity config --uninstall" "${T10_DIR}/i_uninst_err.txt"
[[ -f "${T10I_HOME}/.rag-harness.json" && ! -L "${T10I_HOME}/.rag-harness.json" ]] || fail "T10i Infinity config removed"
[[ "$(cat "${T10I_HOME}/.rag-harness.json")" == "${T10I_RAW}" ]] || fail "T10i Infinity config content altered"
grep -q "invalid JSON" "${T10_DIR}/i_uninst_out.txt" || fail "T10i missing invalid JSON skip reason"
pass "T10i Infinity config preserved even with matching harness_path"

# ─── Test 11: --db path collision with config / skill symlinks / skills/ ──
T11_DIR="${SCRATCH_BASE}/t11"
T11_HOME="${T11_DIR}/fakehome"
mkdir -p "${T11_HOME}"

run_cmd "${T11_DIR}/cfg_out.txt" "${T11_DIR}/cfg_err.txt" \
  bash "${INSTALL_SH}" --init --example --db "${T11_HOME}/.rag-harness.json" --home "${T11_HOME}"
assert_rc 1 "T11a --init --db colliding with .rag-harness.json" "${T11_DIR}/cfg_err.txt"
[[ ! -e "${T11_HOME}/.rag-harness.json" && ! -L "${T11_HOME}/.rag-harness.json" ]] || fail "T11a created colliding .rag-harness.json"
grep -q "collides" "${T11_DIR}/cfg_err.txt" || fail "T11a missing collision diagnostic"

run_cmd "${T11_DIR}/claude_out.txt" "${T11_DIR}/claude_err.txt" \
  bash "${INSTALL_SH}" --init --example --db "${T11_HOME}/.claude/skills/rag-harness-router" --home "${T11_HOME}"
assert_rc 1 "T11b --init --db colliding with Claude skill symlink path" "${T11_DIR}/claude_err.txt"
[[ ! -e "${T11_HOME}/.claude/skills/rag-harness-router" ]] || fail "T11b created colliding Claude skill path"
[[ ! -e "${T11_HOME}/.rag-harness.json" ]] || fail "T11b wrote config despite collision"

run_cmd "${T11_DIR}/codex_out.txt" "${T11_DIR}/codex_err.txt" \
  bash "${INSTALL_SH}" --init --example --db "${T11_HOME}/.agents/skills/rag-harness-router" --home "${T11_HOME}"
assert_rc 1 "T11c --init --db colliding with Codex skill symlink path" "${T11_DIR}/codex_err.txt"
[[ ! -e "${T11_HOME}/.agents/skills/rag-harness-router" ]] || fail "T11c created colliding Codex skill path"
[[ ! -e "${T11_HOME}/.rag-harness.json" ]] || fail "T11c wrote config despite collision"

run_cmd "${T11_DIR}/skills_out.txt" "${T11_DIR}/skills_err.txt" \
  bash "${INSTALL_SH}" --init --example --db "${REPO_ROOT}/skills/colliding.sqlite" --home "${T11_HOME}"
assert_rc 1 "T11d --init --db inside skills/" "${T11_DIR}/skills_err.txt"
[[ ! -e "${REPO_ROOT}/skills/colliding.sqlite" ]] || fail "T11d created file inside skills/"
[[ ! -e "${T11_HOME}/.rag-harness.json" ]] || fail "T11d wrote config despite skills/ collision"

run_cmd "${T11_DIR}/inst_out.txt" "${T11_DIR}/inst_err.txt" \
  bash "${INSTALL_SH}" --install --db "${T11_HOME}/.rag-harness.json" --home "${T11_HOME}"
assert_rc 1 "T11e --install --db colliding with .rag-harness.json" "${T11_DIR}/inst_err.txt"
[[ ! -e "${T11_HOME}/.rag-harness.json" ]] || fail "T11e created colliding .rag-harness.json"
[[ ! -e "${T11_HOME}/.claude/skills/rag-harness-router" ]] || fail "T11e created symlink despite --db collision"

run_cmd "${T11_DIR}/cfg_upper_out.txt" "${T11_DIR}/cfg_upper_err.txt" \
  bash "${INSTALL_SH}" --init --example --db "${T11_HOME}/.RAG-HARNESS.JSON" --home "${T11_HOME}"
assert_rc 1 "T11f --init --db colliding with .RAG-HARNESS.JSON (case-insensitive)" "${T11_DIR}/cfg_upper_err.txt"
[[ ! -e "${T11_HOME}/.rag-harness.json" && ! -L "${T11_HOME}/.rag-harness.json" ]] || fail "T11f created .rag-harness.json"
[[ ! -e "${T11_HOME}/.RAG-HARNESS.JSON" && ! -L "${T11_HOME}/.RAG-HARNESS.JSON" ]] || fail "T11f created colliding .RAG-HARNESS.JSON"
grep -q "collides" "${T11_DIR}/cfg_upper_err.txt" || fail "T11f missing collision diagnostic"

run_cmd "${T11_DIR}/inst_upper_out.txt" "${T11_DIR}/inst_upper_err.txt" \
  bash "${INSTALL_SH}" --install --db "${T11_HOME}/.RAG-HARNESS.JSON" --home "${T11_HOME}"
assert_rc 1 "T11g --install --db colliding with .RAG-HARNESS.JSON (case-insensitive)" "${T11_DIR}/inst_upper_err.txt"
[[ ! -e "${T11_HOME}/.rag-harness.json" && ! -L "${T11_HOME}/.rag-harness.json" ]] || fail "T11g created .rag-harness.json"
[[ ! -e "${T11_HOME}/.RAG-HARNESS.JSON" && ! -L "${T11_HOME}/.RAG-HARNESS.JSON" ]] || fail "T11g created colliding .RAG-HARNESS.JSON"
[[ ! -e "${T11_HOME}/.claude/skills/rag-harness-router" ]] || fail "T11g created Claude symlink despite --db collision"
[[ ! -e "${T11_HOME}/.agents/skills/rag-harness-router" ]] || fail "T11g created Codex symlink despite --db collision"
grep -q "collides" "${T11_DIR}/inst_upper_err.txt" || fail "T11g missing collision diagnostic"

run_cmd "${T11_DIR}/claude_upper_out.txt" "${T11_DIR}/claude_upper_err.txt" \
  bash "${INSTALL_SH}" --init --example --db "${T11_HOME}/.CLAUDE/SKILLS/RAG-HARNESS-ROUTER" --home "${T11_HOME}"
assert_rc 1 "T11h --init --db colliding with uppercase Claude skill symlink path" "${T11_DIR}/claude_upper_err.txt"
[[ ! -e "${T11_HOME}/.claude/skills/rag-harness-router" && ! -e "${T11_HOME}/.CLAUDE/SKILLS/RAG-HARNESS-ROUTER" ]] || fail "T11h created colliding Claude skill path"
[[ ! -e "${T11_HOME}/.rag-harness.json" ]] || fail "T11h wrote config despite collision"
grep -q "collides" "${T11_DIR}/claude_upper_err.txt" || fail "T11h missing collision diagnostic"

run_cmd "${T11_DIR}/skills_upper_out.txt" "${T11_DIR}/skills_upper_err.txt" \
  bash "${INSTALL_SH}" --init --example --db "${REPO_ROOT}/SKILLS/colliding.sqlite" --home "${T11_HOME}"
assert_rc 1 "T11i --init --db inside uppercase SKILLS/" "${T11_DIR}/skills_upper_err.txt"
[[ ! -e "${REPO_ROOT}/skills/colliding.sqlite" && ! -e "${REPO_ROOT}/SKILLS/colliding.sqlite" ]] || fail "T11i created file inside skills/"
[[ ! -e "${T11_HOME}/.rag-harness.json" ]] || fail "T11i wrote config despite skills/ collision"
grep -q "collides" "${T11_DIR}/skills_upper_err.txt" || fail "T11i missing collision diagnostic"
pass "T11 --db collisions (including case-insensitive variants) with config, skill symlinks, and skills/ rejected (exit 1)"

# ─── Verify real $HOME was never touched ───────────────────────────
REAL_HOME_AFTER="$(snapshot_real_home "${HOME:-}")"
if [[ "${REAL_HOME_BEFORE}" != "${REAL_HOME_AFTER}" ]]; then
  fail "Real HOME changed during test run! before=${REAL_HOME_BEFORE} after=${REAL_HOME_AFTER}"
fi
pass "Real HOME untouched before/after test run"

echo "OK: all ${PASS_COUNT} test groups passed (${FAIL_COUNT} failed)"
