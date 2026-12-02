"""Keep parent evidence intact; remove only exact report heading spans.
Compare identical questions and status contract, with stable source IDs.
"""
from copy import deepcopy
from typing import Literal, Union
from pydantic import Field, create_model
from projectiq_core.judge_v2_j1_2.evidence import (Strict, SYSTEM, VALID, canonical, digest, verify_packet, validate_findings)

VERSION='J1.3'

def cleaned(packet):
    verify_packet(packet)
    request=deepcopy(packet['request']); removed=[]
    for alias,source in request['sources'].items():
        # Only the first span, exactly equal to the source label, of a report
        # excerpt. Never remove a substantive sentence by guessing from length.
        spans=source['spans'];first=min(spans,key=lambda sid:packet['span_map'][sid]['excerpt_start'],default=None)
        if (source['kind']=='REPORT_EXCERPT' and first is not None and
            spans[first].strip()==source['label'].strip() and
            packet['span_map'][first]['excerpt_start']==0):
            removed.append(first);del spans[first]
    # Empty sources remain as metadata, not selectable evidence.
    ids=sorted((sid for source in request['sources'].values() for sid in source['spans']),key=lambda sid:int(sid[1:]))
    if not ids:raise ValueError('NO_SELECTABLE_SPANS')
    return request,ids,removed

def call_spec(packet, strategy, dimension=None):
    if strategy not in ('batch','single'):raise ValueError('UNKNOWN_STRATEGY')
    request,ids,removed=cleaned(packet)
    ds=[d['id'] for d in packet['dimensions']]
    if strategy=='single':
        if dimension not in ds:raise ValueError('UNKNOWN_DIMENSION')
        ds=[dimension]
        request['criterion']['questions']=[d for d in request['criterion']['questions'] if d['id']==dimension]
    elif dimension is not None:raise ValueError('UNEXPECTED_DIMENSION')
    span=Literal[tuple(ids)]
    positive=create_model('Cited',__base__=Strict,status=(Literal['SUPPORTED','PARTIALLY_SUPPORTED','EXPLICIT_GAP'],...),spans=(list[span],Field(min_length=1,max_length=4)))
    conflict=create_model('Conflict',__base__=Strict,status=(Literal['CONTRADICTED'],...),spans=(list[span],Field(min_length=2,max_length=4)))
    empty=create_model('Empty',__base__=Strict,status=(Literal['NOT_FOUND','UNASSESSABLE'],...),spans=(list[span],Field(max_length=0)))
    schema=create_model('ExtractiveFindings',__base__=Strict,**{d:(Union[positive,conflict,empty],...) for d in ds})
    return request,schema,removed

def validate_calls(packet,strategy,responses):
    ds=[d['id'] for d in packet['dimensions']]
    expected=[None] if strategy=='batch' else ds if strategy=='single' else []
    if not expected or len(responses)!=len(expected):raise ValueError('CALL_COVERAGE_MISMATCH')
    merged={}
    for dim,raw in zip(expected,responses):
        _,schema,_=call_spec(packet,strategy,dim)
        value=schema.model_validate(raw).model_dump(mode='json')
        if set(merged)&set(value):raise ValueError('DUPLICATE_DIMENSION')
        merged.update(value)
    # Parent validator reconstructs quotes and checks exact offsets, duplicates,
    # and its narrow explicit-user-gap guard. Never relax the parent contract.
    result=validate_findings(packet,merged)
    return result
