# CiteGate submission copy

## Title

CiteGate MCP

## Short description

A citation integrity gate for AI research agents. CiteGate blocks unresolved citations, forces correction or replacement, rechecks replacements, and records every decision in an audit trail.

## Long description

AI research agents can invent citations, attach real DOIs to fabricated titles, or damage the metadata of real papers. Existing tools can check whether a reference exists, but an agent can still ignore the result and return a polished draft with unresolved citations.

CiteGate is an MCP server that closes that loop. The agent starts a citation audit, CiteGate checks every reference against Crossref, OpenAlex, and Semantic Scholar, and the draft remains blocked while any citation is unresolved. Metadata mismatches can be corrected from evidence and rechecked. Unresolved references must be removed or replaced, and every replacement is verified again before it can enter the bibliography. Ambiguous cases return to the human, and a human exception requires a written reason.

CiteGate returns calibrated statuses instead of a false valid-or-fake verdict: verified, metadata mismatch, not found, ambiguous, insufficient data, and source error. It also separates citation identity from abstract-level claim support and journal evidence from DOAJ, so a real paper is never presented as proof that a claim is true or a journal is legitimate.

The project includes a dependency-free MCP stdio server, a live web demo, unit tests, and a transparent 24-case benchmark. In the latest live benchmark, CiteGate reached 91.7% exact-status accuracy and passed zero of six fabricated references as verified. No citation leaves unchecked.

## Track

Tools & Toolkits for AI Agents

## Architecture

Research agent → MCP tools → citation verifier → Crossref, OpenAlex, Semantic Scholar, and DOAJ → citation integrity gate → correction or replacement → recheck → audit trail → final bibliography.

## Demo script

1. Show a draft with three citations.
2. Run the audit.
3. Point out one verified citation, one metadata mismatch, and one not-found citation.
4. Show that the gate is blocked.
5. Correct the damaged metadata and show the automatic recheck.
6. Replace the unresolved citation and show that the replacement is also rechecked.
7. Show the gate opening only after all three references are verified.
8. Show the audit trail and benchmark result.

## Slide outline

1. No citation leaves unchecked.
2. AI citations can be fabricated or damaged, with Walters and Wilder 2023 and Linardon et al. 2025 as evidence.
3. Checking is not enforcement. Agents can ignore a warning.
4. CiteGate loop: audit, block, correct or replace, recheck, record, release.
5. Live demo.
6. Architecture and MCP tools.
7. Benchmark: 22/24 exact-status accuracy, 0/6 fabricated passed.
8. Limits: not found is not proof of fabrication, abstract support is not full-text proof, journal evidence is not a verdict.
9. Vision: a citation integrity layer for every research agent.

## Video script, under five minutes

AI can write a beautiful literature review with references that do not exist. Walters and Wilder found fabricated citations in ChatGPT-generated reviews, and Linardon and colleagues found the same problem in GPT-4o mental-health reviews.

Checking a reference is only half the job. If the agent receives a warning and ignores it, the bad citation still reaches the user. CiteGate turns checking into a gate.

Here is a draft with three citations. One is verified. One is a real paper with damaged metadata. One cannot be found. The gate is blocked, so the agent cannot finalize.

CiteGate corrects the damaged metadata from Crossref and OpenAlex evidence, then checks it again. The unresolved reference is replaced, and the replacement is also checked before it can enter the bibliography. Only then does the gate open.

Every check, correction, replacement, and human exception is recorded in an audit trail. CiteGate also separates three questions that are often confused: whether the paper exists, whether its abstract supports the claim, and what evidence exists about its journal.

We measured the verifier with a transparent 24-case benchmark. It reached 91.7% exact-status accuracy and passed zero fabricated references as verified. The failures remain public in the repository.

CiteGate is not another paper search engine. It is the integrity layer between an AI research agent and its final answer. No citation leaves unchecked.
