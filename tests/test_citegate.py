import io
import json
import unittest

import api.index as vercel_entrypoint
import citegate.http_server as http_server
from citegate.audit import AuditGate
from citegate.core import CitationVerifier, WorkRecord
from citegate.mcp_server import CiteGateMCP


REAL = WorkRecord(
    source="Crossref",
    doi="10.1000/real",
    title="A Real Paper About Citation Integrity",
    authors=["Ada Lovelace", "Alan Turing"],
    year=2024,
    venue="Journal of Reliable Research",
    issns=["1234-5678"],
    abstract="Citation integrity checks reduce fabricated references in AI research drafts.",
)


class FakeClient:
    def crossref_by_doi(self, doi):
        return REAL if doi == REAL.doi else None

    def openalex_by_doi(self, doi):
        return None

    def search_crossref(self, query, rows=5, title=None):
        if "Real Paper" in query or "Citation Integrity" in query:
            return [REAL]
        return []

    def search_openalex(self, query, rows=5):
        return []

    def search_semantic(self, query, rows=5):
        return []

    def doaj_by_issn(self, issn):
        return None

    def doaj_by_title(self, title):
        return None


class CiteGateTests(unittest.TestCase):
    def setUp(self):
        self.verifier = CitationVerifier(FakeClient())

    def test_verified_reference(self):
        result = self.verifier.verify_reference(
            {
                "doi": REAL.doi,
                "title": REAL.title,
                "authors": REAL.authors,
                "year": REAL.year,
                "venue": REAL.venue,
                "claim": "Citation integrity checks reduce fabricated references.",
            }
        )
        self.assertEqual(result["status"], "verified")
        self.assertEqual(result["claim_support"]["status"], "supports")

    def test_real_doi_wrong_title_is_mismatch(self):
        result = self.verifier.verify_reference(
            {
                "doi": REAL.doi,
                "title": "A Completely Invented Title",
                "authors": ["Nobody"],
                "year": 2026,
                "venue": "Imaginary Journal",
            }
        )
        self.assertEqual(result["status"], "metadata_mismatch")

    def test_not_found_is_not_called_fabricated(self):
        result = self.verifier.verify_reference(
            {"title": "Invisible Quantum Bibliography", "authors": ["Nobody"], "year": 2026}
        )
        self.assertEqual(result["status"], "not_found")
        self.assertIn("not proof of fabrication", result["explanation"])

    def test_insufficient_data(self):
        result = self.verifier.verify_reference({"authors": ["Smith"], "year": 2024})
        self.assertEqual(result["status"], "insufficient_data")

    def test_gate_blocks_then_opens_after_replacement_recheck(self):
        gate = AuditGate(self.verifier)
        started = gate.start(
            {
                "title": "Draft",
                "claims": [{"id": "c1", "text": "A claim", "reference_id": "r1"}],
                "references": [
                    {
                        "id": "r1",
                        "title": "Invisible Quantum Bibliography",
                        "authors": ["Nobody"],
                        "year": 2026,
                    }
                ],
            }
        )
        checked = gate.check_all(started["session_id"])
        self.assertFalse(checked["ready"])
        replaced = gate.replace_reference(
            started["session_id"],
            "r1",
            {
                "doi": REAL.doi,
                "title": REAL.title,
                "authors": REAL.authors,
                "year": REAL.year,
                "venue": REAL.venue,
            },
        )
        self.assertTrue(replaced["ready"])
        self.assertEqual(replaced["bibliography"][0]["doi"], REAL.doi)
        self.assertTrue(any(e["type"] == "reference_replaced" for e in replaced["audit_trail"]))

    def test_mcp_initialize_and_tools(self):
        server = CiteGateMCP(self.verifier)
        init = server.handle(
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {"protocolVersion": "2025-06-18"}}
        )
        self.assertEqual(init["result"]["serverInfo"]["name"], "CiteGate MCP")
        tools = server.handle({"jsonrpc": "2.0", "id": 2, "method": "tools/list", "params": {}})
        names = {tool["name"] for tool in tools["result"]["tools"]}
        self.assertIn("verify_reference", names)
        self.assertIn("start_citation_audit", names)
        call = server.handle(
            {
                "jsonrpc": "2.0",
                "id": 3,
                "method": "tools/call",
                "params": {
                    "name": "verify_reference",
                    "arguments": {"doi": REAL.doi, "title": REAL.title},
                },
            }
        )
        payload = json.loads(call["result"]["content"][0]["text"])
        self.assertEqual(payload["status"], "verified")


class _MemorySocket:
    def __init__(self, raw_request: bytes):
        self._rfile = io.BytesIO(raw_request)
        self._wfile = io.BytesIO()

    def makefile(self, mode: str, *args, **kwargs):
        return self._rfile if "r" in mode else self._wfile

    def sendall(self, data: bytes) -> None:
        self._wfile.write(data)

    def close(self) -> None:
        pass


class _QuietHandler(vercel_entrypoint.handler):
    def log_message(self, format, *args):
        pass


class RemoteMCPHttpTests(unittest.TestCase):
    def setUp(self):
        self.verifier = CitationVerifier(FakeClient())
        self.gate = AuditGate(self.verifier)
        self.mcp = CiteGateMCP(verifier=self.verifier, gate=self.gate)
        self.orig_verifier = http_server.VERIFIER
        self.orig_gate = http_server.GATE
        self.orig_mcp = http_server.MCP
        http_server.VERIFIER = self.verifier
        http_server.GATE = self.gate
        http_server.MCP = self.mcp

    def tearDown(self):
        http_server.VERIFIER = self.orig_verifier
        http_server.GATE = self.orig_gate
        http_server.MCP = self.orig_mcp

    def _request(self, method, path, payload=None):
        body = b"" if payload is None else json.dumps(payload).encode("utf-8")
        headers = [
            f"{method} {path} HTTP/1.1",
            "Host: 127.0.0.1",
            "Connection: close",
        ]
        if payload is not None:
            headers.append("Content-Type: application/json")
            headers.append(f"Content-Length: {len(body)}")
        raw_req = ("\r\n".join(headers) + "\r\n\r\n").encode("ascii") + body
        sock = _MemorySocket(raw_req)
        _QuietHandler(sock, ("127.0.0.1", 12345), None)
        raw_resp = sock._wfile.getvalue()
        head, _, resp_body = raw_resp.partition(b"\r\n\r\n")
        status_line = head.split(b"\r\n", 1)[0].decode("ascii")
        status = int(status_line.split()[1])
        return status, resp_body

    def test_get_mcp_info_and_health(self):
        status, raw = self._request("GET", "/mcp")
        self.assertEqual(status, 200)
        info = json.loads(raw.decode("utf-8"))
        self.assertEqual(info["service"], "CiteGate MCP")
        self.assertEqual(info["endpoint"], "/mcp")
        self.assertEqual(len(info["tools"]), 12)
        self.assertIn("tools/list", info["methods"])

        health_status, health_raw = self._request("GET", "/api/health")
        self.assertEqual(health_status, 200)
        self.assertEqual(json.loads(health_raw.decode("utf-8"))["status"], "ok")

    def test_post_mcp_lifecycle_and_shared_gate(self):
        status, raw = self._request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 1, "method": "initialize", "params": {}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["result"]["serverInfo"]["name"], "CiteGate MCP")

        status, raw = self._request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "method": "notifications/initialized"},
        )
        self.assertEqual(status, 202)
        self.assertEqual(raw, b"")

        status, raw = self._request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 2, "method": "ping", "params": {}},
        )
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["result"], {})

        status, raw = self._request(
            "POST",
            "/mcp",
            {"jsonrpc": "2.0", "id": 3, "method": "tools/list", "params": {}},
        )
        self.assertEqual(status, 200)
        tools = json.loads(raw)["result"]["tools"]
        self.assertEqual(len(tools), 12)

        status, raw = self._request(
            "POST",
            "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 4,
                "method": "tools/call",
                "params": {"name": "verify_reference", "arguments": {}},
            },
        )
        self.assertEqual(status, 200)
        call_result = json.loads(raw)["result"]
        self.assertFalse(call_result["isError"])
        self.assertEqual(call_result["structuredContent"]["status"], "insufficient_data")

        status, raw = self._request(
            "POST",
            "/mcp",
            {
                "jsonrpc": "2.0",
                "id": 5,
                "method": "tools/call",
                "params": {
                    "name": "start_citation_audit",
                    "arguments": {"references": [{"id": "r1", "doi": REAL.doi, "title": REAL.title}]},
                },
            },
        )
        self.assertEqual(status, 200)
        session_id = json.loads(raw)["result"]["structuredContent"]["session_id"]

        api_status, api_raw = self._request("POST", "/api/audit/get", {"session_id": session_id})
        self.assertEqual(api_status, 200)
        self.assertEqual(json.loads(api_raw)["session_id"], session_id)

    def test_vercel_rewrite_query_path(self):
        status, raw = self._request("GET", "/api/index.py?__path=/mcp")
        self.assertEqual(status, 200)
        self.assertEqual(json.loads(raw)["endpoint"], "/mcp")


if __name__ == "__main__":
    unittest.main()
