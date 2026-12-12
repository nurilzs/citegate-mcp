"""Core citation verification for CiteGate.

The verifier deliberately separates three questions:
1. Does the cited work exist and do its metadata match?
2. What evidence exists about the journal or venue?
3. Does the abstract support the claim attached to the citation?

Only the first question decides the citation status.  The other two are
returned as evidence layers so a real paper is never presented as proof that
its journal is legitimate or that a claim is true.
"""

from __future__ import annotations

import difflib
import html
import json
import os
import re
import time
import unicodedata
import urllib.error
import urllib.parse
import urllib.request
from dataclasses import dataclass, field
from typing import Any, Callable, Iterable


USER_AGENT = "CiteGate/0.1.0 (citation integrity research; contact via project repository)"
STOPWORDS = {
    "a", "an", "and", "are", "as", "at", "be", "by", "for", "from", "in",
    "into", "is", "it", "of", "on", "or", "that", "the", "their", "this",
    "to", "using", "with", "within", "without",
}
NEGATION_WORDS = {
    "no", "not", "never", "none", "neither", "nor", "without", "fails",
    "failed", "failure", "unable", "absence", "lack", "lacks", "lacking",
}


class SourceError(Exception):
    """A scholarly source could not be checked reliably."""


@dataclass
class WorkRecord:
    source: str
    doi: str | None = None
    title: str | None = None
    authors: list[str] = field(default_factory=list)
    year: int | None = None
    venue: str | None = None
    publisher: str | None = None
    issns: list[str] = field(default_factory=list)
    abstract: str | None = None
    url: str | None = None
    work_type: str | None = None
    is_retracted: bool = False
    updates: list[dict[str, Any]] = field(default_factory=list)
    cited_by_count: int | None = None
    open_access_url: str | None = None
    source_id: str | None = None
    is_in_doaj: bool | None = None

    def public(self) -> dict[str, Any]:
        return {
            "source": self.source,
            "doi": self.doi,
            "title": self.title,
            "authors": self.authors,
            "year": self.year,
            "venue": self.venue,
            "publisher": self.publisher,
            "issns": self.issns,
            "abstract": self.abstract,
            "url": self.url,
            "type": self.work_type,
            "is_retracted": self.is_retracted,
            "updates": self.updates,
            "cited_by_count": self.cited_by_count,
            "open_access_url": self.open_access_url,
            "source_id": self.source_id,
            "is_in_doaj": self.is_in_doaj,
        }


def normalize_text(value: Any) -> str:
    if value is None:
        return ""
    text = unicodedata.normalize("NFKD", str(value))
    text = "".join(ch for ch in text if not unicodedata.combining(ch))
    text = html.unescape(text).lower()
    text = re.sub(r"[^a-z0-9]+", " ", text)
    return re.sub(r"\s+", " ", text).strip()


def normalize_doi(value: Any) -> str | None:
    if not value:
        return None
    doi = str(value).strip()
    doi = re.sub(r"^https?://(?:dx\.)?doi\.org/", "", doi, flags=re.I)
    doi = re.sub(r"^doi:\s*", "", doi, flags=re.I)
    doi = doi.strip().strip(".,;)]")
    return doi.lower() or None


def normalize_issn(value: Any) -> str | None:
    if not value:
        return None
    issn = re.sub(r"[^0-9xX]", "", str(value)).upper()
    if len(issn) != 8:
        return None
    return f"{issn[:4]}-{issn[4:]}"


def token_set(value: Any) -> set[str]:
    return {token for token in normalize_text(value).split() if token not in STOPWORDS}


def similarity(left: Any, right: Any) -> float:
    a, b = normalize_text(left), normalize_text(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    seq = difflib.SequenceMatcher(None, a, b).ratio()
    at, bt = token_set(a), token_set(b)
    jaccard = len(at & bt) / len(at | bt) if at and bt else 0.0
    containment = len(at & bt) / min(len(at), len(bt)) if at and bt else 0.0
    return max(seq, jaccard, containment * 0.96)


def title_similarity(left: Any, right: Any) -> float:
    """Title similarity that does not reward a tiny found title.

    A claimed short title may omit a subtitle, so containment is useful in
    that direction.  The reverse is dangerous: a record titled
    "Bibliography" must not match a long fabricated title containing that
    one word.
    """
    a, b = normalize_text(left), normalize_text(right)
    if not a or not b:
        return 0.0
    if a == b:
        return 1.0
    at, bt = token_set(a), token_set(b)
    if not at or not bt:
        return difflib.SequenceMatcher(None, a, b).ratio()
    overlap = len(at & bt)
    precision = overlap / len(bt)
    recall = overlap / len(at)
    f1 = 2 * precision * recall / (precision + recall) if precision + recall else 0.0
    seq = difflib.SequenceMatcher(None, a, b).ratio()
    score = max(f1, seq)
    if at <= bt and len(at) >= 4:
        score = max(score, 0.94)
    return score


def surname(name: Any) -> str:
    normalized = normalize_text(name)
    if not normalized:
        return ""
    # Bibliographies often use "Family, Given".  The comma is removed by
    # normalization, so detect it from the original string first.
    if "," in str(name):
        return normalize_text(str(name).split(",", 1)[0]).split()[-1]
    return normalized.split()[-1]


def author_overlap(claimed: Iterable[Any], found: Iterable[Any]) -> float | None:
    claimed_names = [surname(name) for name in claimed if surname(name)]
    found_names = {surname(name) for name in found if surname(name)}
    if not claimed_names or not found_names:
        return None
    return sum(1 for name in claimed_names if name in found_names) / len(claimed_names)


def clean_abstract(value: Any) -> str | None:
    if not value:
        return None
    text = re.sub(r"<[^>]+>", " ", str(value))
    text = html.unescape(re.sub(r"\s+", " ", text)).strip()
    return text or None


def reconstruct_abstract(index: dict[str, list[int]] | None) -> str | None:
    if not index:
        return None
    positioned: list[tuple[int, str]] = []
    for word, positions in index.items():
        for position in positions:
            positioned.append((position, word))
    if not positioned:
        return None
    return " ".join(word for _, word in sorted(positioned))


class ScholarlyClient:
    """Small, dependency-free client for Crossref, OpenAlex, and DOAJ."""

    def __init__(
        self,
        timeout: float = 12.0,
        mailto: str | None = None,
        opener: Callable[..., Any] | None = None,
        cache_ttl: float = 3600.0,
    ) -> None:
        self.timeout = timeout
        self.mailto = mailto or os.getenv("CITEGATE_MAILTO")
        self.opener = opener or urllib.request.urlopen
        self.cache_ttl = cache_ttl
        self._cache: dict[str, tuple[float, Any]] = {}

    def _get_json(self, url: str, *, allow_404: bool = False) -> Any | None:
        cached = self._cache.get(url)
        if cached and time.time() - cached[0] < self.cache_ttl:
            return cached[1]
        request = urllib.request.Request(
            url,
            headers={
                "Accept": "application/json",
                "User-Agent": USER_AGENT + (f" mailto:{self.mailto}" if self.mailto else ""),
            },
        )
        last_error: Exception | None = None
        for attempt in range(3):
            try:
                with self.opener(request, timeout=self.timeout) as response:
                    payload = json.loads(response.read().decode("utf-8"))
                self._cache[url] = (time.time(), payload)
                return payload
            except urllib.error.HTTPError as exc:
                if exc.code == 404 and allow_404:
                    self._cache[url] = (time.time(), None)
                    return None
                last_error = exc
                if exc.code not in {429, 500, 502, 503, 504}:
                    break
            except Exception as exc:  # network, timeout, invalid JSON
                last_error = exc
            if attempt < 2:
                time.sleep(0.35 * (attempt + 1))
        raise SourceError(f"Could not check {urllib.parse.urlparse(url).netloc}: {last_error}")

    def _with_mailto(self, params: dict[str, Any]) -> dict[str, Any]:
        if self.mailto:
            params = {**params, "mailto": self.mailto}
        return params

    @staticmethod
    def _crossref_record(item: dict[str, Any]) -> WorkRecord:
        authors = []
        for author in item.get("author") or []:
            name = " ".join(
                part for part in [author.get("given"), author.get("family")] if part
            ) or author.get("name")
            if name:
                authors.append(name)
        year = None
        for key in ("published", "published-print", "published-online", "issued", "created"):
            parts = (((item.get(key) or {}).get("date-parts") or [[None]])[0])
            if parts and parts[0]:
                year = int(parts[0])
                break
        updates = []
        for update in item.get("update-to") or []:
            updates.append(
                {
                    "type": update.get("type"),
                    "doi": normalize_doi(update.get("DOI")),
                    "label": update.get("label"),
                }
            )
        title = (item.get("title") or [None])[0]
        venue = (item.get("container-title") or [None])[0]
        return WorkRecord(
            source="Crossref",
            doi=normalize_doi(item.get("DOI")),
            title=title,
            authors=authors,
            year=year,
            venue=venue,
            publisher=item.get("publisher"),
            issns=[issn for issn in (normalize_issn(v) for v in item.get("ISSN") or []) if issn],
            abstract=clean_abstract(item.get("abstract")),
            url=item.get("URL"),
            work_type=item.get("type"),
            is_retracted=any("retract" in str(u.get("type", "")).lower() for u in updates),
            updates=updates,
            cited_by_count=item.get("is-referenced-by-count"),
        )

    @staticmethod
    def _openalex_record(item: dict[str, Any]) -> WorkRecord:
        authors = []
        for authorship in item.get("authorships") or []:
            name = ((authorship.get("author") or {}).get("display_name"))
            if name:
                authors.append(name)
        location = item.get("primary_location") or {}
        source = location.get("source") or {}
        issns = []
        for value in [source.get("issn_l"), *(source.get("issn") or [])]:
            issn = normalize_issn(value)
            if issn and issn not in issns:
                issns.append(issn)
        best_oa = item.get("best_oa_location") or {}
        return WorkRecord(
            source="OpenAlex",
            doi=normalize_doi(item.get("doi")),
            title=item.get("display_name") or item.get("title"),
            authors=authors,
            year=item.get("publication_year"),
            venue=source.get("display_name"),
            publisher=source.get("host_organization_name"),
            issns=issns,
            abstract=reconstruct_abstract(item.get("abstract_inverted_index")),
            url=location.get("landing_page_url") or item.get("id"),
            work_type=item.get("type"),
            is_retracted=bool(item.get("is_retracted")),
            cited_by_count=item.get("cited_by_count"),
            open_access_url=best_oa.get("pdf_url") or best_oa.get("landing_page_url"),
            source_id=item.get("id"),
            is_in_doaj=source.get("is_in_doaj"),
        )

    def crossref_by_doi(self, doi: str) -> WorkRecord | None:
        encoded = urllib.parse.quote(doi, safe="")
        payload = self._get_json(
            f"https://api.crossref.org/works/{encoded}", allow_404=True
        )
        if not payload:
            return None
        return self._crossref_record(payload.get("message") or {})

    def openalex_by_doi(self, doi: str) -> WorkRecord | None:
        encoded = urllib.parse.quote(f"https://doi.org/{doi}", safe="")
        payload = self._get_json(
            f"https://api.openalex.org/works/{encoded}", allow_404=True
        )
        if not payload:
            return None
        return self._openalex_record(payload)

    def search_crossref(
        self, query: str, rows: int = 5, title: str | None = None
    ) -> list[WorkRecord]:
        params = self._with_mailto(
            {
                "query.title" if title else "query.bibliographic": title or query,
                "rows": rows,
                "select": "DOI,title,author,published,published-print,published-online,issued,container-title,publisher,ISSN,abstract,URL,type,update-to,is-referenced-by-count",
            }
        )
        url = "https://api.crossref.org/works?" + urllib.parse.urlencode(params)
        payload = self._get_json(url)
        items = ((payload or {}).get("message") or {}).get("items") or []
        return [self._crossref_record(item) for item in items]

    def search_openalex(self, query: str, rows: int = 5) -> list[WorkRecord]:
        params = self._with_mailto({"search": query, "per-page": rows})
        url = "https://api.openalex.org/works?" + urllib.parse.urlencode(params)
        payload = self._get_json(url)
        return [self._openalex_record(item) for item in (payload or {}).get("results") or []]

    @staticmethod
    def _semantic_record(item: dict[str, Any]) -> WorkRecord:
        external = item.get("externalIds") or {}
        venue = item.get("venue") or ((item.get("publicationVenue") or {}).get("name"))
        return WorkRecord(
            source="Semantic Scholar",
            doi=normalize_doi(external.get("DOI")),
            title=item.get("title"),
            authors=[a.get("name") for a in item.get("authors") or [] if a.get("name")],
            year=item.get("year"),
            venue=venue,
            abstract=clean_abstract(item.get("abstract")),
            url=item.get("url"),
            work_type=", ".join(item.get("publicationTypes") or []) or None,
            cited_by_count=item.get("citationCount"),
            open_access_url=((item.get("openAccessPdf") or {}).get("url")),
            source_id=item.get("paperId"),
        )

    def semantic_by_doi(self, doi: str) -> WorkRecord | None:
        fields = "title,authors,year,venue,publicationVenue,externalIds,abstract,url,publicationTypes,citationCount,openAccessPdf"
        encoded = urllib.parse.quote(f"DOI:{doi}", safe="")
        payload = self._get_json(
            f"https://api.semanticscholar.org/graph/v1/paper/{encoded}?fields={fields}",
            allow_404=True,
        )
        return self._semantic_record(payload) if payload else None

    def search_semantic(self, query: str, rows: int = 5) -> list[WorkRecord]:
        fields = "title,authors,year,venue,publicationVenue,externalIds,abstract,url,publicationTypes,citationCount,openAccessPdf"
        params = {"query": query, "limit": rows, "fields": fields}
        url = "https://api.semanticscholar.org/graph/v1/paper/search?" + urllib.parse.urlencode(params)
        payload = self._get_json(url)
        return [self._semantic_record(item) for item in (payload or {}).get("data") or []]

    def doaj_by_issn(self, issn: str) -> dict[str, Any] | None:
        query = urllib.parse.quote(f"issn:{issn}", safe="")
        payload = self._get_json(
            f"https://doaj.org/api/search/journals/{query}?page=1&pageSize=1"
        )
        results = (payload or {}).get("results") or []
        return results[0] if results else None

    def doaj_by_title(self, title: str) -> dict[str, Any] | None:
        query = urllib.parse.quote(f'bibjson.title:"{title}"', safe="")
        payload = self._get_json(
            f"https://doaj.org/api/search/journals/{query}?page=1&pageSize=3"
        )
        results = (payload or {}).get("results") or []
        best = None
        best_score = 0.0
        for result in results:
            found_title = ((result.get("bibjson") or {}).get("title"))
            score = similarity(title, found_title)
            if score > best_score:
                best, best_score = result, score
        return best if best_score >= 0.82 else None


def compare_reference(claimed: dict[str, Any], record: WorkRecord) -> dict[str, Any]:
    title_score = title_similarity(claimed.get("title"), record.title) if claimed.get("title") else None
    author_score = author_overlap(claimed.get("authors") or [], record.authors)
    venue_score = similarity(claimed.get("venue"), record.venue) if claimed.get("venue") else None
    doi_match = None
    if claimed.get("doi") and record.doi:
        doi_match = normalize_doi(claimed["doi"]) == record.doi
    year_match = None
    if claimed.get("year") and record.year:
        year_match = abs(int(claimed["year"]) - int(record.year)) <= 1

    weighted: list[tuple[float, float]] = []
    if title_score is not None:
        weighted.append((title_score, 0.48))
    if author_score is not None:
        weighted.append((author_score, 0.24))
    if doi_match is not None:
        weighted.append((1.0 if doi_match else 0.0, 0.16))
    if year_match is not None:
        weighted.append((1.0 if year_match else 0.0, 0.06))
    if venue_score is not None:
        weighted.append((venue_score, 0.06))
    score = (
        sum(value * weight for value, weight in weighted) / sum(weight for _, weight in weighted)
        if weighted
        else 0.0
    )

    matched: list[str] = []
    different: list[dict[str, Any]] = []

    def add(field: str, ok: bool | None, claimed_value: Any, found_value: Any) -> None:
        if ok is None:
            return
        if ok:
            matched.append(field)
        else:
            different.append(
                {"field": field, "claimed": claimed_value, "found": found_value}
            )

    add("doi", doi_match, normalize_doi(claimed.get("doi")), record.doi)
    add("title", None if title_score is None else title_score >= 0.86, claimed.get("title"), record.title)
    add(
        "authors",
        None if author_score is None or not record.authors else author_score >= 0.5,
        claimed.get("authors"),
        record.authors,
    )
    add("year", year_match, claimed.get("year"), record.year)
    add(
        "venue",
        None if venue_score is None or not record.venue else venue_score >= 0.72,
        claimed.get("venue"),
        record.venue,
    )

    return {
        "score": round(score, 4),
        "title_score": None if title_score is None else round(title_score, 4),
        "author_score": None if author_score is None else round(author_score, 4),
        "venue_score": None if venue_score is None else round(venue_score, 4),
        "matched_fields": matched,
        "different_fields": different,
        "record": record,
    }


def merge_records(records: list[WorkRecord]) -> list[WorkRecord]:
    """Deduplicate by DOI while retaining the richest metadata."""
    merged: dict[str, WorkRecord] = {}
    anonymous: list[WorkRecord] = []
    for record in records:
        if not record.doi:
            anonymous.append(record)
            continue
        existing = merged.get(record.doi)
        if existing is None:
            merged[record.doi] = record
            continue
        # Crossref is preferred for publisher metadata, OpenAlex for abstract
        # and open-access evidence.  Fill gaps rather than replacing identity.
        for attr in (
            "title", "authors", "year", "venue", "publisher", "issns", "abstract",
            "url", "work_type", "cited_by_count", "open_access_url", "source_id",
            "is_in_doaj",
        ):
            if not getattr(existing, attr) and getattr(record, attr):
                setattr(existing, attr, getattr(record, attr))
        existing.is_retracted = existing.is_retracted or record.is_retracted
        existing.updates.extend(record.updates)
        if record.source not in existing.source:
            existing.source = f"{existing.source}+{record.source}"
    return [*merged.values(), *anonymous]


class CitationVerifier:
    def __init__(self, client: ScholarlyClient | None = None) -> None:
        self.client = client or ScholarlyClient()

    def verify_reference(self, reference: dict[str, Any]) -> dict[str, Any]:
        claimed = {
            "doi": normalize_doi(reference.get("doi")),
            "title": reference.get("title"),
            "authors": reference.get("authors") or [],
            "year": reference.get("year"),
            "venue": reference.get("venue"),
            "claim": reference.get("claim"),
        }
        if not claimed["doi"] and not claimed["title"]:
            return {
                "status": "insufficient_data",
                "claimed": claimed,
                "score": 0.0,
                "matched_fields": [],
                "different_fields": [],
                "evidence": None,
                "sources_checked": [],
                "source_errors": [],
                "recommended_action": "request_more_data",
                "explanation": "A DOI or title is required before this reference can be checked responsibly.",
            }

        records: list[WorkRecord] = []
        sources_checked: list[str] = []
        source_errors: list[str] = []

        if claimed["doi"]:
            for source, lookup in (
                ("Crossref", self.client.crossref_by_doi),
                ("OpenAlex", self.client.openalex_by_doi),
            ):
                try:
                    record = lookup(claimed["doi"])
                    sources_checked.append(source)
                    if record:
                        records.append(record)
                except SourceError as exc:
                    source_errors.append(str(exc))

        # Search by title when there is no DOI, the DOI was not found, or the
        # DOI record does not resemble the claimed title.  The last case is
        # the important "real DOI attached to a fabricated title" failure.
        doi_title_score = max(
            (title_similarity(claimed["title"], record.title) for record in records),
            default=0.0,
        )
        needs_search = bool(claimed["title"]) and (
            not claimed["doi"] or not records or doi_title_score < 0.86
        )
        if needs_search:
            query_parts = [str(claimed["title"])]
            if claimed["authors"]:
                query_parts.append(" ".join(str(a) for a in claimed["authors"][:3]))
            query = " ".join(query_parts)
            searches = (
                ("Crossref", lambda: self.client.search_crossref(query, rows=5, title=str(claimed["title"]))),
                ("OpenAlex", lambda: self.client.search_openalex(query, rows=5)),
                ("Semantic Scholar", lambda: self.client.search_semantic(query, rows=5)),
            )
            for source, search in searches:
                try:
                    records.extend(search())
                    if source not in sources_checked:
                        sources_checked.append(source)
                except SourceError as exc:
                    source_errors.append(str(exc))

        records = merge_records(records)
        if not records:
            status = "source_error" if source_errors and not sources_checked else "not_found"
            return {
                "status": status,
                "claimed": claimed,
                "score": 0.0,
                "matched_fields": [],
                "different_fields": [],
                "evidence": None,
                "candidates": [],
                "sources_checked": sources_checked,
                "source_errors": source_errors,
                "recommended_action": "retry" if status == "source_error" else "remove_or_replace",
                "explanation": (
                    "The scholarly sources could not be checked."
                    if status == "source_error"
                    else "No sufficiently similar record was found. This is not proof of fabrication."
                ),
            }

        comparisons = sorted(
            (compare_reference(claimed, record) for record in records),
            key=lambda item: item["score"],
            reverse=True,
        )
        best = comparisons[0]
        second_score = comparisons[1]["score"] if len(comparisons) > 1 else 0.0
        record: WorkRecord = best["record"]

        title_ok = best["title_score"] is None or best["title_score"] >= 0.86
        author_ok = best["author_score"] is None or best["author_score"] >= 0.5
        identity_ok = title_ok and author_ok and best["score"] >= 0.72

        generic_title = (
            not claimed["doi"]
            and not claimed["authors"]
            and len(token_set(claimed["title"])) <= 3
        )
        if generic_title and best["score"] >= 0.55:
            status = "ambiguous"
            action = "ask_user_to_choose"
            explanation = "The title is too generic to identify one work without authors or a DOI."
        elif not identity_ok:
            # A DOI that resolves to a different work is a metadata mismatch,
            # not a successful verification.
            if claimed["doi"] and record.doi == claimed["doi"]:
                status = "metadata_mismatch"
                action = "correct_or_replace"
                explanation = "The DOI resolves, but it points to a work that does not match the claimed identity."
            elif best["score"] >= 0.55:
                status = "ambiguous"
                action = "ask_user_to_choose"
                explanation = "A similar work exists, but the identity match is not strong enough to verify automatically."
            else:
                status = "not_found"
                action = "remove_or_replace"
                explanation = "No sufficiently similar record was found. This is not proof of fabrication."
        elif (
            best["score"] >= 0.72
            and second_score >= 0.72
            and best["score"] - second_score < 0.04
            and not (
                normalize_text(record.title)
                == normalize_text(comparisons[1]["record"].title)
                and author_overlap(record.authors, comparisons[1]["record"].authors)
            )
        ):
            # Do not call near-identical versions ambiguous when one is the
            # exact DOI supplied by the author.
            if claimed["doi"] and record.doi == claimed["doi"]:
                status = "verified" if not best["different_fields"] else "metadata_mismatch"
                action = "keep" if status == "verified" else "correct_metadata"
                explanation = "The supplied DOI identifies the matched work."
            else:
                status = "ambiguous"
                action = "ask_user_to_choose"
                explanation = "Two candidate works match almost equally well."
        elif best["different_fields"]:
            status = "metadata_mismatch"
            action = "correct_metadata"
            explanation = "The work exists, but one or more claimed metadata fields differ from the record."
        else:
            status = "verified"
            action = "keep"
            explanation = "The work was found and the supplied metadata match the record."

        if record.is_retracted and status == "verified":
            status = "metadata_mismatch"
            action = "remove_or_replace"
            explanation = "The work exists but is marked as retracted."

        result = {
            "status": status,
            "claimed": claimed,
            "score": best["score"],
            "title_score": best["title_score"],
            "author_score": best["author_score"],
            "venue_score": best["venue_score"],
            "matched_fields": best["matched_fields"],
            "different_fields": best["different_fields"],
            "evidence": record.public() if status != "not_found" else None,
            "candidates": [
                {
                    "score": item["score"],
                    "record": item["record"].public(),
                    "matched_fields": item["matched_fields"],
                    "different_fields": item["different_fields"],
                }
                for item in comparisons[:3]
            ],
            "sources_checked": sources_checked,
            "source_errors": source_errors,
            "recommended_action": action,
            "explanation": explanation,
        }
        if claimed.get("claim") and status in {"verified", "metadata_mismatch", "ambiguous"}:
            result["claim_support"] = assess_claim_support(claimed["claim"], record)
        return result

    def verify_references(self, references: list[dict[str, Any]]) -> dict[str, Any]:
        results = [self.verify_reference(reference) for reference in references]
        summary: dict[str, int] = {}
        for result in results:
            summary[result["status"]] = summary.get(result["status"], 0) + 1
        return {
            "summary": summary,
            "total": len(results),
            "results": results,
            "gate": {
                "ready": all(result["status"] == "verified" for result in results),
                "blocking_statuses": sorted(
                    {result["status"] for result in results if result["status"] != "verified"}
                ),
            },
        }

    def find_candidates(
        self, query: str, authors: list[str] | None = None, rows: int = 5
    ) -> dict[str, Any]:
        search_query = query
        if authors:
            search_query += " " + " ".join(authors[:3])
        records: list[WorkRecord] = []
        errors: list[str] = []
        sources: list[str] = []
        for source, search in (
            ("Crossref", self.client.search_crossref),
            ("OpenAlex", self.client.search_openalex),
        ):
            try:
                records.extend(search(search_query, rows=rows))
                sources.append(source)
            except SourceError as exc:
                errors.append(str(exc))
        records = merge_records(records)
        ranked = sorted(
            records,
            key=lambda record: title_similarity(query, record.title),
            reverse=True,
        )
        return {
            "query": query,
            "sources_checked": sources,
            "source_errors": errors,
            "candidates": [record.public() for record in ranked[:rows]],
        }

    def get_evidence(self, doi: str | None = None, title: str | None = None) -> dict[str, Any]:
        result = self.verify_reference({"doi": doi, "title": title})
        return {
            "status": result["status"],
            "evidence": result.get("evidence"),
            "candidates": result.get("candidates", []),
            "sources_checked": result.get("sources_checked", []),
            "source_errors": result.get("source_errors", []),
        }

    def journal_evidence(
        self,
        venue: str | None = None,
        issn: str | None = None,
        doi: str | None = None,
    ) -> dict[str, Any]:
        record: WorkRecord | None = None
        errors: list[str] = []
        if doi:
            result = self.verify_reference({"doi": normalize_doi(doi)})
            evidence = result.get("evidence")
            if evidence:
                venue = venue or evidence.get("venue")
                issn = issn or ((evidence.get("issns") or [None])[0])
        normalized_issn = normalize_issn(issn)
        doaj_record = None
        try:
            if normalized_issn:
                doaj_record = self.client.doaj_by_issn(normalized_issn)
            if doaj_record is None and venue:
                doaj_record = self.client.doaj_by_title(venue)
        except SourceError as exc:
            errors.append(str(exc))

        bibjson = (doaj_record or {}).get("bibjson") or {}
        identifiers = bibjson.get("identifier") or []
        doaj_issns = []
        for value in [bibjson.get("pissn"), bibjson.get("eissn")]:
            issn = normalize_issn(value)
            if issn and issn not in doaj_issns:
                doaj_issns.append(issn)
        for item in identifiers:
            issn = normalize_issn(item.get("id"))
            if issn and issn not in doaj_issns:
                doaj_issns.append(issn)
        signals = []
        if normalized_issn:
            signals.append(
                {
                    "signal": "issn_supplied",
                    "value": normalized_issn,
                    "interpretation": "An ISSN identifies a serial. It does not by itself prove journal quality.",
                }
            )
        if doaj_record:
            signals.append(
                {
                    "signal": "listed_in_doaj",
                    "value": True,
                    "interpretation": "The journal is listed in DOAJ at the time of checking.",
                }
            )
        elif venue or normalized_issn:
            signals.append(
                {
                    "signal": "listed_in_doaj",
                    "value": False,
                    "interpretation": "No matching DOAJ record was found. Subscription and non-open-access journals are commonly absent.",
                }
            )
        if bibjson.get("publisher"):
            signals.append(
                {
                    "signal": "publisher_identified",
                    "value": bibjson["publisher"].get("name"),
                    "interpretation": "DOAJ identifies the publisher.",
                }
            )
        editorial = bibjson.get("editorial") or {}
        if editorial.get("review_process"):
            signals.append(
                {
                    "signal": "peer_review_process",
                    "value": editorial.get("review_process"),
                    "interpretation": "DOAJ records a peer-review process for this journal.",
                }
            )
        return {
            "venue": venue,
            "issn": normalized_issn,
            "doaj": {
                "listed": bool(doaj_record),
                "title": bibjson.get("title"),
                "issns": doaj_issns,
                "publisher": (bibjson.get("publisher") or {}).get("name"),
                "country": (bibjson.get("publisher") or {}).get("country"),
                "license": bibjson.get("license"),
                "apc": bibjson.get("apc"),
                "editorial": editorial,
                "website": ((bibjson.get("ref") or {}).get("journal")),
            },
            "signals": signals,
            "source_errors": errors,
            "verdict": "evidence_only",
            "explanation": "CiteGate reports journal evidence and risk signals. It does not issue a predatory or legitimate verdict from one database.",
        }


def assess_claim_support(claim: str, record: WorkRecord) -> dict[str, Any]:
    """Conservative abstract-level claim support.

    This is intentionally not presented as semantic proof.  It combines term
    coverage, numbers, and negation cues, and returns insufficient evidence
    when the abstract is missing or overlap is weak.
    """
    if not record.abstract:
        return {
            "status": "insufficient_evidence",
            "score": 0.0,
            "evidence_text": None,
            "explanation": "No abstract was available from Crossref or OpenAlex.",
        }
    claim_tokens = token_set(claim)
    abstract_tokens = token_set(record.abstract)
    if not claim_tokens:
        return {
            "status": "insufficient_evidence",
            "score": 0.0,
            "evidence_text": record.abstract[:600],
            "explanation": "The claim did not contain enough checkable terms.",
        }
    coverage = len(claim_tokens & abstract_tokens) / len(claim_tokens)
    claim_numbers = set(re.findall(r"\d+(?:[.,]\d+)?%?", claim))
    abstract_numbers = set(re.findall(r"\d+(?:[.,]\d+)?%?", record.abstract))
    number_match = None
    if claim_numbers:
        number_match = bool(claim_numbers & abstract_numbers)
    claim_negation = bool(set(normalize_text(claim).split()) & NEGATION_WORDS)
    abstract_negation = bool(set(normalize_text(record.abstract).split()) & NEGATION_WORDS)

    score = coverage
    if number_match is True:
        score = min(1.0, score + 0.12)
    elif number_match is False:
        score = max(0.0, score - 0.18)

    if coverage >= 0.58 and number_match is not False and claim_negation == abstract_negation:
        status = "supports"
        explanation = "The abstract covers most checkable claim terms with no obvious number or negation conflict."
    elif coverage >= 0.34:
        status = "weakly_supports"
        explanation = "The abstract is related to the claim, but coverage is not strong enough for a firm conclusion."
    elif coverage >= 0.18 and claim_negation != abstract_negation:
        status = "possible_contradiction"
        explanation = "The abstract is related but its negation pattern differs from the claim. Human review is required."
    else:
        status = "insufficient_evidence"
        explanation = "The abstract does not contain enough overlapping evidence for this claim."
    return {
        "status": status,
        "score": round(score, 4),
        "term_coverage": round(coverage, 4),
        "matched_terms": sorted(claim_tokens & abstract_tokens),
        "claim_numbers": sorted(claim_numbers),
        "abstract_numbers": sorted(abstract_numbers),
        "evidence_text": record.abstract[:900],
        "explanation": explanation,
        "method": "abstract term coverage with number and negation checks",
    }
