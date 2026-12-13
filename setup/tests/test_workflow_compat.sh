#!/usr/bin/env bash
# Compatibility test suite between rag-harness and adjacent workflow repo (macOS /bin/bash 3.2).
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${BASH_SOURCE[0]}")" && pwd -P)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../.." && pwd -P)"
WORKFLOW_DIR="${WORKFLOW_DIR:-$(cd "${REPO_ROOT}/.." && pwd)/workflow}"

if [[ ! -d "${WORKFLOW_DIR}" ]]; then
  printf 'ERROR: WORKFLOW_DIR does not exist: %s\n' "${WORKFLOW_DIR}" >&2
  exit 1
fi
WORKFLOW_DIR="$(cd "${WORKFLOW_DIR}" && pwd -P)"

if [[ ! -f "${WORKFLOW_DIR}/install.sh" ]]; then
  printf 'ERROR: missing %s/install.sh\n' "${WORKFLOW_DIR}" >&2
  exit 1
fi
if [[ ! -f "${WORKFLOW_DIR}/lib/workflow-common.sh" ]]; then
  printf 'ERROR: missing %s/lib/workflow-common.sh\n' "${WORKFLOW_DIR}" >&2
  exit 1
fi
if [[ ! -f "${WORKFLOW_DIR}/lib/wf-dispatch.sh" ]]; then
  printf 'ERROR: missing %s/lib/wf-dispatch.sh\n' "${WORKFLOW_DIR}" >&2
  exit 1
fi

TMP_DIR="${REPO_ROOT}/.scratch/test-wf-compat-$$"
cleanup() {
  rm -rf "${TMP_DIR}"
  rmdir "${REPO_ROOT}/.scratch" 2>/dev/null || true
}
trap cleanup EXIT

mkdir -p "${TMP_DIR}/fakehome" "${TMP_DIR}/mock-bin"

# Isolate from caller environment overrides
unset WORKFLOW_CONFIG XDG_CONFIG_HOME WORKFLOW_AGENTS_DIR WORKFLOW_DISABLE_MCP_ISOLATION || true
unset WORKFLOW_RAG_HARNESS_ROOT WORKFLOW_RAG_DB || true
unset WORKFLOW_AC_ROOT WORKFLOW_AC_PYTHON WORKFLOW_AC_CONFIG_DIR WORKFLOW_AC_LOCAL_CONFIG || true
export WORKFLOW_LANG="en"

echo "=== Running test_workflow_compat.sh ==="
echo "  REPO_ROOT:    ${REPO_ROOT}"
echo "  WORKFLOW_DIR: ${WORKFLOW_DIR}"

# (a) Source workflow-common.sh and verify wf_rag_harness_ok
# shellcheck source=/dev/null
source "${WORKFLOW_DIR}/lib/workflow-common.sh"
if ! wf_rag_harness_ok "${REPO_ROOT}"; then
  printf 'FAIL: wf_rag_harness_ok failed for %s\n' "${REPO_ROOT}" >&2
  exit 1
fi
echo "  PASS: (a) wf_rag_harness_ok returns 0"

# (b) workflow install.sh --non-interactive --dry-run --with-rag --rag-db
INSTALL_OUT="${TMP_DIR}/install_dry_run.out"
INSTALL_ERR="${TMP_DIR}/install_dry_run.err"
INSTALL_RC=0
WORKFLOW_HOME="${TMP_DIR}/fakehome" \
XDG_CONFIG_HOME="${TMP_DIR}/fakehome/.config" \
WORKFLOW_CONFIG="${TMP_DIR}/fakehome/.config/workflow/roles.conf" \
  bash "${WORKFLOW_DIR}/install.sh" \
    --non-interactive \
    --dry-run \
    --agents agy,claude,codex \
    --with-rag "${REPO_ROOT}" \
    --rag-db "${TMP_DIR}/rag.sqlite" >"${INSTALL_OUT}" 2>"${INSTALL_ERR}" || INSTALL_RC=$?

if [[ "${INSTALL_RC}" -ne 0 ]]; then
  printf 'FAIL: workflow install.sh --dry-run exited %s\n' "${INSTALL_RC}" >&2
  cat "${INSTALL_ERR}" >&2 || true
  exit 1
fi
if ! grep -qF "rag_harness_root=${REPO_ROOT}" "${INSTALL_OUT}"; then
  printf 'FAIL: install.sh output missing rag_harness_root=%s\n' "${REPO_ROOT}" >&2
  cat "${INSTALL_OUT}" >&2
  exit 1
fi
if ! grep -qF "rag_db_path=${TMP_DIR}/rag.sqlite" "${INSTALL_OUT}"; then
  printf 'FAIL: install.sh output missing rag_db_path=%s/rag.sqlite\n' "${TMP_DIR}" >&2
  cat "${INSTALL_OUT}" >&2
  exit 1
fi
if ! grep -qF "[DRY-RUN] mcp (agy):" "${INSTALL_OUT}" || \
   ! grep -qF "[DRY-RUN] mcp (claude):" "${INSTALL_OUT}" || \
   ! grep -qF "[DRY-RUN] mcp (codex):" "${INSTALL_OUT}"; then
  printf 'FAIL: install.sh output missing expected [DRY-RUN] mcp messages\n' >&2
  cat "${INSTALL_OUT}" >&2
  exit 1
fi
echo "  PASS: (b) workflow install.sh --non-interactive --dry-run --with-rag"

# (c) workflow lib/wf-dispatch.sh --dry-run and RAG guidance injection check
ROLES_CONF="${TMP_DIR}/roles.conf"
wf_cfg_write_rag "${ROLES_CONF}" "${WORKFLOW_DIR}" "agy,claude,codex" "agy" "claude" "codex" "" "teamwork-workflow,git-branch-workflow" "${REPO_ROOT}" "${TMP_DIR}/rag.sqlite"

PROMPT_FILE="${TMP_DIR}/prompt.txt"
printf '%s\n' "Audit the workspace strictly read-only." > "${PROMPT_FILE}"

DISPATCH_DRY_OUT="${TMP_DIR}/dispatch_dry.out"
DISPATCH_DRY_ERR="${TMP_DIR}/dispatch_dry.err"
DISPATCH_DRY_RC=0
WORKFLOW_HOME="${TMP_DIR}/fakehome" \
WORKFLOW_CONFIG="${ROLES_CONF}" \
  bash "${WORKFLOW_DIR}/lib/wf-dispatch.sh" \
    --role auditor \
    --workdir "${REPO_ROOT}" \
    --prompt-file "${PROMPT_FILE}" \
    --output "${TMP_DIR}/out.md" \
    --agent codex \
    --config "${ROLES_CONF}" \
    --rag-harness-root "${REPO_ROOT}" \
    --rag-db "${TMP_DIR}/rag.sqlite" \
    --dry-run >"${DISPATCH_DRY_OUT}" 2>"${DISPATCH_DRY_ERR}" || DISPATCH_DRY_RC=$?

if [[ "${DISPATCH_DRY_RC}" -ne 0 ]]; then
  printf 'FAIL: wf-dispatch.sh --dry-run exited %s\n' "${DISPATCH_DRY_RC}" >&2
  cat "${DISPATCH_DRY_ERR}" >&2 || true
  exit 1
fi
if ! grep -qF "[DRY-RUN] rag: root=${REPO_ROOT} db=${TMP_DIR}/rag.sqlite" "${DISPATCH_DRY_OUT}"; then
  printf 'FAIL: wf-dispatch.sh --dry-run missing [DRY-RUN] rag summary\n' >&2
  cat "${DISPATCH_DRY_OUT}" >&2
  exit 1
fi

# Also exercise non-dry-run dispatch with a mock codex binary to verify the injected
# Read-Only RAG Context Guidance includes tw_adapter.py and rag_query, rag_verify.
CODEX_STDIN_CAPTURE="${TMP_DIR}/codex-stdin.txt"
cat > "${TMP_DIR}/mock-bin/codex" <<'EOF'
#!/usr/bin/env bash
set -euo pipefail
if [[ -n "${CODEX_STDIN_CAPTURE:-}" ]]; then
  cat > "${CODEX_STDIN_CAPTURE}"
else
  cat >/dev/null
fi
out_file=""
while [[ "$#" -gt 0 ]]; do
  if [[ "$1" = "-o" && "$#" -ge 2 ]]; then
    out_file="$2"
    shift 2
    continue
  fi
  shift
done
if [[ -n "${out_file}" ]]; then
  mkdir -p "$(dirname "${out_file}")"
  printf '%s\n' "MOCK_CODEX_OK" > "${out_file}"
fi
EOF
chmod +x "${TMP_DIR}/mock-bin/codex"

DISPATCH_RUN_OUT="${TMP_DIR}/dispatch_run.out"
DISPATCH_RUN_ERR="${TMP_DIR}/dispatch_run.err"
DISPATCH_RUN_RC=0
PATH="${TMP_DIR}/mock-bin:${PATH}" \
CODEX_STDIN_CAPTURE="${CODEX_STDIN_CAPTURE}" \
WORKFLOW_HOME="${TMP_DIR}/fakehome" \
WORKFLOW_CONFIG="${ROLES_CONF}" \
  bash "${WORKFLOW_DIR}/lib/wf-dispatch.sh" \
    --role auditor \
    --workdir "${REPO_ROOT}" \
    --prompt-file "${PROMPT_FILE}" \
    --output "${TMP_DIR}/out.md" \
    --agent codex \
    --config "${ROLES_CONF}" \
    --rag-harness-root "${REPO_ROOT}" \
    --rag-db "${TMP_DIR}/rag.sqlite" >"${DISPATCH_RUN_OUT}" 2>"${DISPATCH_RUN_ERR}" || DISPATCH_RUN_RC=$?

if [[ "${DISPATCH_RUN_RC}" -ne 0 ]]; then
  printf 'FAIL: wf-dispatch.sh mock codex run exited %s\n' "${DISPATCH_RUN_RC}" >&2
  cat "${DISPATCH_RUN_ERR}" >&2 || true
  exit 1
fi
if ! grep -qF "tw_adapter.py" "${CODEX_STDIN_CAPTURE}"; then
  printf 'FAIL: wf-dispatch.sh injected prompt missing tw_adapter.py\n' >&2
  cat "${CODEX_STDIN_CAPTURE}" >&2
  exit 1
fi
if ! grep -qF "rag_query, rag_verify" "${CODEX_STDIN_CAPTURE}"; then
  printf 'FAIL: wf-dispatch.sh injected prompt missing rag_query, rag_verify\n' >&2
  cat "${CODEX_STDIN_CAPTURE}" >&2
  exit 1
fi
echo "  PASS: (c) wf-dispatch.sh --dry-run and RAG guidance injection (tw_adapter.py, rag_query, rag_verify)"

# (d) Real starter index + multi-role wf-dispatch.sh (planner, auditor, reviewer) + live CLI execution
STARTER_DB="${TMP_DIR}/starter.sqlite"
SAMPLE_REPORT="${TMP_DIR}/sample-report.md"
python3 "${REPO_ROOT}/setup/rag-lib/rag.py" index \
  --db "${STARTER_DB}" \
  --corpus "starter:${REPO_ROOT}/examples/knowledge" >"${TMP_DIR}/starter_index.json"
if [[ ! -f "${STARTER_DB}" ]]; then
  printf 'FAIL: missing starter sqlite index at %s\n' "${STARTER_DB}" >&2
  exit 1
fi
cat > "${SAMPLE_REPORT}" <<'EOF'
# Workflow Compatibility Audit Report

This report cites [doc:starter-001] (starter-001) as a verified reference.
EOF

for ROLE_NAME in planner auditor reviewer; do
  ROLE_STDIN="${TMP_DIR}/codex-stdin-${ROLE_NAME}.txt"
  ROLE_OUT="${TMP_DIR}/dispatch_${ROLE_NAME}.out"
  ROLE_ERR="${TMP_DIR}/dispatch_${ROLE_NAME}.err"
  ROLE_RC=0
  PATH="${TMP_DIR}/mock-bin:${PATH}" \
  CODEX_STDIN_CAPTURE="${ROLE_STDIN}" \
  WORKFLOW_HOME="${TMP_DIR}/fakehome" \
  WORKFLOW_CONFIG="${ROLES_CONF}" \
    bash "${WORKFLOW_DIR}/lib/wf-dispatch.sh" \
      --role "${ROLE_NAME}" \
      --workdir "${REPO_ROOT}" \
      --prompt-file "${PROMPT_FILE}" \
      --output "${TMP_DIR}/out_${ROLE_NAME}.md" \
      --agent codex \
      --config "${ROLES_CONF}" \
      --rag-harness-root "${REPO_ROOT}" \
      --rag-db "${STARTER_DB}" >"${ROLE_OUT}" 2>"${ROLE_ERR}" || ROLE_RC=$?

  if [[ "${ROLE_RC}" -ne 0 ]]; then
    printf 'FAIL: wf-dispatch.sh --role %s exited %s\n' "${ROLE_NAME}" "${ROLE_RC}" >&2
    cat "${ROLE_ERR}" >&2 || true
    exit 1
  fi

  python3 - "${ROLE_NAME}" "${ROLE_STDIN}" "${REPO_ROOT}" "${STARTER_DB}" "${SAMPLE_REPORT}" <<'PYEOF'
import json
import os
import shlex
import subprocess
import sys

role_name, stdin_path, repo_root, starter_db, sample_report = sys.argv[1:6]
expected_rag_role = "auditor" if role_name == "reviewer" else role_name
expected_adapter = os.path.join(repo_root, "setup", "rag-lib", "teamwork", "tw_adapter.py")

with open(stdin_path, "r", encoding="utf-8") as handle:
    lines = handle.read().splitlines()

prefix = "- Allowed read-only CLI: "
cli_lines = [ln[len(prefix):] for ln in lines if ln.startswith(prefix)]
assert len(cli_lines) == 1, f"{role_name}: expected 1 Allowed read-only CLI line, got {cli_lines!r}"

cmd_tokens = shlex.split(cli_lines[0])
assert len(cmd_tokens) >= 5, f"{role_name}: unexpected CLI tokens {cmd_tokens!r}"
assert os.path.abspath(cmd_tokens[1]) == os.path.abspath(expected_adapter), (role_name, cmd_tokens)
assert cmd_tokens[2] == expected_rag_role, f"{role_name}: expected adapter role {expected_rag_role}, got {cmd_tokens[2]!r}"
assert cmd_tokens[3] == "--db" and os.path.abspath(cmd_tokens[4]) == os.path.abspath(starter_db), (role_name, cmd_tokens)

if expected_rag_role == "planner":
    extra_args = ["--text", "FTS5"]
else:
    extra_args = ["--report", sample_report]

proc = subprocess.run(
    cmd_tokens + extra_args,
    cwd=repo_root,
    capture_output=True,
    text=True,
    encoding="utf-8",
)
assert proc.returncode == 0, f"{role_name} captured CLI failed rc={proc.returncode} stderr={proc.stderr!r}"
payload_wrap = json.loads(proc.stdout)
assert payload_wrap.get("role") == expected_rag_role, payload_wrap
assert payload_wrap.get("ok") is True, payload_wrap
payload = payload_wrap.get("payload") or {}
if expected_rag_role == "planner":
    assert len(payload.get("constraints", [])) >= 1, payload
else:
    assert "starter-001" in payload.get("citations", []), payload
    assert payload.get("failures") == [], payload
PYEOF
done
echo "  PASS: (d) wf-dispatch.sh planner/auditor/reviewer inject and execute real tw_adapter.py on starter.sqlite (ok: true)"

# (e) wf-dispatch.sh rejects --role sentinel (exit 1), while tw_adapter.py sentinel succeeds directly (exit 0, ok: true)
SENTINEL_DISPATCH_OUT="${TMP_DIR}/dispatch_sentinel.out"
SENTINEL_DISPATCH_ERR="${TMP_DIR}/dispatch_sentinel.err"
SENTINEL_DISPATCH_RC=0
WORKFLOW_HOME="${TMP_DIR}/fakehome" \
WORKFLOW_CONFIG="${ROLES_CONF}" \
  bash "${WORKFLOW_DIR}/lib/wf-dispatch.sh" \
    --role sentinel \
    --workdir "${REPO_ROOT}" \
    --prompt-file "${PROMPT_FILE}" \
    --output "${TMP_DIR}/out_sentinel.md" \
    --agent codex \
    --config "${ROLES_CONF}" \
    --rag-harness-root "${REPO_ROOT}" \
    --rag-db "${STARTER_DB}" >"${SENTINEL_DISPATCH_OUT}" 2>"${SENTINEL_DISPATCH_ERR}" || SENTINEL_DISPATCH_RC=$?

if [[ "${SENTINEL_DISPATCH_RC}" -ne 1 ]]; then
  printf 'FAIL: wf-dispatch.sh --role sentinel expected exit 1, got %s\n' "${SENTINEL_DISPATCH_RC}" >&2
  cat "${SENTINEL_DISPATCH_ERR}" >&2 || true
  exit 1
fi
if ! grep -qF "invalid --role" "${SENTINEL_DISPATCH_ERR}"; then
  printf 'FAIL: wf-dispatch.sh --role sentinel stderr missing invalid --role\n' >&2
  cat "${SENTINEL_DISPATCH_ERR}" >&2
  exit 1
fi

STAGING_DIR="${TMP_DIR}/staging"
STAGED_DRAFT="${STAGING_DIR}/starter-draft-guard.md"
mkdir -p "${STAGING_DIR}"
cp "${REPO_ROOT}/setup/rag-lib/fixtures/drafts/valid_starter_draft.md" "${STAGED_DRAFT}"

SENTINEL_ADAPTER_OUT="${TMP_DIR}/adapter_sentinel.json"
SENTINEL_ADAPTER_ERR="${TMP_DIR}/adapter_sentinel.err"
SENTINEL_ADAPTER_RC=0
python3 "${REPO_ROOT}/setup/rag-lib/teamwork/tw_adapter.py" sentinel \
  --profile starter \
  --file "${STAGED_DRAFT}" \
  --staging-dir "${STAGING_DIR}" >"${SENTINEL_ADAPTER_OUT}" 2>"${SENTINEL_ADAPTER_ERR}" || SENTINEL_ADAPTER_RC=$?

if [[ "${SENTINEL_ADAPTER_RC}" -ne 0 ]]; then
  printf 'FAIL: tw_adapter.py sentinel expected exit 0, got %s\n' "${SENTINEL_ADAPTER_RC}" >&2
  cat "${SENTINEL_ADAPTER_ERR}" >&2 || true
  exit 1
fi
python3 - "${SENTINEL_ADAPTER_OUT}" <<'PYEOF'
import json
import sys

with open(sys.argv[1], "r", encoding="utf-8") as handle:
    data = json.load(handle)
assert data.get("role") == "sentinel", data
assert data.get("ok") is True, data
assert data.get("payload", {}).get("violations") == [], data
PYEOF
echo "  PASS: (e) wf-dispatch.sh rejects --role sentinel (exit 1), and tw_adapter.py sentinel returns exit 0 (ok: true)"
echo "OK: workflow compatibility checks passed"
