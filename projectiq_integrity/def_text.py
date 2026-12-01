"""Consistent balanced-quotation masking across sentence boundaries.
Unmatched quotes do not erase the rest of a document. The original evidence is retained.
"""
from __future__ import annotations
import re
from itertools import groupby

# Bound each quoted span. Do not bridge unrelated sections or unmatched quotes.
_QUOTED=re.compile(r'"[^"“”]{3,8192}"|“[^"“”]{3,8192}”')


def mask_quoted_sentences(rows):
    """Rows are (unique sentence index, section, citation-stripped text)."""
    result={}
    for _, group in groupby(rows,key=lambda row:row[1]):
        group=list(group);parts=[row[2] for row in group];whole='\n'.join(parts)
        spans=iter(m.span() for m in _QUOTED.finditer(whole));span=next(spans,None);offset=0
        for (index,_,text) in group:
            end=offset+len(text);cursor=offset;out=[];had=False
            while span is not None and span[1]<=offset:span=next(spans,None)
            while span is not None and span[0]<end:
                left=max(cursor,span[0]);right=min(end,span[1]);out.append(whole[cursor:left]);out.append(' ');had=True;cursor=max(cursor,right)
                if span[1]<=end:span=next(spans,None)
                else:break
            out.append(whole[cursor:end]);result[index]=(' '.join(''.join(out).split()),had);offset=end+1
    return result


def unique_source_id(preferred,existing):
    candidate=preferred;i=2
    while candidate in existing:
        candidate=f'{preferred} ({i})';i+=1
    return candidate
