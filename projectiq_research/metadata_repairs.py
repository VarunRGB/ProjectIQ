"""Conservative bibliographic normalization; raw submitted references are retained."""
from __future__ import annotations
import re
import unicodedata
from urllib.parse import urlsplit


def _words(value):
    value=unicodedata.normalize('NFKD',value.casefold())
    return re.findall(r'[^\W\d_]+', ''.join(c for c in value if not unicodedata.combining(c)))


def surnames(value):
    if not value:return set()
    value=re.sub(r'\bet\s+al\.?\b\.?','',value,flags=re.I)
    value=re.sub(r'\b(?:jr|sr|ii|iii|iv)\.?\s*$', '',value,flags=re.I)
    names=set()
    for group in re.split(r'\s+(?:and|&)\s+|;',value,flags=re.I):
        parts=[p.strip() for p in group.split(',') if p.strip()]
        # Surname-first: a one-word surname followed by initials/given names.
        # Ambiguous comma-separated single surnames remain independent names.
        i=0
        while i<len(parts):
            w=_words(parts[i]); nxt=_words(parts[i+1]) if i+1<len(parts) else []
            if len(w)==1 and len(w[0])>=2 and nxt and (all(len(x)==1 for x in nxt) or (len(parts)==2 and len(nxt)==1 and len(nxt[0])>=2)):
                names.add(w[0]);i+=2;continue
            if w and len(w[-1])>=2:names.add(w[-1])
            i+=1
    return names


def author_match(submitted, verified):
    a=surnames(submitted);b=set().union(*(surnames(n) for n in verified or []))
    return bool(a&b) if a and b else None


_YEAR=re.compile(r'(?<![\w])((?:19|20)\d{2})(?:[a-rt-z](?![\w]))?(?![\w])',re.I)
_QUOTED=re.compile(r'[“"]([^”"]+)[”"]')
_ACCESS=re.compile(r'\b(?:accessed|retrieved|last accessed)\b',re.I)


def publication_year(cleaned):
    """Prefer explicit author-year or year outside a quoted title. No DOI/URL years."""
    cleaned=re.sub(r'\b(?:https?://|www\.)[^\s]+',' ',cleaned,flags=re.I)
    cleaned=re.sub(r'\b10\.\d{4,9}/[^\s]+',' ',cleaned)
    cleaned=re.sub(r'\barxiv\s*:\s*\d{4}\.\d{4,5}(?:v\d+)?',' ',cleaned,flags=re.I)
    cleaned=_ACCESS.split(cleaned,maxsplit=1)[0]
    quoted=_QUOTED.search(cleaned)
    if quoted:
        before=cleaned[:quoted.start()];after=cleaned[quoted.end():]
        paren=re.search(r'\(\s*((?:19|20)\d{2})[a-z]?\s*\)',before,re.I)
        if paren:return int(paren.group(1))
        matches=list(_YEAR.finditer(after))
        if matches:return int(matches[-1].group(1))
        return None
    paren=re.search(r'\(\s*((?:19|20)\d{2})[a-z]?\s*\)',cleaned,re.I)
    if paren:return int(paren.group(1))
    matches=list(_YEAR.finditer(cleaned))
    # Ambiguous unquoted references with multiple distinct years: use an
    # explicit trailing publication-style year, otherwise preserve uncertainty.
    if not matches:return None
    years={m.group(1) for m in matches}
    if len(years)==1:return int(matches[0].group(1))
    last=matches[-1]
    if re.match(r'\s*(?:[.,;)]|$)',cleaned[last.end():]) and re.search(r'[,.(]\s*$',cleaned[:last.start()]):return int(last.group(1))
    return None


def arxiv_identifier(raw):
    hits=set(re.findall(r'\barxiv\s*:\s*(\d{4}\.\d{4,5})(?:v\d+)?\b',raw,re.I))
    hits.update(re.findall(r'https?://(?:www\.)?arxiv\.org/(?:abs|pdf)/(\d{4}\.\d{4,5})(?:v\d+)?(?:\.pdf)?\b',raw,re.I))
    return next(iter(hits)) if len(hits)==1 else None


def deduplicate_urls(urls, reconstructed, raw):
    """Drop a truncated URL only with exact raw continuation + an observed full URL.

    The longer URL may come from text reconstruction OR a PDF link annotation
    supplied by the caller. Never manufacture a longer URL here. Preserve a
    short URL separately present elsewhere in the raw entry.
    """
    lines=raw.splitlines()
    observed=set(urls) | set(reconstructed)
    endings={}
    occurrences={}
    def clean(value):
        value=value.rstrip('.,;:!?\"\'`')
        return 'https://'+value if value.lower().startswith('www.') else value
    for i,line in enumerate(lines):
        for m in re.finditer(r'(?i)(?:https?://|www\.)[^\s<>\[\]{}]+',line):
            value=clean(m.group(0))
            occurrences[value]=occurrences.get(value,0)+1
            if m.end()!=len(line.rstrip()) or i+1>=len(lines):continue
            following=lines[i+1].strip().split()
            if not following or following[0].lower().startswith(('http','www.')):continue
            fragment=following[0].rstrip('.,;:!?\"\'`')
            if not fragment or not re.fullmatch(r'[A-Za-z0-9_~%./?=&+#:@-]+',fragment):continue
            joined=value+fragment
            if joined!=value and joined in observed and joined in urls:
                endings.setdefault(value,set()).add(joined)
    return list(dict.fromkeys(value for value in urls
        if not (occurrences.get(value)==1 and len(endings.get(value,set()))==1)))


def doi_conflict(submitted,resolved):
    if not submitted or not resolved:return False
    return submitted.casefold()!=resolved.casefold()
