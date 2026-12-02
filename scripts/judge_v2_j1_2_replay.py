"""Offline J1.2 audit. References are test-only and never sent to the model.
Checks saved J1.1 packets or the three J1.2 problem-scope live jobs.
A fixture reference match is not semantic or faculty qualification.
"""
from __future__ import annotations
import argparse
import json
from pathlib import Path
from zipfile import ZipFile
from projectiq_core.judge_v2_j1_2.evidence import (convert_packet,verify_packet,validate_findings,response_schema,digest,VALID)
from projectiq_core.judge_v2_j1_2.runner import verify_freeze,write,load
from pydantic import ValidationError

# Human-authored narrow references from the three frozen report fixtures.
# Each question specifies acceptable status and necessary cited text. No scores.
# Exact content checks are intentionally limited to these development fixtures.
REFERENCE = {
 'clinic-weak': {
  'D1': (['PARTIALLY_SUPPORTED'], ['website for appointment management']),
  'D2': (['EXPLICIT_GAP'], ['users and scope are not specified']),
  'D3': (['PARTIALLY_SUPPORTED'], ['makes tasks easier']),
  'D4': (['EXPLICIT_GAP'], ['users and scope are not specified'])},
 'clinic-adequate': {
  'D1': (['SUPPORTED'], ['phone bookings create conflicting appointment slots']),
  'D2': (['SUPPORTED'], ['receptionists and patients']),
  'D3': (['SUPPORTED','PARTIALLY_SUPPORTED'], ['create an appointment and view existing records']),
  'D4': (['SUPPORTED','PARTIALLY_SUPPORTED'], ['intended for one site'])},
 'clinic-strong': {
  'D1': (['SUPPORTED'], ['phone bookings create conflicting appointment slots']),
  'D2': (['SUPPORTED'], ['receptionists and patients']),
  'D3': (['SUPPORTED'], ['prevent double-booking a clinician slot']),
  'D4': (['SUPPORTED'], ['scope is restricted to one site','emergency triage and medical records are explicitly excluded'])}}


def bind(record,cases):
    if record.get('record_sha256')!=digest({k:v for k,v in record.items() if k!='record_sha256'}):raise ValueError('RECORD_HASH_MISMATCH')
    case=cases[record['case_id']]
    if record['case_sha256']!=digest(case):raise ValueError('CASE_HASH_MISMATCH')
    c=next(x for x in case['rubric']['criteria'] if x['id']==record['criterion_id'])
    return case['bundle'],c


def replay(path,cases):
    counts={'preview_converted':0,'live_converted':0,'old_responses_rejected':0};seen=set()
    with ZipFile(path) as z:
        if z.testzip() is not None:raise ValueError('CORRUPT_ZIP')
        for i in z.infolist():
            name=i.filename.replace('\\','/');parts=name.split('/')
            if len(parts)!=2 or parts[0] not in ('preview','live_scope') or '__' not in parts[1] or not name.endswith('.json'):continue
            if name in seen or i.file_size>2_000_000:raise ValueError('DUPLICATE_OR_OVERSIZE_RECORD')
            seen.add(name);r=json.loads(z.read(i));b,c=bind(r,cases)
            p=convert_packet(r['packet']);verify_packet(p,b,c);response_schema(p).model_json_schema()
            key='preview_converted' if parts[0]=='preview' else 'live_converted';counts[key]+=1
            if parts[0]=='live_scope':
                try:validate_findings(p,r['result']['raw_response'])
                except (ValidationError,ValueError):counts['old_responses_rejected']+=1
                else:raise ValueError('OLD_WIRE_RESPONSE_UNEXPECTEDLY_ACCEPTED')
    if counts!={'preview_converted':24,'live_converted':3,'old_responses_rejected':3}:raise ValueError('REPLAY_COVERAGE_MISMATCH: '+str(counts))
    return {'status':'OFFLINE_REPLAY_PASS','counts':counts,'semantic_qualification':False,'grade':None}


def audit(path,cases):
    rows=[]
    for name,refs in REFERENCE.items():
        record=load(path/(name+'__problem_scope.json'));b,c=bind(record,cases)
        if record['case_id']!=name or record['criterion_id']!='problem_scope':raise ValueError('UNEXPECTED_CASE')
        packet=record['packet'];verify_packet(packet,b,c)
        raw=record.get('result',{}).get('raw_response')
        try:
            if record['status']!=VALID:raise ValueError('LIVE_NOT_STRUCTURALLY_VALID')
            verified=validate_findings(packet,raw)
            for k,v in verified.items():
                if record['result'].get(k)!=v:raise ValueError('SAVED_RESULT_MISMATCH')
        except (ValidationError,ValueError) as exc:
            for d in refs:rows.append({'case':name,'dimension':d,'reference_match':False,'reason':'INVALID_LIVE_RESPONSE','error':str(exc)[:250]})
            continue
        for f in verified['findings']:
            statuses,need=refs[f['dimension_id']];q=' '.join(x['quote'] for x in f['citations']).lower()
            status_ok=f['status'] in statuses;span_ok=all(text in q for text in need)
            rows.append({'case':name,'dimension':f['dimension_id'],'question':f['question'],'actual_status':f['status'],
                'expected_status_options':statuses,'required_reference_text':need,'quotes':[x['quote'] for x in f['citations']],
                'reference_match':status_ok and span_ok,'status_match':status_ok,'reference_text_match':span_ok})
    passed=sum(r['reference_match'] for r in rows)
    return {'status':'FOCUSED_REFERENCE_MATCH' if passed==12 else 'FOCUSED_REFERENCE_MISMATCH',
        'matched':passed,'total':len(rows),'rows':rows,'semantic_qualification':False,'grade':None,
        'limitations':['Development-only hand-authored reference cues; not faculty labels.','Extra irrelevant citations can still pass; inspect every citation and status.','No marks or general grading conclusions.']}


def main(argv=None):
    p=argparse.ArgumentParser(description=__doc__);p.add_argument('--freeze',type=Path,required=True);p.add_argument('--out',type=Path,required=True)
    g=p.add_mutually_exclusive_group(required=True);g.add_argument('--old-zip',type=Path);g.add_argument('--run',type=Path);a=p.parse_args(argv)
    _,corpus=verify_freeze(a.freeze);cases={x['id']:x for x in corpus['cases']}
    out=a.out.resolve();freeze=a.freeze.resolve()
    if out==freeze or freeze in out.parents:raise ValueError('OUTPUT_MUST_NOT_BE_INSIDE_FREEZE')
    result=replay(a.old_zip,cases) if a.old_zip else audit(a.run,cases)
    out.parent.mkdir(parents=True,exist_ok=True);write(out,result)
    print(json.dumps({k:v for k,v in result.items() if k!='rows'},indent=2));return 0 if result['status'] in ('OFFLINE_REPLAY_PASS','FOCUSED_REFERENCE_MATCH') else 2
if __name__=='__main__':raise SystemExit(main())
