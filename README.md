# CiteGate MCP

**No citation leaves unchecked.**

CiteGate is a citation integrity gate for AI research agents. Existing tools can check whether a reference exists. CiteGate closes the loop inside the agent workflow: it blocks unresolved citations, forces correction or replacement, rechecks every replacement, and records the evidence behind each decision.

New here? Start with [CiteGate in plain English](PLAIN-ENGLISH.md), a jargon-free explanation of the problem, the gate, and the benchmark.

## Why this exists

AI research agents can produce citations that look convincing but are fabricated, attached to the wrong DOI, or damaged in their metadata.

- Walters and Wilder found that 55% of GPT-3.5 citations and 18% of GPT-4 citations in their 2023 experiment were fabricated ([Scientific Reports, 2023](https://doi.org/10.1038/s41598-023-41032-5)).
- Linardon et al. found 35 fabricated citations out of 176, or 19.9%, in GPT-4o mental-health literature reviews generated in June 2025 ([JMIR Mental Health, 2025](https://doi.org/10.2196/80371)).
- A real paper can still have the wrong year, venue, authors, or DOI.
- A real paper does not automatically support the claim attached to it.
- A journal being absent from DOAJ does not make it predatory.

CiteGate keeps those questions separate.

## What is different

`verify_reference` alone is not the product. Similar MCP servers already exist.

CiteGate adds an enforcement loop:

1. The agent starts a citation audit for its draft.
2. CiteGate checks every reference against Crossref, OpenAlex, and Semantic Scholar.
3. The draft stays blocked while any citation is unresolved.
4. Metadata mismatches can be corrected from evidence and rechecked.
5. Unresolved references must be removed or replaced.
6. Every replacement is checked again. It is never trusted automatically.
7. Ambiguous cases return to the human.
8. A human exception requires a written reason.
9. Every decision is stored in an audit trail with a digest.
10. The bibliography is released only when the gate opens.

## MCP tools

| Tool | Purpose |
|---|---|
| `verify_reference` | Verify one citation and return status, evidence, field differences, and next action |
| `verify_references` | Verify a batch and report gate readiness |
| `find_reference_candidates` | Find real candidate works for a topic or broken citation |
| `get_reference_evidence` | Retrieve matched record and abstract evidence |
| `check_journal_evidence` | Return ISSN and DOAJ journal evidence without a predatory verdict |
| `start_citation_audit` | Start an audit session for a draft |
| `check_citation_audit` | Check all unresolved references |
| `correct_reference_metadata` | Apply evidence-backed correction, then recheck |
| `replace_reference` | Replace a blocked reference, then recheck the replacement |
| `remove_reference` | Remove a blocked reference with a recorded reason |
| `accept_citation_exception` | Human override with a mandatory written reason |
| `get_citation_audit` | Read gate state, blockers, bibliography, and audit trail |

## Citation statuses

- `verified`: the work exists and supplied metadata match.
- `metadata_mismatch`: the work exists, but claimed metadata differ, or the DOI points to another work.
- `not_found`: no sufficiently similar indexed record was found. This is not proof of fabrication.
- `ambiguous`: candidates are too close or the title is too generic.
- `insufficient_data`: neither DOI nor title was supplied.
- `source_error`: scholarly sources could not be checked reliably.

## Claim and journal evidence

When a claim is supplied, CiteGate also checks abstract-level support:

- `supports`
- `weakly_supports`
- `possible_contradiction`
- `insufficient_evidence`

This is a conservative evidence layer, not semantic proof.

Journal checking returns evidence such as ISSN, DOAJ listing, publisher, peer-review process, license, and APC information. It deliberately returns `verdict: evidence_only`. One database cannot prove that a journal is legitimate or predatory.

## Remote MCP endpoint

Hosted HTTP JSON-RPC endpoint:

```text
https://citegate-mcp.vercel.app/mcp
```

Example remote MCP client configuration (format may vary depending on your MCP client):

```json
{
  "mcpServers": {
    "citegate": {
      "url": "https://citegate-mcp.vercel.app/mcp"
    }
  }
}
```

Example `curl` request for `tools/list`:

```bash
curl -X POST https://citegate-mcp.vercel.app/mcp \
  -H "Content-Type: application/json" \
  -d '{"jsonrpc":"2.0","id":1,"method":"tools/list","params":{}}'
```

> Note: Audit sessions are currently stored in memory on the active server instance and are not guaranteed to persist across serverless instances.

## Run the MCP server locally (stdio)

Python 3.10 or newer is enough. There are no runtime dependencies and nothing to install.

```bash
git clone https://github.com/nurilzs/citegate-mcp.git
cd citegate-mcp
python -m citegate
```

The server speaks MCP over stdio, so it is normally started by an MCP client rather than run interactively.

Example MCP client configuration:

```json
{
  "mcpServers": {
    "citegate": {
      "command": "python3",
      "args": ["-m", "citegate"],
      "cwd": "/absolute/path/to/citegate-mcp"
    }
  }
}
```

Optional polite-pool contact for Crossref and OpenAlex:

```bash
CITEGATE_MAILTO=you@example.com python3 -m citegate
```

## Run the web demo

```bash
python3 -m citegate.http_server --port 8765
```

Open `http://127.0.0.1:8765`.

The demo draft contains:

1. One verified citation.
2. One real paper with damaged metadata.
3. One unresolved fabricated-looking citation.

The gate starts blocked, opens only after correction and replacement, and shows the complete audit trail.

## Deploy the web demo

The demo server reads `HOST` and `PORT` from the environment, so it can run on a hosted platform without code changes. A `render.yaml` Blueprint and a `Procfile` are included.

On Render, create a Blueprint from this repository, or create a Web Service with build command `pip install .` and start command `python3 -m citegate.http_server`. The platform supplies `PORT`, and the server binds to `0.0.0.0` automatically when `PORT` is set.

## Benchmark

Benchmark is not an MCP feature. It is the exam used to measure the MCP.

```bash
python3 benchmark/run_benchmark.py
```

The benchmark contains 24 labelled cases:

- Real verified references
- Metadata mismatches
- A DOI pointing to another work
- Fabricated references
- Insufficient data
- Hard no-DOI and generic-title cases

Latest live run:

- Exact-status accuracy: 22/24, or 91.7%
- Fabricated references passed as verified: 0/6
- Real verified references rejected or unresolved: 2/9

The failures are kept in `benchmark/report.json` and `benchmark/report.md`. This is a small hackathon benchmark, not a field-wide accuracy claim.

## Tests

```bash
python3 -m unittest discover -s tests -v
```

## Architecture

```text
Research agent
    |
    | MCP tools
    v
CiteGate MCP server
    |
    +-- Citation verifier
    |     +-- Crossref
    |     +-- OpenAlex
    |     +-- Semantic Scholar
    |     +-- DOAJ journal evidence
    |
    +-- Citation integrity gate
          +-- blockers
          +-- correction and recheck
          +-- replacement and recheck
          +-- human exceptions
          +-- audit trail and digest
```

## Limits

- Crossref, OpenAlex, Semantic Scholar, and DOAJ do not index every book, thesis, regional journal, or grey-literature source.
- `not_found` must never be presented as proof that a reference is fabricated.
- Abstract support is not full-text claim verification.
- Journal evidence is not a legitimacy score.
- Live source rate limits can produce `source_error` or unresolved cases.
- Audit sessions are currently in memory. A hosted version should persist them.

## Repository structure

```text
citegate/
  core.py         Citation verification against Crossref, OpenAlex,
                  Semantic Scholar, and DOAJ
  audit.py        Audit sessions, gate state, and audit trail
  mcp_server.py   MCP stdio server exposing the tools above
  http_server.py  Web demo and JSON API
web/              Web demo interface
benchmark/        24 labelled cases, runner, and latest report
tests/            Unit tests
examples/         Example draft and MCP client configuration
submission/       Hackathon cover, slides, and submission copy
PLAIN-ENGLISH.md  Jargon-free explanation of the project
```

## License

MIT.
