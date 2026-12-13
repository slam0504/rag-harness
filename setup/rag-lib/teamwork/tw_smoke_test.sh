#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${0}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
cd "${REPO_ROOT}"

SCRATCH_BASE="${RAG_SCRATCH:-}"
if [ -z "${SCRATCH_BASE}" ]; then
  SCRATCH_BASE="${REPO_ROOT}/.scratch/generic-rag"
fi
SMOKE_DIR="${SCRATCH_BASE}/tw-smoke"

cleanup() {
  rm -rf "${SMOKE_DIR}"
  rmdir "${SCRATCH_BASE}" 2>/dev/null || true
  rmdir "${REPO_ROOT}/.scratch" 2>/dev/null || true
}
trap cleanup EXIT

rm -rf "${SMOKE_DIR}"
mkdir -p "${SMOKE_DIR}/corpus/notes/adr"
mkdir -p "${SMOKE_DIR}/docs"
mkdir -p "${SMOKE_DIR}/staging"
mkdir -p "${SMOKE_DIR}/reports"

ADAPTER="setup/rag-lib/teamwork/tw_adapter.py"
RAG_CLI="setup/rag-lib/rag.py"
ACME_PROFILE="setup/rag-lib/fixtures/profiles/acme-notes.profile.json"
ACME_CORPUS_NOTES="setup/rag-lib/fixtures/corpus-acme/notes"
VALID_DRAFT_SRC="setup/rag-lib/fixtures/drafts/valid_acme_draft.md"
STARTER_PROFILE="setup/rag-lib/profiles/starter.profile.json"
VALID_STARTER_DRAFT_SRC="setup/rag-lib/fixtures/drafts/valid_starter_draft.md"
INVALID_STARTER_DRAFT_SRC="setup/rag-lib/fixtures/drafts/invalid_decision_approved.md"
DB_PATH="${SMOKE_DIR}/index.sqlite"
SKILL_DIR="${TW_SKILL_DIR:-}"

compute_skill_hash() {
  python3 -c '
import hashlib, os, sys
root = sys.argv[1]

def _raise(err):
    raise err

try:
    os.lstat(root)
except FileNotFoundError:
    print("ABSENT")
    sys.exit(0)
except OSError as exc:
    print(f"ERROR: cannot stat skill dir: {type(exc).__name__}", file=sys.stderr)
    sys.exit(1)

try:
    h = hashlib.sha256()
    entries = []
    for dirpath, dirnames, filenames in os.walk(root, onerror=_raise):
        dirnames.sort()
        filenames.sort()
        for fname in filenames:
            full = os.path.join(dirpath, fname)
            rel = os.path.relpath(full, root).replace(os.sep, "/")
            entries.append((rel, full))
    entries.sort(key=lambda item: item[0])
    for rel, full in entries:
        h.update(rel.encode("utf-8"))
        h.update(b"\x00")
        with open(full, "rb") as fh:
            h.update(hashlib.sha256(fh.read()).hexdigest().encode("ascii"))
        h.update(b"\n")
    print(h.hexdigest())
except OSError as exc:
    print(f"ERROR: cannot read skill dir: {type(exc).__name__}", file=sys.stderr)
    sys.exit(1)
' "${SKILL_DIR}"
}

HASH_BEFORE=""
if [ -z "${SKILL_DIR}" ]; then
  printf '%s\n' "SKIPPED: TW_SKILL_DIR not set"
else
  HASH_BEFORE="$(compute_skill_hash)"
  if [ "${HASH_BEFORE}" = "ABSENT" ]; then
    printf '%s\n' "SKIPPED: TW_SKILL_DIR absent"
  else
    printf '%s\n' "SKILL_HASH_BEFORE: ${HASH_BEFORE}"
  fi
fi

# Prepare ACME corpus + synthetic verified source document
cp -R "${ACME_CORPUS_NOTES}/." "${SMOKE_DIR}/corpus/notes/"

SYNTH_SRC="${SMOKE_DIR}/docs/acme-synth-spec.md"
SYNTH_DOC="${SMOKE_DIR}/corpus/notes/adr/ACME-010-smoke-provenance.md"
REPORT_OK="${SMOKE_DIR}/reports/audit_ok.md"
STAGED_VALID="${SMOKE_DIR}/staging/ACME-099.md"
STAGED_APPROVED="${SMOKE_DIR}/staging/ACME-098-approved.md"

python3 -c '
import hashlib, os, sys

synth_src = sys.argv[1]
synth_doc = sys.argv[2]
report_ok = sys.argv[3]
staged_approved = sys.argv[4]

src_text = (
    "# Synthetic ACME Source Spec\n"
    "Line 2: FTS5 offline search baseline rule.\n"
    "Line 3: tw_smoke_verified_rule must remain intact.\n"
)
with open(synth_src, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(src_text)
src_sha = hashlib.sha256(src_text.encode("utf-8")).hexdigest()

doc_text = (
    "---\n"
    "title: \"煙霧測試合成驗證規範\"\n"
    "doc_id: \"ACME-010\"\n"
    "document_type: \"adr\"\n"
    "status: \"approved\"\n"
    "owner: \"acme-lead\"\n"
    "supersedes: []\n"
    "sources:\n"
    "  - id: \"S01\"\n"
    "    kind: \"local_owner_doc\"\n"
    "    ref: \"acme-synth-spec.md\"\n"
    "    lines: \"L1-L3\"\n"
    f"    sha256: \"{src_sha}\"\n"
    "    role: \"smoke-baseline\"\n"
    "---\n\n"
    "# ACME-010：煙霧測試合成驗證規範\n\n"
    "本規範包含關鍵字 tw_smoke_verified_rule 與純文字掃描對照。\n"
)
with open(synth_doc, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(doc_text)

report_text = (
    "# Teamwork Smoke Audit Report\n\n"
    "本報告依循規範 ACME-010 與標記引用 [doc:ACME-010] 進行驗證。\n"
)
with open(report_ok, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(report_text)

bad_draft = (
    "---\n"
    "title: \"違規核准狀態草稿\"\n"
    "doc_id: \"ACME-098\"\n"
    "document_type: \"note\"\n"
    "status: approved\n"
    "owner: \"acme-team\"\n"
    "supersedes: []\n"
    "---\n\n"
    "# ACME-098\n\n"
    "未經核准流程即標記為 approved。\n"
)
with open(staged_approved, "w", encoding="utf-8", newline="\n") as fh:
    fh.write(bad_draft)
' "${SYNTH_SRC}" "${SYNTH_DOC}" "${REPORT_OK}" "${STAGED_APPROVED}"

cp "${VALID_DRAFT_SRC}" "${STAGED_VALID}"
STAGED_STARTER_VALID="${SMOKE_DIR}/staging/starter-draft-guard.md"
STAGED_STARTER_INVALID="${SMOKE_DIR}/staging/starter-draft-decision-bypass.md"
cp "${VALID_STARTER_DRAFT_SRC}" "${STAGED_STARTER_VALID}"
cp "${INVALID_STARTER_DRAFT_SRC}" "${STAGED_STARTER_INVALID}"

# Build temporary index
python3 "${RAG_CLI}" index --db "${DB_PATH}" --corpus "${ACME_PROFILE}:${SMOKE_DIR}/corpus" >/dev/null

verify_json() {
  local json_file="${1}"
  local expected_role="${2}"
  local expected_ok="${3}"
  local extra_mode="${4}"
  python3 -c '
import json, sys
path, exp_role, exp_ok_str, mode = sys.argv[1:5]
exp_ok = exp_ok_str == "true"
with open(path, "r", encoding="utf-8") as fh:
    data = json.load(fh)
actual_role = data.get("role")
actual_ok = data.get("ok")
assert actual_role == exp_role, f"expected role={exp_role}, got {actual_role}"
assert actual_ok is exp_ok, f"expected ok={exp_ok}, got {actual_ok}"
payload = data.get("payload")
assert isinstance(payload, dict), "payload must be dict"
if mode == "explorer":
    assert len(payload.get("hits", [])) >= 1, "explorer expected >= 1 hit"
elif mode == "planner":
    c_ids = [h.get("doc_id") for h in payload.get("constraints", [])]
    e_items = payload.get("excluded", [])
    assert "ACME-010" in c_ids, f"expected ACME-010 in constraints: {c_ids}"
    assert len(e_items) >= 1, "planner expected >= 1 excluded item"
    assert all(isinstance(x.get("reason"), str) and x.get("reason") for x in e_items)
elif mode == "builder_tamper":
    codes = [f.get("code") for f in payload.get("failures", [])]
    assert "SOURCE_HASH_MISMATCH" in codes, f"expected SOURCE_HASH_MISMATCH: {codes}"
elif mode == "auditor_tamper":
    codes = [f.get("code") for f in payload.get("failures", [])]
    assert "SOURCE_HASH_MISMATCH" in codes, f"expected SOURCE_HASH_MISMATCH: {codes}"
elif mode == "sentinel_ok":
    assert payload.get("violations") == [], f"expected no violations: {payload}"
elif mode == "sentinel_bad":
    codes = payload.get("violation_codes", [])
    assert "W002" in codes, f"expected W002 in {codes}"
' "${json_file}" "${expected_role}" "${expected_ok}" "${extra_mode}"
}

OUT_EXP="${SMOKE_DIR}/out_explorer.json"
OUT_PLAN="${SMOKE_DIR}/out_planner.json"
OUT_BUILD="${SMOKE_DIR}/out_builder.json"
OUT_AUD="${SMOKE_DIR}/out_auditor.json"
OUT_SENT="${SMOKE_DIR}/out_sentinel.json"

# 1. Explorer
python3 "${ADAPTER}" explorer \
  --db "${DB_PATH}" \
  --text "tw_smoke_verified_rule" \
  --docs-path "${SMOKE_DIR}/docs" >"${OUT_EXP}"
verify_json "${OUT_EXP}" "explorer" "true" "explorer"
printf '%s\n' "PASS: explorer"

# 2. Planner (query matches ACME-010 approved+verified and ACME-001/002 inactive/unverified)
python3 "${ADAPTER}" planner \
  --db "${DB_PATH}" \
  --text "純文字掃描" \
  --limit 10 \
  --docs-path "${SMOKE_DIR}/docs" >"${OUT_PLAN}"
verify_json "${OUT_PLAN}" "planner" "true" "planner"
printf '%s\n' "PASS: planner"

# 3. Builder (valid)
python3 "${ADAPTER}" builder \
  --db "${DB_PATH}" \
  --doc-id "ACME-010" \
  --docs-path "${SMOKE_DIR}/docs" >"${OUT_BUILD}"
verify_json "${OUT_BUILD}" "builder" "true" "none"
printf '%s\n' "PASS: builder"

# 4. Auditor (valid)
python3 "${ADAPTER}" auditor \
  --db "${DB_PATH}" \
  --report "${REPORT_OK}" \
  --docs-path "${SMOKE_DIR}/docs" >"${OUT_AUD}"
verify_json "${OUT_AUD}" "auditor" "true" "none"
printf '%s\n' "PASS: auditor"

# 5. Sentinel (valid)
python3 "${ADAPTER}" sentinel \
  --profile "${ACME_PROFILE}" \
  --file "${STAGED_VALID}" \
  --staging-dir "${SMOKE_DIR}/staging" \
  --corpus-root "${SMOKE_DIR}/corpus" >"${OUT_SENT}"
verify_json "${OUT_SENT}" "sentinel" "true" "sentinel_ok"
printf '%s\n' "PASS: sentinel"

OUT_SENT_STARTER="${SMOKE_DIR}/out_sentinel_starter.json"
python3 "${ADAPTER}" sentinel \
  --profile "${STARTER_PROFILE}" \
  --file "${STAGED_STARTER_VALID}" \
  --staging-dir "${SMOKE_DIR}/staging" >"${OUT_SENT_STARTER}"
verify_json "${OUT_SENT_STARTER}" "sentinel" "true" "sentinel_ok"
printf '%s\n' "PASS: sentinel starter"

# 6. Negative: tamper 1 byte in synthetic source file -> builder & auditor must exit 1
python3 -c '
import sys
p = sys.argv[1]
with open(p, "rb") as fh:
    raw = bytearray(fh.read())
raw[-2] = ord("X") if raw[-2] != ord("X") else ord("Y")
with open(p, "wb") as fh:
    fh.write(bytes(raw))
' "${SYNTH_SRC}"

OUT_BUILD_BAD="${SMOKE_DIR}/out_builder_bad.json"
set +e
python3 "${ADAPTER}" builder \
  --db "${DB_PATH}" \
  --doc-id "ACME-010" \
  --docs-path "${SMOKE_DIR}/docs" >"${OUT_BUILD_BAD}"
RC="${?}"
set -e
if [ "${RC}" -ne 1 ]; then
  printf '%s\n' "FAIL: expected builder exit 1 after tamper, got ${RC}" >&2
  exit 1
fi
verify_json "${OUT_BUILD_BAD}" "builder" "false" "builder_tamper"
printf '%s\n' "PASS: builder tamper exit 1"

OUT_AUD_BAD="${SMOKE_DIR}/out_auditor_bad.json"
set +e
python3 "${ADAPTER}" auditor \
  --db "${DB_PATH}" \
  --report "${REPORT_OK}" \
  --docs-path "${SMOKE_DIR}/docs" >"${OUT_AUD_BAD}"
RC="${?}"
set -e
if [ "${RC}" -ne 1 ]; then
  printf '%s\n' "FAIL: expected auditor exit 1 after tamper, got ${RC}" >&2
  exit 1
fi
verify_json "${OUT_AUD_BAD}" "auditor" "false" "auditor_tamper"
printf '%s\n' "PASS: auditor tamper exit 1"

# 7. Negative: feed approved draft to sentinel -> must exit 1
OUT_SENT_BAD="${SMOKE_DIR}/out_sentinel_bad.json"
set +e
python3 "${ADAPTER}" sentinel \
  --profile "${ACME_PROFILE}" \
  --file "${STAGED_APPROVED}" \
  --staging-dir "${SMOKE_DIR}/staging" \
  --corpus-root "${SMOKE_DIR}/corpus" >"${OUT_SENT_BAD}"
RC="${?}"
set -e
if [ "${RC}" -ne 1 ]; then
  printf '%s\n' "FAIL: expected sentinel exit 1 on approved draft, got ${RC}" >&2
  exit 1
fi
verify_json "${OUT_SENT_BAD}" "sentinel" "false" "sentinel_bad"
printf '%s\n' "PASS: sentinel approved draft exit 1"

OUT_SENT_STARTER_BAD="${SMOKE_DIR}/out_sentinel_starter_bad.json"
set +e
python3 "${ADAPTER}" sentinel \
  --profile "${STARTER_PROFILE}" \
  --file "${STAGED_STARTER_INVALID}" \
  --staging-dir "${SMOKE_DIR}/staging" >"${OUT_SENT_STARTER_BAD}"
RC="${?}"
set -e
if [ "${RC}" -ne 1 ]; then
  printf '%s\n' "FAIL: expected sentinel exit 1 on starter invalid decision draft, got ${RC}" >&2
  exit 1
fi
verify_json "${OUT_SENT_STARTER_BAD}" "sentinel" "false" "sentinel_bad"
printf '%s\n' "PASS: sentinel starter decision draft exit 1"

# 8. Verify optional TW_SKILL_DIR was not modified (only when explicitly set)
if [ -z "${SKILL_DIR}" ]; then
  printf '%s\n' "SKIPPED: TW_SKILL_DIR not set"
else
  HASH_AFTER="$(compute_skill_hash)"
  if [ "${HASH_BEFORE}" = "ABSENT" ]; then
    if [ "${HASH_AFTER}" != "ABSENT" ]; then
      printf '%s\n' "FAIL: TW_SKILL_DIR appeared unexpectedly" >&2
      exit 1
    fi
    printf '%s\n' "SKIPPED: TW_SKILL_DIR absent"
  else
    if [ "${HASH_AFTER}" != "${HASH_BEFORE}" ]; then
      printf '%s\n' "FAIL: TW_SKILL_DIR hash changed (${HASH_BEFORE} != ${HASH_AFTER})" >&2
      exit 1
    fi
    printf '%s\n' "PASS: TW_SKILL_DIR unchanged (${HASH_AFTER})"
  fi
fi

printf '%s\n' "OK: tw_smoke_test passed"
exit 0
