"""Evaluate evidence for paper identity separately from bibliographic consistency."""
import re
import unicodedata
from typing import List, Optional

from requests import RequestException

from .models import PaperReference
from .paper_resolver import AcademicPaperResolver, normalise_doi, title_similarity, normalise_title
from .verification_models import AcademicPaperMetadata, PaperVerification

VERIFIED_TITLE_THRESHOLD = 0.90
REVIEW_TITLE_THRESHOLD = 0.72


def _author_match(submitted: Optional[str], verified: List[str]) -> Optional[bool]:
    from .metadata_repairs import author_match
    return author_match(submitted, verified)


def _title_contained(submitted: Optional[str], found: Optional[str]) -> bool:
    a, b = normalise_title(submitted), normalise_title(found)
    return bool(len(b.split()) >= 8 and len(b) >= 45 and b in a)


def _build_result(paper: PaperReference, metadata: Optional[AcademicPaperMetadata]) -> PaperVerification:
    submitted_doi = normalise_doi(paper.doi)
    base = dict(submitted_title=paper.title, submitted_authors=paper.authors,
                submitted_year=paper.year, submitted_doi=submitted_doi)
    if metadata is None:
        return PaperVerification(**base, status="not_found",
                                 notes=["No sufficiently reliable academic metadata match was found."])

    score = title_similarity(paper.title, metadata.title)
    year_match = paper.year == metadata.year if paper.year is not None and metadata.year is not None else None
    author_match = _author_match(paper.authors, metadata.authors)
    doi_match = bool(submitted_doi and metadata.doi and submitted_doi.casefold() == metadata.doi.casefold())
    title_match = score >= VERIFIED_TITLE_THRESHOLD if paper.title and metadata.title else None
    # A provider may drop a subtitle. Accept only a substantial main-title
    # match plus exact DOI/year corroboration and no conflicting author signal.
    # A similar title or matching DOI alone is not sufficient.
    submitted_main = re.split(r"[:\u2013\u2014]", paper.title or "", maxsplit=1)[0]
    resolved_main = re.split(r"[:\u2013\u2014]", metadata.title or "", maxsplit=1)[0]
    a, b = normalise_title(submitted_main), normalise_title(resolved_main)
    subtitle_match = bool(a and a == b and len(a.split()) >= 5 and len(a) >= 25
                          and doi_match and year_match is True and author_match is not False
                          and (submitted_main != (paper.title or "") or resolved_main != (metadata.title or "")))
    if subtitle_match:title_match = True
    contaminated_title = bool(_title_contained(paper.title, metadata.title) and author_match is True)

    notes = []
    if subtitle_match:notes.append("Main title, DOI and publication year corroborate identity; provider/submitted subtitle differs or is omitted.")
    if contaminated_title and not title_match:
        notes.append("Matched a long title embedded in an apparently contaminated extracted reference title.")
    elif title_match is False:
        notes.append("Academic metadata title differs from the extracted reference title.")
    if year_match is False:
        notes.append(f"Publication year differs: submitted {paper.year}, database {metadata.year}.")
        if (title_match or contaminated_title) and author_match is True:
            notes.append("Paper identity appears strong; check preprint, conference, online-first and journal publication versions.")
    if author_match is False:
        notes.append("Extracted author surnames do not clearly match database authors.")
    if year_match is None:
        notes.append("Publication year could not be compared because one value is missing.")
    if author_match is None:
        notes.append("Author match could not be determined confidently.")

    # A searchable title is not proof of identity. OpenAlex may suggest a
    # thematically similar but completely different paper. In particular,
    # a near-ish title PLUS conflicting authors and year must not become a
    # `needs_review` record whose abstract contaminates Phase 3.
    conflicting_independent_evidence = author_match is False and year_match is False
    title_identity = title_match is True or contaminated_title
    corroborated_approximate = (score >= REVIEW_TITLE_THRESHOLD
                               and (author_match is True or year_match is True))

    from .metadata_repairs import doi_conflict, arxiv_identifier
    submitted_arxiv=arxiv_identifier(paper.raw) if not submitted_doi else None
    resolved_arxiv=arxiv_identifier(metadata.landing_page_url or '')
    if (metadata.doi or '').lower().startswith('10.48550/arxiv.'):
        resolved_arxiv=metadata.doi.lower().split('arxiv.',1)[1]
    if submitted_arxiv and resolved_arxiv and submitted_arxiv!=resolved_arxiv:
        status="metadata_mismatch"
        notes.append("Submitted arXiv identifier differs from resolved identifier.")
    elif submitted_arxiv and not resolved_arxiv and title_identity and author_match is not False:
        status="needs_review"
        notes.append("Likely publication match; submitted preprint identifier was not independently corroborated.")
    elif doi_conflict(submitted_doi, normalise_doi(metadata.doi)) and (
            (title_identity and author_match is not False)
            or (score >= REVIEW_TITLE_THRESHOLD and author_match is True and year_match is True)):
        # A corroborated approximate title match (e.g. an omitted subtitle)
        # still cannot verify a different submitted identifier.
        status = "metadata_mismatch"
        notes.append(f"Submitted DOI differs from the likely intended publication DOI: {submitted_doi} vs {metadata.doi}. Review citation/version; identity is not confirmed for the submitted identifier.")
    elif doi_match and title_match is False and not contaminated_title:
        # Exact DOI is a strong identifier, but conflicting bibliographic
        # fields require human review, not an automated identity assertion.
        status = "metadata_mismatch"
    elif conflicting_independent_evidence and not doi_match:
        status = "not_found"
        notes.append("Search candidate rejected: both authors and year conflict; no identity was established.")
    elif title_match is True and year_match is not False and author_match is not False:
        status = "verified"
    elif title_identity and (year_match is False or author_match is False):
        # Good title but conflicting version or author list: unresolved.
        status = "needs_review"
    elif contaminated_title and author_match is True:
        status = "needs_review"
    elif corroborated_approximate:
        status = "needs_review"
    elif doi_match and title_match is None:
        status = "needs_review"
    else:
        status = "not_found" if metadata.provider != "crossref" else "metadata_mismatch"
        notes.append("The returned search candidate is not reliable enough to confirm this citation.")

    # Only accepted identities may supply external abstracts to the semantic
    # scorer. Retain conflicting search metadata for audit *only* when an
    # exact DOI points to a mismatched bibliographic record.
    expose_metadata = status in {"verified", "needs_review", "metadata_mismatch"}
    return PaperVerification(
        **base, status=status,
        provider=metadata.provider if expose_metadata else None,
        verified_title=metadata.title if expose_metadata else None,
        verified_authors=metadata.authors if expose_metadata else [],
        verified_year=metadata.year if expose_metadata else None,
        verified_doi=metadata.doi if expose_metadata else None,
        verified_url=metadata.landing_page_url if expose_metadata else None,
        title_similarity=round(score, 4), title_match=title_match,
        year_match=year_match, author_match=author_match, notes=notes,
        verified_abstract=(metadata.abstract if status in {"verified", "needs_review"} else None),
    )


def verify_papers(papers: List[PaperReference], resolver: Optional[AcademicPaperResolver] = None) -> List[PaperVerification]:
    """Verify academic metadata per reference; isolate request failures."""
    enrich = resolver is None
    resolver = resolver or AcademicPaperResolver()
    results = []
    for paper in papers:
        from urllib.parse import urlsplit
        hosts=set()
        for u in paper.urls:
            if not isinstance(u,str) or not u.startswith(('https://','http://')):continue
            try:hosts.add((urlsplit(u).hostname or '').lower().removeprefix('www.'))
            except ValueError:continue
        # Explicit, known technical-source hosts only. A paper with a DOI is
        # still eligible for academic verification even if it links to code.
        technical=bool(re.search(r'\b(?:dataset|documentation|docs|software|source code|repository|kaggle|geeksforgeeks|online)\b',paper.raw,re.I))
        academic=bool(re.search(r'\b(?:arxiv|journal|conference|proceedings|proc\.|transactions|preprint)\b',paper.raw,re.I))
        if not paper.doi and technical and not academic and hosts and hosts <= {'github.com','kaggle.com','geeksforgeeks.org','docs.ultralytics.com'}:
            results.append(PaperVerification(submitted_title=paper.title,submitted_authors=paper.authors,
                submitted_year=paper.year,submitted_doi=None,status='non_academic_source',
                notes=['Technical resource or dataset: academic publication identity lookup not applicable. Source quality still requires contextual review.']))
            continue
        if not paper.title and not paper.doi:
            results.append(PaperVerification(
                submitted_title=paper.title, submitted_authors=paper.authors,
                submitted_year=paper.year, submitted_doi=normalise_doi(paper.doi),
                status="insufficient_metadata", notes=["Neither a usable title nor DOI was extracted."],
            ))
            continue
        try:
            metadata=resolver.resolve(paper)
            result=_build_result(paper,metadata)
            # Metadata recovery cannot turn an unresolved citation into verified.
            if enrich and result.status=='verified' and metadata and not result.verified_abstract and callable(getattr(resolver,'enrich_abstract',None)):
                abstract=resolver.enrich_abstract(metadata)
                if abstract:
                    result.verified_abstract=abstract
                    result.notes.append('Abstract enriched from OpenAlex using the same DOI and corroborating metadata.')
                else:result.notes.append('No identity-corroborated abstract available from enrichment.')
            results.append(result)
        except RequestException as exc:
            results.append(PaperVerification(
                submitted_title=paper.title, submitted_authors=paper.authors,
                submitted_year=paper.year, submitted_doi=normalise_doi(paper.doi),
                status="lookup_error", notes=[f"Academic metadata lookup failed: {exc.__class__.__name__}."],
            ))
    return results
