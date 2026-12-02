"""Explicit local NLI and optional synthetic-only paid model transport."""
from __future__ import annotations
import hashlib,json,os,re,gc
from pathlib import Path
from time import monotonic
from projectiq_core.judge_v2_j1_4.evidence import SYSTEM, canonical, validate
from .evidence import nli_pairs,high
NLI_REPO='cross-encoder/nli-deberta-v3-small'
NLI_REV='fa2804872c3b4bd748f38c0185cc85775361e735'
API_MODEL='gpt-4.1-2025-04-14'
NLI_FILES=('config.json','model.safetensors','tokenizer.json','tokenizer_config.json','spm.model','special_tokens_map.json','added_tokens.json')


def file_hash(p):
    h=hashlib.sha256()
    with p.open('rb') as f:
        for b in iter(lambda:f.read(1024*1024),b''):h.update(b)
    return h.hexdigest()


def download_nli(dest):
    from huggingface_hub import snapshot_download
    dest=Path(dest).resolve();dest.mkdir(parents=True,exist_ok=False)
    snapshot_download(repo_id=NLI_REPO,revision=NLI_REV,local_dir=str(dest),allow_patterns=list(NLI_FILES))
    hashes={n:file_hash(dest/n) for n in NLI_FILES}
    (dest/'j15_model_identity.json').write_text(json.dumps({'repo':NLI_REPO,'revision':NLI_REV,'files':hashes},indent=2),encoding='utf-8')
    return hashes


def verify_nli_dir(dest):
    dest=Path(dest).resolve();ident=json.loads((dest/'j15_model_identity.json').read_text(encoding='utf-8-sig'))
    if ident.get('repo')!=NLI_REPO or ident.get('revision')!=NLI_REV or set(ident.get('files',{}))!=set(NLI_FILES):raise ValueError('NLI_IDENTITY_MISMATCH')
    for n in NLI_FILES:
        if not (dest/n).is_file() or file_hash(dest/n)!=ident['files'][n]:raise ValueError('NLI_FILE_CHANGED: '+n)
    return ident


class LocalNLI:
    def __init__(self,dest):
        self.identity=verify_nli_dir(dest)
        import torch,transformers
        self.identity['torch_version']=torch.__version__;self.identity['transformers_version']=transformers.__version__
        from transformers import AutoTokenizer,AutoModelForSequenceClassification
        self.torch=torch;self.tokenizer=AutoTokenizer.from_pretrained(str(dest),local_files_only=True,trust_remote_code=False)
        self.model=AutoModelForSequenceClassification.from_pretrained(str(dest),local_files_only=True,trust_remote_code=False,use_safetensors=True).to('cpu').eval()
        self.labels={int(k):str(v).lower() for k,v in self.model.config.id2label.items()}
        if set(self.labels.values())!={'contradiction','entailment','neutral'} or len(self.labels)!=3:raise ValueError('NLI_LABEL_MAPPING_INVALID')
    def score(self,pairs):
        results=[]
        for i in range(0,len(pairs),8):
            batch=pairs[i:i+8];tok=self.tokenizer([p for p,h in batch],[h for p,h in batch],padding=True,truncation=False,return_tensors='pt')
            if tok['input_ids'].shape[1]>512:raise ValueError('NLI_INPUT_TOO_LONG_NO_TRUNCATION')
            with self.torch.inference_mode():
                logits=self.model(**tok).logits.softmax(-1).cpu().tolist()
            for row in logits:
                s={self.labels[j]:float(v) for j,v in enumerate(row)};high(s);results.append(s)
            if len(pairs)>8 and (len(results)%32==0 or len(results)==len(pairs)):print(f'  NLI {len(results)}/{len(pairs)} pairs',flush=True)
        if len(results)!=len(pairs):raise ValueError('NLI_RESPONSE_COUNT_MISMATCH')
        return results
    def close(self):
        del self.model,self.tokenizer;gc.collect()

# Tiny preflight is a label-mapping/functional sanity check only, not calibration
# for this domain. Thresholds are fixed before seeing live J1.5 scores.
SANITY=(('The device is red.','The device is red.','entailment'),('The device is red.','The device is not red.','contradiction'),('The device is red.','The device costs five dollars.','neutral'),('A bus arrived at noon.','A bus arrived at noon.','entailment'),('The door is locked.','The door is unlocked.','contradiction'),('The door is locked.','The door is painted blue.','neutral'))

def sanity(nli):
    scores=nli.score([(p,h) for p,h,_ in SANITY]);rows=[{'premise':p,'hypothesis':h,'expected':e,'scores':s,'matched':max(s,key=s.get)==e} for (p,h,e),s in zip(SANITY,scores)]
    return {'rows':rows,'matched':sum(r['matched'] for r in rows),'total':len(rows),'pass':all(r['matched'] for r in rows)}


def score_packet(nli,packet,h):
    rows=nli_pairs(packet,h);t=monotonic();scores=nli.score([(p,hyp) for _,_,_,p,hyp in rows])
    if len(scores)!=len(rows):raise ValueError('NLI_RESPONSE_COUNT_MISMATCH')
    return {(d,s,k):v for (d,s,k,_,_),v in zip(rows,scores)},round(monotonic()-t,3)


def api_schema(h):
    fields={}
    for d,q in h['request']['questions'].items():
        fields[d]={'type':'object','properties':{'status':{'type':'string','enum':['PRESENT','EXPLICIT_GAP','CONFLICT','NOT_FOUND','UNASSESSABLE']},'spans':{'type':'array','items':{'type':'string','enum':q['candidate_spans']}}},'required':['status','spans'],'additionalProperties':False}
    return {'type':'object','properties':fields,'required':list(fields),'additionalProperties':False}


def api_infer(packet,h,*,vectors,model,authorized=False):
    # Transport is called only with locally regenerated known synthetic packets
    # by the campaign runner. No arbitrary file/report or URL arguments.
    if not authorized or model!=API_MODEL:raise ValueError('EXPLICIT_SYNTHETIC_API_OPT_IN_AND_PIN_REQUIRED')
    key=os.environ.get('OPENAI_API_KEY','').strip()
    if not key:raise ValueError('OPENAI_API_KEY_NOT_SET')
    import requests
    t=monotonic();raw=None
    body={'model':model,'messages':[{'role':'system','content':SYSTEM},{'role':'user','content':canonical(h['request']).decode('utf-8')}],'temperature':0,'max_completion_tokens':500,'store':False,'response_format':{'type':'json_schema','json_schema':{'name':'factual_findings','strict':True,'schema':api_schema(h)}}}
    # Exact OpenAI HTTPS endpoint, no arbitrary redirects/proxies. No automatic
    # retries. Never save API key, headers or remote error response bodies.
    try:
        with requests.Session() as session:
            session.trust_env=False
            resp=session.post('https://api.openai.com/v1/chat/completions',headers={'Authorization':'Bearer '+key,'Content-Type':'application/json'},json=body,timeout=(10,120),allow_redirects=False)
            if resp.status_code!=200:raise ValueError('API_HTTP_'+str(resp.status_code))
            if len(resp.content)>1_000_000:raise ValueError('API_RESPONSE_TOO_LARGE')
            data=resp.json();choice=data['choices'][0]
            if data.get('model')!=model:raise ValueError('API_MODEL_IDENTITY_MISMATCH')
            if choice.get('finish_reason')!='stop' or choice['message'].get('refusal'):raise ValueError('API_INCOMPLETE_OR_REFUSED')
            raw=json.loads(choice['message']['content']);r=validate(packet,h,raw,vectors=vectors)
            r.update(model=model,provider='OpenAI',response_id=data.get('id'),usage=data.get('usage'),release_status='NOT_APPLICABLE_REMOTE',raw_response=raw,elapsed_seconds=round(monotonic()-t,3));return r
    except Exception as exc:
        return {'status':'REJECTED_OR_MODEL_ERROR','error_type':type(exc).__name__,'error_code':str(exc) if isinstance(exc,ValueError) and str(exc).startswith(('API_HTTP_','API_MODEL_','API_INCOMPLETE_','API_RESPONSE_')) else 'API_REQUEST_OR_VALIDATION_FAILED','raw_response':raw,'model':model,'provider':'OpenAI','elapsed_seconds':round(monotonic()-t,3),'grade':None}
