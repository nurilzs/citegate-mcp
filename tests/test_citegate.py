import json
import unittest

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


if __name__ == "__main__":
    unittest.main()
