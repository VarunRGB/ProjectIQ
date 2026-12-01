"""Reading a student's document and its reference papers.

PDF files go through Research Integrity Analyzer's extractor (sections, pages,
reference list). .docx, .txt and .md have no pages, so paragraph numbers are used
as locations, and a "References" or "Bibliography" heading starts the reference list.
"""
import logging
import re
from pathlib import Path
from typing import Dict, List, Optional

from .ria.evidence_analyzer import Passage, ReferenceCorpus
from .ria.pdf_extractor import Document, Page, Section, Sentence, extract_document
from .ria.preprocessing import split_sentences
from .def_text import unique_source_id
from projectiq_research.section_detector import REFERENCES_ALIASES  # read-only: same headings as the research agent

logger = logging.getLogger(__name__)

DOCUMENT_SUFFIXES = {".pdf", ".docx", ".txt", ".md"}


def is_references_heading(line: str) -> bool:
    """True for a References / Bibliography heading ("6. References", "VII. REFERENCES:").

    Uses the research agent's list of heading names, so both agents agree on where
    the reference list starts. The research agent's code is not changed."""
    text = re.sub(r"^\s*(?:\d+(?:\.\d+)*|[ivxlcdm]+)[.)]?\s+", "", line.strip(), flags=re.IGNORECASE)
    text = re.sub(r"[^a-z ]", " ", text.lower())
    return " ".join(text.split()) in REFERENCES_ALIASES


def _text_document(text: str, name: str) -> Document:
    """A Document for .docx/.txt/.md, which have no pages. Paragraph numbers stand in
    for page numbers so every quote still has a location."""
    paragraphs = [p.strip() for p in re.split(r"\n\s*\n|\r\n\s*\r\n", text) if p.strip()]
    sentences: List[Sentence] = []
    section = "Body"
    for para_no, para in enumerate(paragraphs, start=1):
        # A heading may be on its own line without blank paragraphs around it.
        pending=[]
        for line in para.splitlines():
            if is_references_heading(line):
                for sent in split_sentences(" ".join(" ".join(pending).split())):
                    sentences.append(Sentence(len(sentences),sent,section,para_no,section))
                pending=[];section="References"
            else:pending.append(line)
        for sent in split_sentences(" ".join(" ".join(pending).split())):
            sentences.append(Sentence(len(sentences), sent, section, para_no, section))
    return Document(source=name, title=paragraphs[0][:120] if paragraphs else name,
                    pages=[Page(1, text)], sections=[Section("Body", "", 1, text)],
                    sentences=sentences)


def load_document(path: Path) -> Document:
    path = Path(path)
    if path.suffix.lower() == ".pdf":
        return extract_document(path, name=path.name)
    if path.suffix.lower() == ".docx":
        import docx  # python-docx

        text = "\n\n".join(p.text for p in docx.Document(str(path)).paragraphs)
    else:
        text = path.read_text(encoding="utf-8", errors="replace")
    return _text_document(text, path.name)


def location_label(doc: Document, sentence: Sentence) -> str:
    unit = "p." if doc.source.lower().endswith(".pdf") else "para "
    return f"{unit}{sentence.page}"


def load_folder(folder: Optional[Path], *, audit=None) -> Dict[str, Document]:
    """Load all supported supplied documents; preserve distinct source identities."""
    docs: Dict[str, Document] = {}
    if not folder or not Path(folder).is_dir():
        return docs
    for entry in sorted(Path(folder).iterdir()):
        if entry.is_symlink():
            if audit is not None:audit.append('SYMLINK_SKIPPED')
            continue
        files = [entry] if entry.is_file() else sorted(p for p in entry.rglob("*") if p.is_file())
        files = [f for f in files if f.suffix.lower() in DOCUMENT_SUFFIXES]
        for f in files:
            if f.is_symlink() or (not entry.is_file() and any((entry/p).is_symlink() for p in f.relative_to(entry).parents if p != Path('.'))):
                if audit is not None:audit.append('SYMLINK_SKIPPED')
                continue
            preferred=entry.stem if entry.is_file() else entry.name if len(files)==1 else entry.name+'/'+f.relative_to(entry).as_posix()
            sid=unique_source_id(preferred,docs)
            try:
                doc=load_document(f)
                if not any(s.text.strip() for s in source_sentences(doc)):
                    if audit is not None:audit.append('NO_COMPARABLE_TEXT')
                    continue
                docs[sid]=doc
            except Exception as exc:  # one unreadable file must not stop the check
                if audit is not None:audit.append('UNREADABLE_DOCUMENT')
                logger.error("Could not read supplied reference: %s", type(exc).__name__)
    return docs


def source_sentences(doc: Document) -> List[Sentence]:
    """Sentences of a source document that can be copied from. Unlike the student's
    document, a source's title page and abstract count too; only its own reference
    list is left out."""
    return [s for s in doc.sentences if s.section != "References"]


def build_corpus(sources: Dict[str, Document]) -> ReferenceCorpus:
    """All copyable sentences of the reference documents, in the form overlap_analyzer reads."""
    sentences = []
    for name, doc in sources.items():
        for s in source_sentences(doc):
            sentences.append(Passage(f"{name}#s{s.index}", name, None, s.section, s.page, s.text))
    # overlap_analyzer only needs sentence-level passages; reuse them as passages too.
    return ReferenceCorpus(passages=list(sentences), file_to_ref={n: None for n in sources},
                           titles={n: d.title for n, d in sources.items()}, sentences=sentences)
