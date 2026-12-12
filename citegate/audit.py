"""Citation integrity gate and audit trail.

The gate is the product differentiator.  Verification alone returns a label.
The gate keeps a draft blocked until every citation is verified, corrected,
removed, replaced and rechecked, or explicitly accepted by a human.
"""

from __future__ import annotations

import copy
import hashlib
import json
import time
import uuid
from typing import Any

from .core import CitationVerifier


BLOCKING_STATUSES = {
    "metadata_mismatch",
    "not_found",
    "insufficient_data",
    "ambiguous",
    "source_error",
}


class AuditGate:
    def __init__(self, verifier: CitationVerifier | None = None) -> None:
        self.verifier = verifier or CitationVerifier()
        self.sessions: dict[str, dict[str, Any]] = {}

    @staticmethod
    def _event(kind: str, detail: dict[str, Any]) -> dict[str, Any]:
        return {
            "event_id": uuid.uuid4().hex,
            "timestamp": int(time.time()),
            "type": kind,
            "detail": copy.deepcopy(detail),
        }

    def start(self, draft: dict[str, Any]) -> dict[str, Any]:
        """Start an audit for a draft.

        Draft shape:
        {
          "title": "...",
          "claims": [{"id": "c1", "text": "...", "reference_id": "r1"}],
          "references": [{"id": "r1", "doi": "...", "title": "..."}]
        }
        """
        session_id = uuid.uuid4().hex
        references = []
        for index, reference in enumerate(draft.get("references") or [], start=1):
            item = copy.deepcopy(reference)
            item.setdefault("id", f"r{index}")
            item["state"] = "unchecked"
            item["verification"] = None
            item["history"] = []
            references.append(item)
        session = {
            "session_id": session_id,
            "title": draft.get("title") or "Untitled draft",
            "claims": copy.deepcopy(draft.get("claims") or []),
            "references": references,
            "events": [],
            "created_at": int(time.time()),
        }
        session["events"].append(
            self._event(
                "audit_started",
                {"title": session["title"], "reference_count": len(references)},
            )
        )
        self.sessions[session_id] = session
        return self.snapshot(session_id)

    def _session(self, session_id: str) -> dict[str, Any]:
        try:
            return self.sessions[session_id]
        except KeyError as exc:
            raise ValueError(f"Unknown audit session: {session_id}") from exc

    @staticmethod
    def _reference(session: dict[str, Any], reference_id: str) -> dict[str, Any]:
        for reference in session["references"]:
            if reference["id"] == reference_id:
                return reference
        raise ValueError(f"Unknown reference: {reference_id}")

    def check_all(self, session_id: str) -> dict[str, Any]:
        session = self._session(session_id)
        for reference in session["references"]:
            if reference["state"] in {"removed", "accepted_exception"}:
                continue
            self._check_reference(session, reference)
        return self.snapshot(session_id)

    def _check_reference(self, session: dict[str, Any], reference: dict[str, Any]) -> None:
        claim = next(
            (
                item.get("text")
                for item in session["claims"]
                if item.get("reference_id") == reference["id"]
            ),
            reference.get("claim"),
        )
        payload = {
            "doi": reference.get("doi"),
            "title": reference.get("title"),
            "authors": reference.get("authors") or [],
            "year": reference.get("year"),
            "venue": reference.get("venue"),
            "claim": claim,
        }
        result = self.verifier.verify_reference(payload)
        reference["verification"] = result
        reference["state"] = result["status"]
        reference["history"].append(
            {
                "action": "checked",
                "status": result["status"],
                "score": result.get("score"),
                "timestamp": int(time.time()),
            }
        )
        session["events"].append(
            self._event(
                "reference_checked",
                {
                    "reference_id": reference["id"],
                    "status": result["status"],
                    "score": result.get("score"),
                    "recommended_action": result.get("recommended_action"),
                },
            )
        )

    def apply_correction(self, session_id: str, reference_id: str) -> dict[str, Any]:
        session = self._session(session_id)
        reference = self._reference(session, reference_id)
        verification = reference.get("verification") or {}
        evidence = verification.get("evidence")
        if verification.get("status") != "metadata_mismatch" or not evidence:
            raise ValueError("Only a metadata_mismatch with evidence can be corrected automatically.")
        before = {
            key: copy.deepcopy(reference.get(key))
            for key in ("doi", "title", "authors", "year", "venue")
        }
        for key in ("doi", "title", "authors", "year", "venue"):
            if evidence.get(key):
                reference[key] = copy.deepcopy(evidence[key])
        reference["history"].append(
            {"action": "metadata_corrected", "before": before, "timestamp": int(time.time())}
        )
        session["events"].append(
            self._event(
                "metadata_corrected",
                {"reference_id": reference_id, "before": before, "after": {
                    key: copy.deepcopy(reference.get(key))
                    for key in ("doi", "title", "authors", "year", "venue")
                }},
            )
        )
        self._check_reference(session, reference)
        return self.snapshot(session_id)

    def replace_reference(
        self,
        session_id: str,
        reference_id: str,
        replacement: dict[str, Any],
        reason: str = "Replacement supplied by agent or author.",
    ) -> dict[str, Any]:
        session = self._session(session_id)
        reference = self._reference(session, reference_id)
        before = copy.deepcopy(reference)
        new_reference = copy.deepcopy(replacement)
        new_reference["id"] = reference_id
        new_reference["state"] = "unchecked"
        new_reference["verification"] = None
        new_reference["history"] = copy.deepcopy(reference.get("history") or [])
        new_reference["history"].append(
            {
                "action": "replaced",
                "reason": reason,
                "previous_title": before.get("title"),
                "previous_doi": before.get("doi"),
                "timestamp": int(time.time()),
            }
        )
        index = session["references"].index(reference)
        session["references"][index] = new_reference
        session["events"].append(
            self._event(
                "reference_replaced",
                {
                    "reference_id": reference_id,
                    "reason": reason,
                    "previous": {
                        "doi": before.get("doi"),
                        "title": before.get("title"),
                        "state": before.get("state"),
                    },
                    "replacement": {
                        "doi": new_reference.get("doi"),
                        "title": new_reference.get("title"),
                    },
                },
            )
        )
        # A replacement is never trusted.  It must pass the same gate.
        self._check_reference(session, new_reference)
        return self.snapshot(session_id)

    def remove_reference(
        self, session_id: str, reference_id: str, reason: str = "Removed by author."
    ) -> dict[str, Any]:
        session = self._session(session_id)
        reference = self._reference(session, reference_id)
        reference["state"] = "removed"
        reference["history"].append(
            {"action": "removed", "reason": reason, "timestamp": int(time.time())}
        )
        session["events"].append(
            self._event(
                "reference_removed",
                {"reference_id": reference_id, "reason": reason},
            )
        )
        return self.snapshot(session_id)

    def accept_exception(
        self, session_id: str, reference_id: str, reason: str
    ) -> dict[str, Any]:
        if not reason.strip():
            raise ValueError("A human exception requires a written reason.")
        session = self._session(session_id)
        reference = self._reference(session, reference_id)
        reference["state"] = "accepted_exception"
        reference["history"].append(
            {
                "action": "exception_accepted",
                "reason": reason,
                "previous_status": (reference.get("verification") or {}).get("status"),
                "timestamp": int(time.time()),
            }
        )
        session["events"].append(
            self._event(
                "exception_accepted",
                {"reference_id": reference_id, "reason": reason},
            )
        )
        return self.snapshot(session_id)

    def snapshot(self, session_id: str) -> dict[str, Any]:
        session = self._session(session_id)
        blockers = []
        summary: dict[str, int] = {}
        for reference in session["references"]:
            state = reference["state"]
            summary[state] = summary.get(state, 0) + 1
            if state in BLOCKING_STATUSES or state == "unchecked":
                blockers.append(
                    {
                        "reference_id": reference["id"],
                        "state": state,
                        "title": reference.get("title"),
                        "doi": reference.get("doi"),
                        "recommended_action": (reference.get("verification") or {}).get(
                            "recommended_action"
                        ),
                    }
                )
        ready = not blockers
        bibliography = []
        for reference in session["references"]:
            if reference["state"] not in {"verified", "accepted_exception"}:
                continue
            evidence = (reference.get("verification") or {}).get("evidence") or {}
            bibliography.append(
                {
                    "id": reference["id"],
                    "doi": evidence.get("doi") or reference.get("doi"),
                    "title": evidence.get("title") or reference.get("title"),
                    "authors": evidence.get("authors") or reference.get("authors") or [],
                    "year": evidence.get("year") or reference.get("year"),
                    "venue": evidence.get("venue") or reference.get("venue"),
                    "state": reference["state"],
                }
            )
        snapshot = {
            "session_id": session_id,
            "title": session["title"],
            "ready": ready,
            "gate_status": "open" if ready else "blocked",
            "summary": summary,
            "blockers": blockers,
            "claims": copy.deepcopy(session["claims"]),
            "references": copy.deepcopy(session["references"]),
            "bibliography": bibliography if ready else [],
            "audit_trail": copy.deepcopy(session["events"]),
        }
        snapshot["audit_digest"] = hashlib.sha256(
            json.dumps(snapshot["audit_trail"], sort_keys=True).encode("utf-8")
        ).hexdigest()
        return snapshot
