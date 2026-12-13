#!/usr/bin/env bash
set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "${0}")" && pwd)"
REPO_ROOT="$(cd "${SCRIPT_DIR}/../../.." && pwd)"
cd "${REPO_ROOT}"

DET_DIR="${REPO_ROOT}/.scratch/generic-rag/run-all-det"

cleanup() {
  rm -rf "${DET_DIR}"
  rmdir "${REPO_ROOT}/.scratch/generic-rag" 2>/dev/null || true
  rmdir "${REPO_ROOT}/.scratch" 2>/dev/null || true
}
trap cleanup EXIT

printf '%s\n' "[1/5] Running repository hygiene and leak audit..."
python3 setup/rag-lib/tests/audit_hygiene.py --root .

printf '%s\n' "[2/5] Running rag-lib unit and acceptance tests..."
python3 -m unittest discover -s setup/rag-lib/tests -p 'test_rag_*.py'

printf '%s\n' "[3/5] Running teamwork smoke test..."
bash setup/rag-lib/teamwork/tw_smoke_test.sh

printf '%s\n' "[4/5] Running determinism re-verification on fixtures/corpus-acme..."
rm -rf "${DET_DIR}"
mkdir -p "${DET_DIR}/empty-docs" "${DET_DIR}/empty-repo"

ACME_PROFILE="setup/rag-lib/fixtures/profiles/acme-notes.profile.json"
ACME_CORPUS="setup/rag-lib/fixtures/corpus-acme"
DB1="${DET_DIR}/det1.sqlite"
DB2="${DET_DIR}/det2.sqlite"
IDX1="${DET_DIR}/idx1.json"
IDX2="${DET_DIR}/idx2.json"
Q1="${DET_DIR}/q1.json"
Q2="${DET_DIR}/q2.json"

python3 setup/rag-lib/rag.py index --db "${DB1}" --corpus "${ACME_PROFILE}:${ACME_CORPUS}" > "${IDX1}"
python3 setup/rag-lib/rag.py index --db "${DB2}" --corpus "${ACME_PROFILE}:${ACME_CORPUS}" > "${IDX2}"

python3 setup/rag-lib/rag.py query --db "${DB1}" --text "FTS5" --docs-path "${DET_DIR}/empty-docs" --repo-path "${DET_DIR}/empty-repo" > "${Q1}"
python3 setup/rag-lib/rag.py query --db "${DB2}" --text "FTS5" --docs-path "${DET_DIR}/empty-docs" --repo-path "${DET_DIR}/empty-repo" > "${Q2}"

python3 -c '
import json, sys

idx1 = json.load(open(sys.argv[1], "r", encoding="utf-8"))
idx2 = json.load(open(sys.argv[2], "r", encoding="utf-8"))
fp1 = idx1.get("fingerprint")
fp2 = idx2.get("fingerprint")
if not fp1 or fp1 != fp2:
    print(f"ERROR: fingerprint mismatch: {fp1!r} != {fp2!r}", file=sys.stderr)
    sys.exit(1)

b1 = open(sys.argv[3], "rb").read()
b2 = open(sys.argv[4], "rb").read()
if b1 != b2:
    print("ERROR: query output bytes differ between runs", file=sys.stderr)
    sys.exit(1)

q_obj = json.loads(b1.decode("utf-8"))
res = q_obj.get("result")
if res != "HITS":
    print(f"ERROR: expected HITS, got {res!r}", file=sys.stderr)
    sys.exit(1)

print(f"OK: deterministic fingerprint={fp1} ({len(b1)} query bytes)")
' "${IDX1}" "${IDX2}" "${Q1}" "${Q2}"

printf '%s\n' "[5/5] Running installer test suite..."
if [ -f "setup/tests/test_install.sh" ]; then
  bash setup/tests/test_install.sh
else
  printf '%s\n' "[SKIP] setup/tests/test_install.sh not yet present (scheduled for M9)"
fi

printf '%s\n' "OK: run_rag_all passed"
