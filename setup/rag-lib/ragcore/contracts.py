"""Core contracts, data models, abstract interfaces, and shared helpers for ragcore.

Pure stdlib, Python 3.9+ compatible. Frozen at M2; downstream milestones depend
on these definitions without modifying them.
"""

from __future__ import annotations

from abc import ABC, abstractmethod
from collections.abc import Iterable, Mapping, Sequence
from dataclasses import asdict, dataclass, field, is_dataclass
import json
import math
from typing import Any

SCHEMA_VERSION: int = 1

# ---------------------------------------------------------------------------
# Exit codes and stable error codes (aligned with CONTRACTS.md §7)
# ---------------------------------------------------------------------------

EXIT_OK: int = 0
EXIT_VERIFY_FAILED: int = 1
EXIT_UNAVAILABLE: int = 2
EXIT_DATA_ERROR: int = 3
EXIT_CONFIG_ERROR: int = 4
EXIT_USAGE_ERROR: int = 64

ERR_SOURCE_HASH_MISMATCH: str = "SOURCE_HASH_MISMATCH"
ERR_LINES_OUT_OF_RANGE: str = "LINES_OUT_OF_RANGE"
ERR_DRAFT_VIOLATION: str = "DRAFT_VIOLATION"

ERR_INDEX_UNAVAILABLE: str = "INDEX_UNAVAILABLE"
ERR_SOURCE_UNAVAILABLE: str = "SOURCE_UNAVAILABLE"
ERR_FTS5_UNAVAILABLE: str = "FTS5_UNAVAILABLE"

ERR_CORPUS_PARSE_ERROR: str = "CORPUS_PARSE_ERROR"
ERR_PROFILE_VIOLATION: str = "PROFILE_VIOLATION"

ERR_PROFILE_INVALID: str = "PROFILE_INVALID"
ERR_PROFILE_UNKNOWN: str = "PROFILE_UNKNOWN"
ERR_CONFIG_ERROR: str = "CONFIG_ERROR"

ERR_USAGE_ERROR: str = "USAGE_ERROR"

ERROR_EXIT_CODES: dict[str, int] = {
    ERR_SOURCE_HASH_MISMATCH: EXIT_VERIFY_FAILED,
    ERR_LINES_OUT_OF_RANGE: EXIT_VERIFY_FAILED,
    ERR_DRAFT_VIOLATION: EXIT_VERIFY_FAILED,
    ERR_INDEX_UNAVAILABLE: EXIT_UNAVAILABLE,
    ERR_SOURCE_UNAVAILABLE: EXIT_UNAVAILABLE,
    ERR_FTS5_UNAVAILABLE: EXIT_UNAVAILABLE,
    ERR_CORPUS_PARSE_ERROR: EXIT_DATA_ERROR,
    ERR_PROFILE_VIOLATION: EXIT_DATA_ERROR,
    ERR_PROFILE_INVALID: EXIT_CONFIG_ERROR,
    ERR_PROFILE_UNKNOWN: EXIT_CONFIG_ERROR,
    ERR_CONFIG_ERROR: EXIT_CONFIG_ERROR,
    ERR_USAGE_ERROR: EXIT_USAGE_ERROR,
}


def exit_code_for(code: str) -> int:
    """Return the stable process exit code for a contract error code."""
    if code not in ERROR_EXIT_CODES:
        raise ValueError(f"unknown contract error code: {code}")
    return ERROR_EXIT_CODES[code]


class RagError(Exception):
    """Base exception carrying a stable contract error code and exit code."""

    def __init__(
        self,
        code: str,
        message: str = "",
        *,
        exit_code: int | None = None,
        details: Sequence[str] = (),
    ) -> None:
        resolved_exit = exit_code if exit_code is not None else exit_code_for(code)
        clean_msg = " ".join((message or code).splitlines()).strip()
        super().__init__(f"{code}: {clean_msg}" if clean_msg else code)
        self.code: str = code
        self.message: str = clean_msg or code
        self.exit_code: int = resolved_exit
        self.details: list[str] = list(details)

    def format_stderr(self) -> str:
        """Format single-line `<CODE>: <message>` string for stderr output."""
        return f"{self.code}: {self.message}"


# ---------------------------------------------------------------------------
# Verification states & aggregation priority (CONTRACTS.md §6)
# ---------------------------------------------------------------------------

STATE_SOURCE_HASH_MISMATCH: str = "SOURCE_HASH_MISMATCH"
STATE_LINES_OUT_OF_RANGE: str = "LINES_OUT_OF_RANGE"
STATE_SOURCE_UNAVAILABLE: str = "SOURCE_UNAVAILABLE"
STATE_VERIFIED: str = "verified"
STATE_NOT_APPLICABLE: str = "not-applicable"

# Ordered strictly from highest severity/priority to lowest.
VERIFICATION_STATES: tuple[str, ...] = (
    STATE_SOURCE_HASH_MISMATCH,
    STATE_LINES_OUT_OF_RANGE,
    STATE_SOURCE_UNAVAILABLE,
    STATE_VERIFIED,
    STATE_NOT_APPLICABLE,
)

VERIFICATION_PRIORITY: dict[str, int] = {
    state: idx for idx, state in enumerate(VERIFICATION_STATES)
}


def aggregate_verification_state(states: Iterable[str]) -> str:
    """Aggregate source verification states according to contract priority."""
    best_rank = len(VERIFICATION_STATES)
    best_state = STATE_NOT_APPLICABLE
    for state in states:
        if state not in VERIFICATION_PRIORITY:
            raise ValueError(f"unknown verification state: {state}")
        rank = VERIFICATION_PRIORITY[state]
        if rank < best_rank:
            best_rank = rank
            best_state = state
    return best_state


# ---------------------------------------------------------------------------
# Chunk / Presentation constants & data models (CONTRACTS.md §3, §5)
# ---------------------------------------------------------------------------

CHUNK_KIND_SECTION: str = "section"
CHUNK_KIND_FENCED_ENTRY: str = "fenced-entry"
CHUNK_KINDS: tuple[str, ...] = (CHUNK_KIND_SECTION, CHUNK_KIND_FENCED_ENTRY)

PRESENTATION_ACTIVE: str = "active"
PRESENTATION_SUPERSEDED: str = "superseded"
PRESENTATION_DEPRECATED: str = "deprecated"
PRESENTATION_HISTORICAL: str = "historical"
PRESENTATION_DRAFT: str = "draft"
PRESENTATION_STATES: tuple[str, ...] = (
    PRESENTATION_ACTIVE,
    PRESENTATION_SUPERSEDED,
    PRESENTATION_DEPRECATED,
    PRESENTATION_HISTORICAL,
    PRESENTATION_DRAFT,
)

CITATION_REASON_NOT_FOUND: str = "not_found"
CITATION_REASON_NOT_APPROVED: str = "not_approved"
CITATION_REASON_SUPERSEDED: str = "superseded"
CITATION_REASON_INACTIVE: str = "inactive"
CITATION_REASON_SOURCE_UNAVAILABLE: str = "source_unavailable"
CITATION_REASON_SOURCE_HASH_MISMATCH: str = "source_hash_mismatch"
CITATION_REASON_LINES_OUT_OF_RANGE: str = "lines_out_of_range"

CITATION_REASONS: tuple[str, ...] = (
    CITATION_REASON_NOT_FOUND,
    CITATION_REASON_NOT_APPROVED,
    CITATION_REASON_SUPERSEDED,
    CITATION_REASON_INACTIVE,
    CITATION_REASON_SOURCE_UNAVAILABLE,
    CITATION_REASON_SOURCE_HASH_MISMATCH,
    CITATION_REASON_LINES_OUT_OF_RANGE,
)

RESULT_HITS: str = "HITS"
RESULT_NO_HITS: str = "NO_HITS"


def make_chunk_id(project: str, doc_id: str, ord_index: int) -> str:
    """Build deterministic chunk identifier `<project>:<doc_id>#<ord>`."""
    if isinstance(ord_index, bool) or not isinstance(ord_index, int) or ord_index < 0:
        raise ValueError(f"ord must be a non-negative integer, got {ord_index!r}")
    return f"{project}:{doc_id}#{ord_index}"


@dataclass
class Document:
    """Normalized knowledge document record (fixed contract fields)."""

    project: str
    doc_id: str
    path: str
    title: str
    document_type: str
    status: str
    owner: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    fm: dict[str, Any] = field(default_factory=dict)


@dataclass
class Chunk:
    """Indexable document segment or fenced entry (fixed contract fields)."""

    chunk_id: str
    doc_id: str
    ord: int
    kind: str
    heading: str
    text: str
    attrs: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in CHUNK_KINDS:
            raise ValueError(f"chunk kind must be one of {CHUNK_KINDS}, got {self.kind!r}")
        if isinstance(self.ord, bool) or not isinstance(self.ord, int) or self.ord < 0:
            raise ValueError(f"chunk ord must be non-negative int, got {self.ord!r}")


@dataclass
class RawHit:
    """Backend-level search hit prior to provenance and supersede enrichment."""

    score: float
    project: str
    doc_id: str
    ord: int
    chunk_id: str
    kind: str = CHUNK_KIND_SECTION
    heading: str = ""
    text: str = ""
    attrs: dict[str, Any] = field(default_factory=dict)

    def __post_init__(self) -> None:
        if self.kind not in CHUNK_KINDS:
            raise ValueError(f"hit chunk kind must be one of {CHUNK_KINDS}, got {self.kind!r}")
        if isinstance(self.ord, bool) or not isinstance(self.ord, int) or self.ord < 0:
            raise ValueError(f"hit ord must be non-negative int, got {self.ord!r}")


@dataclass
class Hit:
    """Service-level enriched search hit conforming to CONTRACTS.md §5."""

    rank: int
    score: float
    project: str
    doc_id: str
    chunk_id: str
    title: str
    path: str
    document_type: str
    status: str
    presentation: str
    snippet: str
    sources: list[dict[str, Any]] = field(default_factory=list)
    supersedes: list[str] = field(default_factory=list)
    superseded_by: list[str] = field(default_factory=list)
    verification_state: str = STATE_NOT_APPLICABLE

    def __post_init__(self) -> None:
        if self.presentation not in PRESENTATION_STATES:
            raise ValueError(
                f"presentation must be one of {PRESENTATION_STATES}, got {self.presentation!r}"
            )
        if self.verification_state not in VERIFICATION_STATES:
            raise ValueError(
                f"verification_state must be one of {VERIFICATION_STATES}, "
                f"got {self.verification_state!r}"
            )


def raw_hit_sort_key(hit: RawHit) -> tuple[float, str, str, int]:
    """Return fixed sort key: score descending, then project, doc_id, ord ascending."""
    return (-float(hit.score), hit.project, hit.doc_id, hit.ord)


# ---------------------------------------------------------------------------
# Dual-layer supersede mapping & presentation (CONTRACTS.md §6)
# ---------------------------------------------------------------------------


def _doc_field(doc: Document | Mapping[str, Any], name: str, default: Any = None) -> Any:
    if isinstance(doc, Mapping):
        return doc.get(name, default)
    return getattr(doc, name, default)


def build_supersede_index(
    docs: Iterable[Document | Mapping[str, Any]],
    entries: Iterable[Mapping[str, Any]] = (),
    *,
    approved_status: str = "approved",
    inherit_entry_doc_status: bool = True,
    draft_status: str = "draft",
) -> dict[str, Any]:
    """Compute dual-layer supersede maps scoped by project.

    Layer 1 (document frontmatter `supersedes: list[str]`):
      Only documents with `status == approved_status` project reverse `superseded_by`
      edges onto matching target `doc_id`s or fenced-entry `id`s in the same project.

    Layer 2 (entry-level `attrs["superseded_by"]: str | None`, e.g. `decision_entry`):
      A fenced-entry declaring `superseded_by` points forward to the replacing entry ID.
      If the replacing entry is present in the same project and is not `approved_status`
      (e.g. `draft`), it does not gain active replacement credit. When the replacing entry
      is `approved_status`, its `supersedes` list also records the replaced entry ID.
    """
    reverse_doc_supersedes: dict[tuple[str, str], set[str]] = {}
    doc_statuses: dict[tuple[str, str], str] = {}

    for doc in docs:
        project = str(_doc_field(doc, "project", ""))
        doc_id = str(_doc_field(doc, "doc_id", ""))
        status = str(_doc_field(doc, "status", ""))
        if project and doc_id:
            doc_statuses[(project, doc_id)] = status
        if status != approved_status:
            continue
        raw_supersedes = _doc_field(doc, "supersedes", ()) or ()
        for target in raw_supersedes:
            if isinstance(target, str) and target:
                reverse_doc_supersedes.setdefault((project, target), set()).add(doc_id)

    entry_records: list[tuple[str, str, str, str | None]] = []
    entry_statuses: dict[tuple[str, str], str] = {}
    for entry in entries:
        project = str(entry.get("project", ""))
        entry_id = entry.get("id") or entry.get("entry_id")
        if not isinstance(entry_id, str) or not entry_id:
            continue
        doc_id = str(entry.get("doc_id", ""))
        raw_status = entry.get("status")
        if isinstance(raw_status, str) and raw_status:
            eff_status = raw_status
        elif inherit_entry_doc_status:
            eff_status = doc_statuses.get((project, doc_id), "")
        else:
            eff_status = draft_status
        entry_statuses[(project, entry_id)] = eff_status
        raw_sb = entry.get("superseded_by")
        sb = raw_sb if isinstance(raw_sb, str) and raw_sb else None
        entry_records.append((project, entry_id, eff_status, sb))

    entry_direct_superseded_by: dict[tuple[str, str], set[str]] = {}
    entry_reverse_supersedes: dict[tuple[str, str], set[str]] = {}
    for project, entry_id, eff_status, sb in entry_records:
        if not sb:
            continue
        target_status = entry_statuses.get((project, sb))
        # Draft replacements in the corpus must not take effect.
        if target_status is not None and target_status != approved_status:
            continue
        if eff_status == "superseded" or target_status == approved_status:
            entry_direct_superseded_by.setdefault((project, entry_id), set()).add(sb)
        if target_status == approved_status:
            entry_reverse_supersedes.setdefault((project, sb), set()).add(entry_id)

    return {
        "reverse_doc_supersedes": reverse_doc_supersedes,
        "entry_direct_superseded_by": entry_direct_superseded_by,
        "entry_reverse_supersedes": entry_reverse_supersedes,
    }


def resolve_chunk_supersede(
    supersede_index: Mapping[str, Any],
    *,
    project: str,
    doc_id: str,
    doc_status: str,
    doc_supersedes: Sequence[str] = (),
    chunk_kind: str = CHUNK_KIND_SECTION,
    chunk_attrs: Mapping[str, Any] | None = None,
) -> tuple[str, list[str], list[str]]:
    """Resolve `(effective_status, supersedes, superseded_by)` for a chunk."""
    attrs = chunk_attrs or {}
    reverse_doc_supersedes: dict[tuple[str, str], set[str]] = supersede_index.get(
        "reverse_doc_supersedes", {}
    )
    entry_direct_superseded_by: dict[tuple[str, str], set[str]] = supersede_index.get(
        "entry_direct_superseded_by", {}
    )
    entry_reverse_supersedes: dict[tuple[str, str], set[str]] = supersede_index.get(
        "entry_reverse_supersedes", {}
    )

    supersedes_set: set[str] = {
        item for item in doc_supersedes if isinstance(item, str) and item
    }
    superseded_by_set: set[str] = set(reverse_doc_supersedes.get((project, doc_id), ()))

    if chunk_kind == CHUNK_KIND_FENCED_ENTRY:
        raw_status = attrs.get("status")
        effective_status = (
            raw_status if isinstance(raw_status, str) and raw_status else doc_status
        )
        raw_entry_supersedes = attrs.get("supersedes")
        if isinstance(raw_entry_supersedes, (list, tuple)):
            for item in raw_entry_supersedes:
                if isinstance(item, str) and item:
                    supersedes_set.add(item)
        entry_id = attrs.get("id")
        if isinstance(entry_id, str) and entry_id:
            superseded_by_set.update(reverse_doc_supersedes.get((project, entry_id), ()))
            superseded_by_set.update(entry_direct_superseded_by.get((project, entry_id), ()))
            supersedes_set.update(entry_reverse_supersedes.get((project, entry_id), ()))
    else:
        effective_status = doc_status

    return effective_status, sorted(supersedes_set), sorted(superseded_by_set)


def resolve_presentation(
    status: str,
    superseded_by: Sequence[str] = (),
    *,
    approved_status: str = "approved",
    draft_status: str = "draft",
    inactive_statuses: Sequence[str] = ("superseded", "deprecated", "historical"),
) -> str:
    """Map effective status and resolved `superseded_by` list to contract presentation."""
    if superseded_by or status == PRESENTATION_SUPERSEDED:
        return PRESENTATION_SUPERSEDED
    if status == PRESENTATION_HISTORICAL:
        return PRESENTATION_HISTORICAL
    if status == PRESENTATION_DEPRECATED:
        return PRESENTATION_DEPRECATED
    if status == draft_status:
        return PRESENTATION_DRAFT
    if status == approved_status:
        return PRESENTATION_ACTIVE
    if status in inactive_statuses:
        return PRESENTATION_DEPRECATED
    return PRESENTATION_DRAFT


def evaluate_citation_eligibility(
    *,
    exists: bool,
    status: str = "",
    approved_status: str = "approved",
    inactive_statuses: Sequence[str] = ("superseded", "deprecated", "historical"),
    superseded_by: Sequence[str] = (),
    verification_state: str = STATE_NOT_APPLICABLE,
) -> dict[str, Any]:
    """Evaluate structured citation eligibility and sorted rejection reasons."""
    if not exists:
        return {
            "exists": False,
            "approved": False,
            "effective": False,
            "source_verified": False,
            "citable": False,
            "reasons": [CITATION_REASON_NOT_FOUND],
        }

    is_superseded = bool(superseded_by) or status == PRESENTATION_SUPERSEDED
    is_inactive = (not is_superseded) and (status in inactive_statuses)
    approved = status == approved_status
    effective = approved and (not is_superseded) and (not is_inactive)
    source_verified = verification_state in (STATE_VERIFIED, STATE_NOT_APPLICABLE)

    reasons: set[str] = set()
    if is_superseded:
        reasons.add(CITATION_REASON_SUPERSEDED)
    if is_inactive:
        reasons.add(CITATION_REASON_INACTIVE)
    if not approved:
        reasons.add(CITATION_REASON_NOT_APPROVED)
    if verification_state == STATE_SOURCE_UNAVAILABLE:
        reasons.add(CITATION_REASON_SOURCE_UNAVAILABLE)
    elif verification_state == STATE_SOURCE_HASH_MISMATCH:
        reasons.add(CITATION_REASON_SOURCE_HASH_MISMATCH)
    elif verification_state == STATE_LINES_OUT_OF_RANGE:
        reasons.add(CITATION_REASON_LINES_OUT_OF_RANGE)
    elif not source_verified:
        reasons.add(CITATION_REASON_SOURCE_UNAVAILABLE)

    citable = bool(exists and approved and effective and source_verified)
    return {
        "exists": True,
        "approved": approved,
        "effective": effective,
        "source_verified": source_verified,
        "citable": citable,
        "reasons": sorted(reasons),
    }


# ---------------------------------------------------------------------------
# Abstract provider and backend interfaces (CONTRACTS.md §4)
# ---------------------------------------------------------------------------


class EmbeddingProvider(ABC):
    """Abstract deterministic text embedding provider."""

    name: str
    dim: int

    @abstractmethod
    def embed(self, texts: list[str]) -> list[list[float]]:
        """Embed a sequence of texts into deterministic vectors of length `dim`."""


class StorageBackend(ABC):
    """Abstract index storage and search backend."""

    supports_vectors: bool

    @abstractmethod
    def rebuild(
        self,
        chunks: Sequence[Chunk],
        docs: Sequence[Document],
        meta: dict[str, Any],
        vectors: list[list[float]] | None = None,
    ) -> None:
        """Replace index contents atomically."""

    @abstractmethod
    def search(
        self,
        tokens: Sequence[str],
        filters: dict[str, Any],
        limit: int,
        query_vector: list[float] | None = None,
    ) -> list[RawHit]:
        """Search indexed chunks and return RawHit items ordered by `raw_hit_sort_key`."""

    @abstractmethod
    def get_document(self, project: str, doc_id: str) -> dict[str, Any]:
        """Fetch stored document record dict for `(project, doc_id)`."""

    @abstractmethod
    def meta(self) -> dict[str, Any]:
        """Return persisted index metadata dictionary."""

    @abstractmethod
    def close(self) -> None:
        """Release underlying connections or resources."""

    def lookup_chunks(
        self,
        project: str,
        *,
        doc_id: str | None = None,
        chunk_id: str | None = None,
        entry_id: str | None = None,
        chunk_ids: Sequence[str] | None = None,
    ) -> list[RawHit]:
        """Lookup chunks by exact identifiers scoped to `project` without tokenization."""
        raise RagError(
            ERR_INDEX_UNAVAILABLE,
            "storage backend does not support exact chunk lookup",
        )


# ---------------------------------------------------------------------------
# Canonical JSON serialization (CONTRACTS.md §5)
# ---------------------------------------------------------------------------


def _normalize_for_json(obj: Any) -> Any:
    if is_dataclass(obj) and not isinstance(obj, type):
        return _normalize_for_json(asdict(obj))
    if isinstance(obj, float):
        if not math.isfinite(obj):
            raise ValueError(f"non-finite float cannot be serialized to JSON: {obj!r}")
        rounded = round(obj, 6)
        return 0.0 if rounded == 0.0 else rounded
    if isinstance(obj, dict):
        return {k: _normalize_for_json(v) for k, v in obj.items()}
    if isinstance(obj, (list, tuple)):
        return [_normalize_for_json(item) for item in obj]
    return obj


def canonical_json(obj: Any) -> str:
    """Serialize object deterministically with 6-decimal float rounding."""
    normalized = _normalize_for_json(obj)
    return json.dumps(
        normalized,
        ensure_ascii=False,
        sort_keys=True,
        indent=2,
        allow_nan=False,
    )
