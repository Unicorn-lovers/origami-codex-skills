"""Optional local stdio MCP; subprocess keeps engine logs off protocol stdout."""
import json
import os
from pathlib import Path
import subprocess
import sys
import tempfile
from uuid import uuid4
from mcp.server.fastmcp import FastMCP
from search225 import config,normalize_tree,status
mcp=FastMCP('search225')
ROOT=os.environ.get('SEARCH225_ROOT',''); OUTPUT=os.environ.get('SEARCH225_OUTPUT','')

@mcp.tool()
def search225_status(db_configs: list[str]) -> dict:
    """Check local checkout and data file presence; not an execution test."""
    if not ROOT or not OUTPUT: return {'status':'unavailable','reason':'set SEARCH225_ROOT and SEARCH225_OUTPUT'}
    return status(ROOT,[config(x) for x in db_configs])

@mcp.tool()
def search225_query(tree: dict, db_configs: list[str], n: int=5) -> dict:
    """Retrieve unverified CPs from trusted local SEARCH-22.5 data."""
    pre=search225_status(db_configs)
    if pre['status']!='files_present': return pre
    normalize_tree(tree)
    if not 1<=n<=20: raise ValueError('n must be 1..20')
    output=Path(OUTPUT).expanduser().resolve(); output.mkdir(parents=True,exist_ok=True)
    dest=output/uuid4().hex
    with tempfile.TemporaryDirectory() as tmp:
        p=Path(tmp)/'tree.json'; p.write_text(json.dumps(tree),encoding='utf-8')
        cmd=[sys.executable,str(Path(__file__).with_name('search225.py')),'--engine-root',ROOT,'--tree',str(p),'--n',str(n),'--out-dir',str(dest)]
        for db in db_configs: cmd.extend(['--db',db])
        try: proc=subprocess.run(cmd,capture_output=True,text=True,timeout=180)
        except subprocess.TimeoutExpired: return {'status':'timeout','output':str(dest)}
        if proc.returncode: return {'status':'error','reason':proc.stderr[-2000:],'output':str(dest)}
    return json.loads((dest/'manifest.json').read_text(encoding='utf-8'))

if __name__=='__main__': mcp.run(transport='stdio')
