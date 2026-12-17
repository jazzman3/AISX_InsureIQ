import json,secrets,hashlib
from pathlib import Path
p=Path('.env');t=Path('demo_tokens.json')
if p.exists() or t.exists():raise SystemExit('Existing configuration; refusing overwrite')
tokens={r:secrets.token_urlsafe(32) for r in ['admin','analyst','reviewer','viewer']}
ids={hashlib.sha256(v.encode()).hexdigest():{'role':r,'actor':r,'org':'demo'} for r,v in tokens.items()}
p.write_text("INSUREIQ_IDENTITIES='"+json.dumps(ids,separators=(',',':'))+"'\nINSUREIQ_DB=data/insureiq.sqlite\n");t.write_text(json.dumps(tokens,indent=2));p.chmod(0o600);t.chmod(0o600);print('Created .env and demo_tokens.json. Keep private.')
