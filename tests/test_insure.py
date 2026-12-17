import hashlib,json,pytest,sqlite3
from fastapi.testclient import TestClient
from app.main import app
from app.ml import train
@pytest.fixture
def client(tmp_path,monkeypatch):
    monkeypatch.setenv('INSUREIQ_DB',str(tmp_path/'test.sqlite'))
    roles={'a':('admin','a','org'),'b':('analyst','b','org'),'r':('reviewer','r','org'),'v':('viewer','v','org'),'x':('admin','x','other')}
    monkeypatch.setenv('INSUREIQ_IDENTITIES',json.dumps({hashlib.sha256(k.encode()).hexdigest():dict(zip(['role','actor','org'],v)) for k,v in roles.items()}));return TestClient(app)
def req(c,path,data=None,role='b'):
    return c.request('GET' if data is None else 'POST',path,json=data,headers={'Authorization':'Bearer '+role})
def case(c,exposure='low',doc=True,guide=True):
    a=req(c,'/api/cases',{'kind':'claim','reference':'SYN-1','summary':'Synthetic','exposure':exposure}).json()['id']
    if doc:req(c,'/api/documents',{'case_id':a,'title':'Evidence','body':'Reference: SYN-1'})
    if guide:
        d=req(c,'/api/documents',{'title':'Policy','body':'index_documents\ncreate_intake_checklist'}).json()['id'];assert req(c,f'/api/documents/{d}/approve',{},'r').status_code==200
    return a
def run(c,a,task='index_documents',conflict=False):return req(c,'/api/workflows',{'case_id':a,'task':task,'conflict':conflict}).json()
def test_health(client):assert client.get('/health').status_code==200 and client.get('/ready').status_code==200
def test_auth(client):assert client.get('/api/dashboard').status_code==401
def test_role(client):assert req(client,'/api/cases',{'kind':'claim','reference':'x','summary':'x'},'v').status_code==403
def test_isolation(client):
    a=case(client);assert req(client,'/api/cases',role='x').json()==[];assert req(client,'/api/workflows',{'case_id':a,'task':'index_documents'},'x').status_code==404
def test_automate(client):
    r=run(client,case(client));assert r['route']=='automate' and r['task_id'];assert req(client,'/api/dashboard',role='v').json()['tasks']==1
def test_high(client):assert run(client,case(client,'high'))['route']=='escalate'
def test_conflict(client):assert run(client,case(client),conflict=True)['route']=='escalate'
def test_missing(client):assert run(client,case(client,doc=False))['route']=='escalate'
def test_no_guideline(client):assert run(client,case(client,guide=False))['route']=='review'
@pytest.mark.parametrize('task',['coverage_review','pricing_review','claim_review','fraud_review'])
def test_consequential(client,task):assert run(client,case(client),task)['route']=='review'
def test_unknown_task(client):assert req(client,'/api/workflows',{'case_id':case(client),'task':'pay_claim'}).status_code==422
def test_approval(client):
    r=run(client,case(client),'claim_review');p='/api/workflows/'+r['id']+'/review';b={'disposition':'request_information','note':'Need more evidence'};assert req(client,p,b).status_code==403;assert req(client,p,b,'r').status_code==200;assert req(client,p,b,'r').status_code==409
def test_no_auto_review(client):
    r=run(client,case(client));assert req(client,'/api/workflows/'+r['id']+'/review',{'disposition':'acknowledge','note':'Already done'},'r').status_code==409
def test_retrieval(client):
    d=req(client,'/api/documents',{'title':'Policy','body':'index_documents'}).json()['id'];assert not req(client,'/api/retrieve',{'query':'index_documents'}).json()['evidence'];req(client,f'/api/documents/{d}/approve',{},'r');assert req(client,'/api/retrieve',{'query':'index_documents'}).json()['evidence'];assert not req(client,'/api/retrieve',{'query':'index_documents'},'x').json()['evidence']
def test_case_document_not_guideline(client):
    a=case(client);d=req(client,'/api/documents',{'title':'Evidence','body':'test','case_id':a}).json()['id'];assert req(client,f'/api/documents/{d}/approve',{},'r').status_code==409
def test_extraction(client):assert req(client,'/api/documents',{'title':'D','body':'Reference: ABC'}).json()['extracted_fields']['Reference']=='ABC'
def test_bad_pdf(client):assert req(client,'/api/documents',{'title':'D','pdf_base64':'not pdf!'}).status_code==422
def test_value(client):
    v=req(client,'/api/value',{'baseline_minutes':60,'actual_minutes':30,'volume':100,'hourly_cost_cents':6000}).json()['id'];assert req(client,'/api/dashboard',role='v').json()['reviewer_verified_estimate_usd']==0;assert req(client,f'/api/value/{v}/verify',{},'r').status_code==200;assert req(client,'/api/dashboard',role='v').json()['reviewer_verified_estimate_usd']==3000
def test_model(client):
    m=req(client,'/api/models/train',{'seed':42}).json();assert m['metrics']['gate_pass'];assert req(client,'/api/models/'+m['id']+'/promote',{},'a').status_code==200;assert req(client,'/api/dashboard',role='v').json()['benchmark']['test']==480
def test_audit(client,monkeypatch):
    case(client);assert req(client,'/api/audit/verify',role='a').json()['valid'];import os
    with sqlite3.connect(os.environ['INSUREIQ_DB']) as c:c.execute("UPDATE audit SET body='tampered' WHERE seq=1")
    assert not req(client,'/api/audit/verify',role='a').json()['valid']
def test_dashboard(client):assert 'AISX InsureIQ' in client.get('/').text
def test_repeated_action(client):
    a=case(client);r=run(client,a);s=run(client,a);assert r['task_id']==s['task_id'] and s['reused_existing_task'];assert len(req(client,'/api/tasks',role='b').json())==1
def test_self_guideline_approval(client):
    d=req(client,'/api/documents',{'title':'Policy','body':'index_documents'},'a').json()['id'];assert req(client,f'/api/documents/{d}/approve',{},'a').status_code==409

def test_route_evaluation(client):
    r=run(client,case(client));p='/api/workflows/'+r['id']+'/evaluate';assert req(client,p,{'expected_route':'automate','note':'Independent synthetic check'},'r').json()['match'];assert req(client,'/api/dashboard',role='v').json()['route_evaluation']['agreement']==1
def test_viewer_redaction(client):
    r=run(client,case(client));assert 'summary' not in req(client,'/api/cases',role='v').json()[0];assert 'evidence' not in req(client,'/api/workflows',role='v').json()[0]['body'];assert req(client,'/api/tasks',role='v').status_code==403
