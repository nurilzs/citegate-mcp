"""Dependency-free MCP stdio server for CiteGate.

Implements the JSON-RPC lifecycle used by MCP clients: initialize,
notifications/initialized, ping, tools/list, and tools/call.  Keeping the
transport small makes the project easy to audit and run anywhere Python 3.10+
is available.
"""

from __future__ import annotations

import json
import sys
from typing import Any, Callable

from .audit import AuditGate
from .core import CitationVerifier


REFERENCE_SCHEMA = {
    "type": "object",
    "properties": {
        "id": {"type": "string"},
        "doi": {"type": ["string", "null"]},
        "title": {"type": ["string", "null"]},
        "authors": {"type": "array", "items": {"type": "string"}},
        "year": {"type": ["integer", "null"]},
        "venue": {"type": ["string", "null"]},
        "claim": {"type": ["string", "null"]},
    },
    "additionalProperties": True,
}


class CiteGateMCP:
    def __init__(
        self,
        verifier: CitationVerifier | None = None,
        gate: AuditGate | None = None,
    ) -> None:
        self.verifier = verifier or CitationVerifier()
        self.gate = gate or AuditGate(self.verifier)
        self.tools: dict[str, tuple[dict[str, Any], Callable[[dict[str, Any]], Any]]] = {
            "verify_reference": (
                {
                    "name": "verify_reference",
                    "description": "Verify one citation against Crossref and OpenAlex. Returns a calibrated status, field-level differences, evidence, and the next action. not_found is not proof of fabrication.",
                    "inputSchema": REFERENCE_SCHEMA,
                },
                lambda args: self.verifier.verify_reference(args),
            ),
            "verify_references": (
                {
                    "name": "verify_references",
                    "description": "Verify a batch of citations and report whether the citation gate is ready.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "references": {
                                "type": "array",
                                "items": REFERENCE_SCHEMA,
                                "maxItems": 50,
                            }
                        },
                        "required": ["references"],
                    },
                },
                lambda args: self.verifier.verify_references(args.get("references") or []),
            ),
            "find_reference_candidates": (
                {
                    "name": "find_reference_candidates",
                    "description": "Find real candidate works for a topic or broken citation. Candidates still require verify_reference before use.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "query": {"type": "string"},
                            "authors": {"type": "array", "items": {"type": "string"}},
                            "rows": {"type": "integer", "minimum": 1, "maximum": 10},
                        },
                        "required": ["query"],
                    },
                },
                lambda args: self.verifier.find_candidates(
                    args["query"], args.get("authors"), int(args.get("rows") or 5)
                ),
            ),
            "get_reference_evidence": (
                {
                    "name": "get_reference_evidence",
                    "description": "Retrieve the matched scholarly record and abstract evidence for a DOI or title.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "doi": {"type": ["string", "null"]},
                            "title": {"type": ["string", "null"]},
                        },
                    },
                },
                lambda args: self.verifier.get_evidence(args.get("doi"), args.get("title")),
            ),
            "check_journal_evidence": (
                {
                    "name": "check_journal_evidence",
                    "description": "Return journal identity evidence from ISSN and DOAJ. This is evidence only, not a predatory or legitimate verdict.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "venue": {"type": ["string", "null"]},
                            "issn": {"type": ["string", "null"]},
                            "doi": {"type": ["string", "null"]},
                        },
                    },
                },
                lambda args: self.verifier.journal_evidence(
                    args.get("venue"), args.get("issn"), args.get("doi")
                ),
            ),
            "start_citation_audit": (
                {
                    "name": "start_citation_audit",
                    "description": "Start a citation integrity audit for a draft. The draft remains blocked until every reference is resolved.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "title": {"type": "string"},
                            "claims": {
                                "type": "array",
                                "items": {
                                    "type": "object",
                                    "properties": {
                                        "id": {"type": "string"},
                                        "text": {"type": "string"},
                                        "reference_id": {"type": "string"},
                                    },
                                    "required": ["id", "text", "reference_id"],
                                },
                            },
                            "references": {
                                "type": "array",
                                "items": REFERENCE_SCHEMA,
                                "maxItems": 50,
                            },
                        },
                        "required": ["references"],
                    },
                },
                lambda args: self.gate.start(args),
            ),
            "check_citation_audit": (
                {
                    "name": "check_citation_audit",
                    "description": "Check every unresolved reference in an audit session and return gate blockers plus the audit trail.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"session_id": {"type": "string"}},
                        "required": ["session_id"],
                    },
                },
                lambda args: self.gate.check_all(args["session_id"]),
            ),
            "correct_reference_metadata": (
                {
                    "name": "correct_reference_metadata",
                    "description": "Apply evidence-backed metadata correction to a mismatched reference, then recheck it through the gate.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "session_id": {"type": "string"},
                            "reference_id": {"type": "string"},
                        },
                        "required": ["session_id", "reference_id"],
                    },
                },
                lambda args: self.gate.apply_correction(
                    args["session_id"], args["reference_id"]
                ),
            ),
            "replace_reference": (
                {
                    "name": "replace_reference",
                    "description": "Replace a blocked reference and immediately recheck the replacement. A replacement is never trusted without verification.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "session_id": {"type": "string"},
                            "reference_id": {"type": "string"},
                            "replacement": REFERENCE_SCHEMA,
                            "reason": {"type": "string"},
                        },
                        "required": ["session_id", "reference_id", "replacement"],
                    },
                },
                lambda args: self.gate.replace_reference(
                    args["session_id"],
                    args["reference_id"],
                    args["replacement"],
                    args.get("reason") or "Replacement supplied by agent or author.",
                ),
            ),
            "remove_reference": (
                {
                    "name": "remove_reference",
                    "description": "Remove a blocked reference from the draft and record the reason in the audit trail.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "session_id": {"type": "string"},
                            "reference_id": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["session_id", "reference_id"],
                    },
                },
                lambda args: self.gate.remove_reference(
                    args["session_id"],
                    args["reference_id"],
                    args.get("reason") or "Removed by author.",
                ),
            ),
            "accept_citation_exception": (
                {
                    "name": "accept_citation_exception",
                    "description": "Let a human accept an unresolved citation only with a written reason recorded in the audit trail.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {
                            "session_id": {"type": "string"},
                            "reference_id": {"type": "string"},
                            "reason": {"type": "string"},
                        },
                        "required": ["session_id", "reference_id", "reason"],
                    },
                },
                lambda args: self.gate.accept_exception(
                    args["session_id"], args["reference_id"], args["reason"]
                ),
            ),
            "get_citation_audit": (
                {
                    "name": "get_citation_audit",
                    "description": "Get the current gate state, blockers, bibliography when ready, and complete audit trail.",
                    "inputSchema": {
                        "type": "object",
                        "properties": {"session_id": {"type": "string"}},
                        "required": ["session_id"],
                    },
                },
                lambda args: self.gate.snapshot(args["session_id"]),
            ),
        }

    def handle(self, message: dict[str, Any]) -> dict[str, Any] | None:
        method = message.get("method")
        request_id = message.get("id")
        params = message.get("params") or {}
        if request_id is None:
            return None
        try:
            if method == "initialize":
                result = {
                    "protocolVersion": params.get("protocolVersion") or "2025-06-18",
                    "capabilities": {"tools": {"listChanged": False}},
                    "serverInfo": {"name": "CiteGate MCP", "version": "0.1.0"},
                    "instructions": (
                        "Before finalizing research, start a citation audit, check it, "
                        "correct or replace every blocker, recheck replacements, and only "
                        "finish when the gate is open. Never call not_found proof of fabrication."
                    ),
                }
            elif method == "ping":
                result = {}
            elif method == "tools/list":
                result = {"tools": [definition for definition, _ in self.tools.values()]}
            elif method == "tools/call":
                name = params.get("name")
                if name not in self.tools:
                    raise ValueError(f"Unknown tool: {name}")
                arguments = params.get("arguments") or {}
                output = self.tools[name][1](arguments)
                result = {
                    "content": [
                        {
                            "type": "text",
                            "text": json.dumps(output, ensure_ascii=False, indent=2),
                        }
                    ],
                    "structuredContent": output,
                    "isError": False,
                }
            else:
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "error": {"code": -32601, "message": f"Method not found: {method}"},
                }
            return {"jsonrpc": "2.0", "id": request_id, "result": result}
        except Exception as exc:
            if method == "tools/call":
                output = {"error": str(exc)}
                return {
                    "jsonrpc": "2.0",
                    "id": request_id,
                    "result": {
                        "content": [{"type": "text", "text": json.dumps(output)}],
                        "structuredContent": output,
                        "isError": True,
                    },
                }
            return {
                "jsonrpc": "2.0",
                "id": request_id,
                "error": {"code": -32603, "message": str(exc)},
            }

    def serve(self) -> None:
        for line in sys.stdin:
            line = line.strip()
            if not line:
                continue
            try:
                message = json.loads(line)
            except json.JSONDecodeError as exc:
                print(
                    json.dumps(
                        {
                            "jsonrpc": "2.0",
                            "id": None,
                            "error": {"code": -32700, "message": str(exc)},
                        }
                    ),
                    flush=True,
                )
                continue
            response = self.handle(message)
            if response is not None:
                print(json.dumps(response, ensure_ascii=False), flush=True)


def main() -> None:
    CiteGateMCP().serve()


if __name__ == "__main__":
    main()
