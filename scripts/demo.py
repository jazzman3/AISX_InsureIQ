import httpx,json
from pathlib import Path
T=json.loads(Path('demo_tokens.json').read_text());base='http://127.0.0.1:8000'
with httpx.Client(base_url=base,timeout=120) as c:
 def call(path,body=None,role='analyst'):
  r=c.request('POST' if body is not None else 'GET',path,json=body,headers={'Authorization':'Bearer '+T[role]});r.raise_for_status();return r.json()
 d=call('/api/documents',{'title':'Synthetic administrative policy','body':'Approved administrative checklist\nindex_documents\ncreate_intake_checklist\nNo coverage or claim decisions.'});call('/api/documents/'+d['id']+'/approve',{},'reviewer')
 for i,(kind,exposure,task,conflict) in enumerate([('submission','low','index_documents',False),('submission','low','create_intake_checklist',False),('claim','medium','claim_review',False),('claim','high','fraud_review',True)]):
  a=call('/api/cases',{'kind':kind,'reference':f'DEMO-{i+1}','summary':'Synthetic example; no actual policyholder','exposure':exposure});call('/api/documents',{'case_id':a['id'],'title':'Demo evidence','body':'Reference: DEMO\nDescription: simulated supporting document'});r=call('/api/workflows',{'case_id':a['id'],'task':task,'conflict':conflict});
  call('/api/workflows/'+r['id']+'/evaluate',{'expected_route':['automate','automate','review','escalate'][i],'note':'Independent synthetic expected route'},'reviewer')
  if r['route']!='automate' and i==2:call('/api/workflows/'+r['id']+'/review',{'disposition':'request_information','note':'Synthetic human review'},'reviewer')
 m=call('/api/models/train',{'seed':42});call('/api/models/'+m['id']+'/promote',{},'admin');v=call('/api/value',{'baseline_minutes':60,'actual_minutes':25,'volume':100,'hourly_cost_cents':6000});call('/api/value/'+v['id']+'/verify',{},'reviewer');print(json.dumps(call('/api/dashboard',role='viewer'),indent=2));print(call('/api/audit/verify',role='admin'))
