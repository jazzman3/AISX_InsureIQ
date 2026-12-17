"""Optional read-only MCP gateway; requires separately installed MCP SDK."""
import os,httpx
from mcp.server.fastmcp import FastMCP
mcp=FastMCP('AISX InsureIQ')
def call(path,body=None):
    base=os.environ.get('INSUREIQ_API','http://127.0.0.1:8000');token=os.environ['INSUREIQ_MCP_TOKEN']
    with httpx.Client(base_url=base,timeout=15,headers={'Authorization':'Bearer '+token}) as c:
        r=c.post(path,json=body) if body is not None else c.get(path);r.raise_for_status();return r.json()
@mcp.tool()
def portfolio_dashboard()->dict:return call('/api/dashboard')
@mcp.tool()
def approved_guidelines(query:str)->dict:return call('/api/retrieve',{'query':query})
if __name__=='__main__':mcp.run(transport='stdio')
