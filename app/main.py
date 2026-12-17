import os, sqlite3, json, hashlib, hmac, secrets, time, re, io
from pathlib import Path
from contextlib import contextmanager
from typing import Literal
from fastapi import FastAPI, HTTPException, Depends, Header
from fastapi.responses import HTMLResponse
from pydantic import BaseModel, Field, ConfigDict
from pypdf import PdfReader
import base64
from .ml import train

ROOT=Path(__file__).parent
app=FastAPI(title='AISX InsureIQ',version='1.0.0')
ROLES=('admin','analyst','reviewer','viewer')
SCHEMA='''CREATE TABLE IF NOT EXISTS cases(id TEXT PRIMARY KEY,org TEXT,kind TEXT,reference TEXT,summary TEXT,exposure TEXT,status TEXT,created REAL);
CREATE TABLE IF NOT EXISTS docs(id TEXT PRIMARY KEY,org TEXT,case_id TEXT,title TEXT,body TEXT,approved INTEGER, creator TEXT);
CREATE TABLE IF NOT EXISTS runs(id TEXT PRIMARY KEY,org TEXT,case_id TEXT,body TEXT,route TEXT,created REAL);
CREATE TABLE IF NOT EXISTS tasks(id TEXT PRIMARY KEY,org TEXT,case_id TEXT,run_id TEXT UNIQUE,action TEXT,created REAL);
CREATE UNIQUE INDEX IF NOT EXISTS one_task_per_case_action ON tasks(org,case_id,action);
CREATE TABLE IF NOT EXISTS task_details(task_id TEXT PRIMARY KEY,body TEXT);
CREATE TABLE IF NOT EXISTS reviews(id TEXT PRIMARY KEY,org TEXT,run_id TEXT UNIQUE,actor TEXT,disposition TEXT,note TEXT,created REAL);
CREATE TABLE IF NOT EXISTS models(id TEXT PRIMARY KEY,org TEXT,metrics TEXT,status TEXT,creator TEXT,created REAL);
CREATE TABLE IF NOT EXISTS evaluations(id TEXT PRIMARY KEY,org TEXT,run_id TEXT UNIQUE,expected TEXT,actual TEXT,reviewer TEXT,note TEXT);
CREATE TABLE IF NOT EXISTS values_log(id TEXT PRIMARY KEY,org TEXT,baseline INTEGER,actual INTEGER,volume INTEGER,cost_cents INTEGER,creator TEXT,verified_by TEXT);
CREATE TABLE IF NOT EXISTS audit(seq INTEGER PRIMARY KEY AUTOINCREMENT,org TEXT,actor TEXT,event TEXT,body TEXT,previous TEXT,digest TEXT);'''
@contextmanager
def db():
    p=Path(os.environ.get('INSUREIQ_DB','data/insureiq.sqlite'));p.parent.mkdir(parents=True,exist_ok=True)
    c=sqlite3.connect(p,timeout=15);c.row_factory=sqlite3.Row;c.execute('PRAGMA journal_mode=WAL');c.executescript(SCHEMA)
    try:
        with c: yield c
    finally:c.close()
def uid():return secrets.token_hex(12)
def audit(c,u,event,body):
    prev=c.execute('SELECT digest FROM audit WHERE org=? ORDER BY seq DESC LIMIT 1',(u['org'],)).fetchone();prev=prev[0] if prev else 'GENESIS'; payload=json.dumps(body,sort_keys=True,separators=(',',':')); digest=hashlib.sha256(json.dumps([u['org'],u['actor'],event,payload,prev],separators=(',',':')).encode()).hexdigest();c.execute('INSERT INTO audit(org,actor,event,body,previous,digest) VALUES(?,?,?,?,?,?)',(u['org'],u['actor'],event,payload,prev,digest))
def auth(authorization:str=Header(default='')):
    # JSON mapping token SHA256 -> identity. Raw tokens never persisted by app.
    if not authorization.startswith('Bearer '):raise HTTPException(401,'Bearer required')
    token=authorization[7:]; mapping=json.loads(os.environ.get('INSUREIQ_IDENTITIES','{}')); digest=hashlib.sha256(token.encode()).hexdigest()
    for key,user in mapping.items():
        if hmac.compare_digest(key,digest) and user.get('role') in ROLES and user.get('org') and user.get('actor'):return user
    raise HTTPException(401,'Invalid credential')
def allow(*roles):
    def check(u=Depends(auth)):
        if u['role'] not in roles:raise HTTPException(403,'Role not authorized')
        return u
    return check

def scoped(c,table,id,u):
    row=c.execute(f'SELECT * FROM {table} WHERE id=? AND org=?',(id,u['org'])).fetchone()
    if not row:raise HTTPException(404,'Not found')
    return row
class Strict(BaseModel):model_config=ConfigDict(extra='forbid')
class Case(Strict):
    kind:Literal['submission','claim'];reference:str=Field(min_length=1,max_length=100);summary:str=Field(min_length=1,max_length=3000);exposure:Literal['low','medium','high']='medium'
class Doc(Strict):
    title:str=Field(min_length=1,max_length=160);body:str=Field(default='',max_length=30000);pdf_base64:str=Field(default='',max_length=1400000);case_id:str|None=None
class Run(Strict):
    case_id:str;task:Literal['index_documents','create_intake_checklist','coverage_review','pricing_review','claim_review','fraud_review']; conflict:bool=False
class Review(Strict):
    disposition:Literal['acknowledge','request_information','refer_specialist'];note:str=Field(min_length=5,max_length=2000)
class Evaluation(Strict):
    expected_route:Literal['automate','review','escalate'];note:str=Field(min_length=5,max_length=2000)
class Value(Strict):
    baseline_minutes:int=Field(ge=0,le=100000);actual_minutes:int=Field(ge=0,le=100000);volume:int=Field(ge=0,le=10000000);hourly_cost_cents:int=Field(ge=0,le=1000000)
class Train(Strict):seed:int=Field(default=42,ge=0,le=100000)
class Query(Strict):query:str=Field(min_length=1,max_length=500)

def retrieve(c,u,q):
    words=set(re.findall(r'\w+',q.lower())); results=[]
    for d in c.execute('SELECT id,title,body FROM docs WHERE org=? AND approved=1 AND case_id IS NULL',(u['org'],)):
        score=len(words & set(re.findall(r'\w+',d['body'].lower())))
        if score:results.append({'id':d['id'],'title':d['title'],'excerpt':d['body'][:600],'match_terms':score})
    return sorted(results,key=lambda a:(-a['match_terms'],a['id']))[:5]
@app.get('/',response_class=HTMLResponse)
def home():return (ROOT/'dashboard.html').read_text()
@app.get('/health')
def health():return {'status':'ok','mode':'synthetic-only decision-support reference'}
@app.get('/ready')
def ready():
    with db() as c:c.execute('SELECT 1')
    return {'status':'ready'}
@app.post('/api/cases',status_code=201)
def create_case(x:Case,u=Depends(allow('admin','analyst'))):
    id=uid()
    with db() as c:
        c.execute('INSERT INTO cases VALUES(?,?,?,?,?,?,?,?)',(id,u['org'],x.kind,x.reference,x.summary,x.exposure,'open',time.time()));audit(c,u,'case.created',{'id':id})
    return {'id':id}
@app.get('/api/cases')
def cases(u=Depends(auth)):
    with db() as c:return [dict(r) for r in c.execute('SELECT '+('id,kind,reference,status,created' if u['role']=='viewer' else '*')+' FROM cases WHERE org=? ORDER BY created DESC LIMIT 500',(u['org'],))]
@app.post('/api/documents',status_code=201)
def document(x:Doc,u=Depends(allow('admin','analyst'))):
    body=x.body
    if x.pdf_base64:
        try:
            raw=base64.b64decode(x.pdf_base64,validate=True);pdf=PdfReader(io.BytesIO(raw));
            if len(pdf.pages)>20:raise ValueError('page limit')
            body='\n'.join(p.extract_text() or '' for p in pdf.pages)[:30000]
        except Exception:raise HTTPException(422,'Unreadable or oversized PDF')
    if not body.strip():raise HTTPException(422,'No extracted text; scanned PDF requires external OCR')
    id=uid()
    with db() as c:
        if x.case_id:scoped(c,'cases',x.case_id,u)
        c.execute('INSERT INTO docs VALUES(?,?,?,?,?,0,?)',(id,u['org'],x.case_id,x.title,body,u['actor']));audit(c,u,'document.ingested',{'id':id})
    fields={k:v.strip() for k,v in re.findall(r'(?im)^(reference|incident date|document type|description):\s*(.{1,300})$',body)}
    return {'id':id,'extracted_fields':fields,'approved':False}
@app.post('/api/documents/{id}/approve')
def approve_doc(id:str,u=Depends(allow('admin','reviewer'))):
    with db() as c:
        d=scoped(c,'docs',id,u)
        if d['case_id'] or d['creator']==u['actor']:raise HTTPException(409,'Independent guideline approval required; case documents excluded')
        c.execute('UPDATE docs SET approved=1 WHERE id=?',(id,));audit(c,u,'guideline.approved',{'id':id})
    return {'id':id,'approved':True}
@app.post('/api/retrieve')
def search(x:Query,u=Depends(auth)):
    with db() as c:r=retrieve(c,u,x.query)
    return {'evidence':r,'answer':'Review cited approved excerpts.' if r else 'Insufficient approved evidence.'}
@app.post('/api/workflows',status_code=201)
def workflow(x:Run,u=Depends(allow('admin','analyst'))):
    with db() as c:
        c.execute('BEGIN IMMEDIATE');case=scoped(c,'cases',x.case_id,u); docs=c.execute('SELECT id,title,body FROM docs WHERE org=? AND case_id=?',(u['org'],x.case_id)).fetchall(); evidence=retrieve(c,u,x.task+' '+x.task.replace('_',' ')+' administrative checklist');
        # Never score individual insurance risk or fraud; no adverse decision tools.
        complete=bool(docs) and bool(case['summary'].strip()); administrative=x.task in ('index_documents','create_intake_checklist'); reasons=[]
        if x.conflict or case['exposure']=='high' or not complete:route='escalate';reasons.append('Conflict, high exposure or incomplete evidence')
        elif administrative and case['exposure']=='low' and any(x.task in e['excerpt'].splitlines() for e in evidence):route='automate';reasons.append('Allowlisted administrative operation with approved guideline and case document')
        else:route='review';reasons.append('Qualified human review required')
        rid=uid();result={'task':x.task,'route':route,'reasons':reasons,'evidence':evidence,'document_ids':[d['id'] for d in docs],'evidence_complete':complete,'evidence_check_scope':'Presence of document and summary only, not factual accuracy','model_confidence':None,'agent_trace':['intake','document_inventory','approved_guideline_retrieval','rules','human_review_router'],'creator':u['actor'],'decision_boundary':'No coverage, pricing, eligibility, fraud finding or claim outcome determined.'}
        c.execute('INSERT INTO runs VALUES(?,?,?,?,?,?)',(rid,u['org'],x.case_id,json.dumps(result),route,time.time()))
        audit(c,u,'workflow.routed',{'id':rid,'route':route,'task':x.task})
        if route=='automate':
            prior=c.execute('SELECT t.id,d.body FROM tasks t JOIN task_details d ON d.task_id=t.id WHERE t.org=? AND t.case_id=? AND t.action=?',(u['org'],x.case_id,x.task)).fetchone()
            if prior:
                result['task_id']=prior['id'];result['task_details']=json.loads(prior['body']);result['reused_existing_task']=True;c.execute('UPDATE runs SET body=? WHERE id=?',(json.dumps(result),rid));audit(c,u,'administrative.task.reused',{'id':prior['id'],'run':rid});return {'id':rid,**result}
            # Internal checklist creation only; no external action. One action per run.
            tid=uid();c.execute('INSERT INTO tasks VALUES(?,?,?,?,?,?)',(tid,u['org'],x.case_id,rid,x.task,time.time()));details={'document_index':[{'id':d['id'],'title':d['title']} for d in docs]} if x.task=='index_documents' else {'checklist':[{'item':'Verify case reference','status':'pending'},{'item':'Verify document inventory','status':'pending'},{'item':'Confirm qualified reviewer assignment','status':'pending'}]};c.execute('INSERT INTO task_details VALUES(?,?)',(tid,json.dumps(details)));audit(c,u,'administrative.task.created',{'id':tid,'run':rid});result['task_id']=tid;result['task_details']=details;c.execute('UPDATE runs SET body=? WHERE id=?',(json.dumps(result),rid))
    return {'id':rid,**result}
@app.get('/api/tasks')
def tasks(u=Depends(allow('admin','analyst','reviewer'))):
    with db() as c:return [{**dict(r),'details':json.loads(r['details'])} for r in c.execute('SELECT t.*,d.body details FROM tasks t JOIN task_details d ON d.task_id=t.id WHERE t.org=? ORDER BY t.created DESC LIMIT 500',(u['org'],))]
@app.get('/api/workflows')
def workflows(u=Depends(auth)):
    with db() as c:return [{**dict(r),'body':({'task':json.loads(r['body'])['task']} if u['role']=='viewer' else json.loads(r['body']))} for r in c.execute('SELECT * FROM runs WHERE org=? ORDER BY created DESC LIMIT 500',(u['org'],))]
@app.post('/api/workflows/{id}/review')
def review(id:str,x:Review,u=Depends(allow('reviewer'))):
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=scoped(c,'runs',id,u)
        if r['route']=='automate' or json.loads(r['body'])['creator']==u['actor']:raise HTTPException(409,'Independent review required for non-automated workflow')
        if c.execute('SELECT 1 FROM reviews WHERE run_id=?',(id,)).fetchone():raise HTTPException(409,'Already reviewed')
        c.execute('INSERT INTO reviews VALUES(?,?,?,?,?,?,?)',(uid(),u['org'],id,u['actor'],x.disposition,x.note,time.time()));audit(c,u,'workflow.reviewed',{'run':id,'disposition':x.disposition})
    return {'reviewed':True,'disposition':x.disposition}
@app.post('/api/workflows/{id}/evaluate')
def evaluate(id:str,x:Evaluation,u=Depends(allow('reviewer'))):
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=scoped(c,'runs',id,u)
        if json.loads(r['body'])['creator']==u['actor'] or c.execute('SELECT 1 FROM evaluations WHERE run_id=?',(id,)).fetchone():raise HTTPException(409,'Independent, one-time evaluation required')
        c.execute('INSERT INTO evaluations VALUES(?,?,?,?,?,?,?)',(uid(),u['org'],id,x.expected_route,r['route'],u['actor'],x.note));audit(c,u,'workflow.evaluated',{'run':id,'expected':x.expected_route,'actual':r['route']})
    return {'match':x.expected_route==r['route']}
@app.post('/api/models/train')
def training(x:Train,u=Depends(allow('admin','analyst'))):
    # Models fitted in memory; only metrics persisted. No untrusted deserialization.
    _,m=train(x.seed);id=uid()
    with db() as c:c.execute('INSERT INTO models VALUES(?,?,?,?,?,?)',(id,u['org'],json.dumps(m),'candidate',u['actor'],time.time()));audit(c,u,'benchmark.trained',{'id':id,'seed':x.seed})
    return {'id':id,'metrics':m}
@app.get('/api/models')
def models(u=Depends(auth)):
    with db() as c:return [{**dict(r),'metrics':json.loads(r['metrics'])} for r in c.execute('SELECT * FROM models WHERE org=? ORDER BY created DESC LIMIT 100',(u['org'],))]
@app.post('/api/models/{id}/promote')
def promote(id:str,u=Depends(allow('admin'))):
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=scoped(c,'models',id,u)
        if r['creator']==u['actor'] or not json.loads(r['metrics'])['gate_pass']:raise HTTPException(409,'Independent promotion and passing benchmark required')
        c.execute("UPDATE models SET status='archived' WHERE org=? AND status='active'",(u['org'],));c.execute("UPDATE models SET status='active' WHERE id=?",(id,));audit(c,u,'benchmark.promoted',{'id':id})
    return {'id':id,'status':'active','scope':'synthetic benchmark only'}
@app.post('/api/value')
def value(x:Value,u=Depends(allow('admin','analyst'))):
    id=uid()
    with db() as c:c.execute('INSERT INTO values_log VALUES(?,?,?,?,?,?,?,NULL)',(id,u['org'],x.baseline_minutes,x.actual_minutes,x.volume,x.hourly_cost_cents,u['actor']));audit(c,u,'value.recorded',{'id':id})
    return {'id':id}
@app.post('/api/value/{id}/verify')
def verify_value(id:str,u=Depends(allow('reviewer'))):
    with db() as c:
        c.execute('BEGIN IMMEDIATE');r=scoped(c,'values_log',id,u)
        if r['creator']==u['actor'] or r['verified_by']:raise HTTPException(409,'Independent verification required')
        c.execute('UPDATE values_log SET verified_by=? WHERE id=?',(u['actor'],id));audit(c,u,'value.verified',{'id':id})
    return {'verified':True}
@app.get('/api/dashboard')
def dashboard(u=Depends(auth)):
    with db() as c:
        org=u['org'];counts={k:c.execute(f'SELECT COUNT(*) FROM {t} WHERE org=?',(org,)).fetchone()[0] for k,t in [('cases','cases'),('documents','docs'),('tasks','tasks'),('reviews','reviews')]};routes={r['route']:r['n'] for r in c.execute('SELECT route,COUNT(*) n FROM runs WHERE org=? GROUP BY route',(org,))};types={r['kind']:r['n'] for r in c.execute('SELECT kind,COUNT(*) n FROM cases WHERE org=? GROUP BY kind',(org,))};m=c.execute("SELECT metrics FROM models WHERE org=? AND status='active'",(org,)).fetchone();v=c.execute('SELECT baseline,actual,volume,cost_cents,verified_by FROM values_log WHERE org=?',(org,)).fetchall();s=lambda rows:sum((r['baseline']-r['actual'])*r['volume']*r['cost_cents']/6000 for r in rows)
        e=c.execute('SELECT COUNT(*) n,COALESCE(SUM(expected=actual),0) matches FROM evaluations WHERE org=?',(org,)).fetchone()
        return {**counts,'route_evaluation':{'count':e['n'],'matches':e['matches'],'agreement':e['matches']/e['n'] if e['n'] else None},'case_types':types,'routes':routes,'pending_reviews':max(0,routes.get('review',0)+routes.get('escalate',0)-counts['reviews']),'benchmark':json.loads(m[0]) if m else None,'estimated_labor_value_usd':round(s(v),2),'reviewer_verified_estimate_usd':round(s([r for r in v if r['verified_by']]),2),'mode':'synthetic/reference only'}
@app.get('/api/audit/verify')
def audit_verify(u=Depends(allow('admin'))):
    with db() as c:
        prev='GENESIS';ok=True;n=0
        for r in c.execute('SELECT * FROM audit WHERE org=? ORDER BY seq',(u['org'],)):
            digest=hashlib.sha256(json.dumps([r['org'],r['actor'],r['event'],r['body'],prev],separators=(',',':')).encode()).hexdigest();ok &= r['previous']==prev and r['digest']==digest;prev=r['digest'];n+=1
        return {'valid':bool(ok)}
