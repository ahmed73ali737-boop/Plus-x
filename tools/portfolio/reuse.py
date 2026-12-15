"""Offline development helper. No network, code execution of candidates or runtime dependency."""
import argparse
import hashlib
import json
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
EXCLUDED = re.compile(r'(^|/)(imports|vendor|archives?|node_modules|dist|system-assets|incubator|generated|obj|bin|historical|third_party|portfolio_reuse|portfolio)/',re.I)
SOURCE = re.compile(r'\.(py|cs|tsx?|[cm]?js|jsx|sql|java|kt|go|dart|rs|vue|html|php|sh|proto|svelte|swift|rb|fs|csproj)$',re.I)
TABLE = re.compile(r'\b(?:from|join|update|insert\s+into|references|delete\s+from|alter\s+table)\s+([a-z_]\w*(?:\.[a-z_]\w*)?)',re.I)
IMPORT = re.compile(r"""^\s*(?:using|import|from|package)\s+([\w.]+)|(?:from\s+|require\(\s*)['"]([@\w./-]+)['"]""",re.M)
def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args])

def inspect_source(data):
    text=data.decode('utf8',errors='replace')
    deps=sorted({a or b for a,b in IMPORT.findall(text)})
    tables=sorted(set(TABLE.findall(re.sub(r'(?m)^\s*from\s+[\w.]+\s+import\b','',text))))
    return dict(sha256=hashlib.sha256(data).hexdigest(),imports=deps,tables=tables)

def visible(parts):
    return {k:path for k,path in parts.items() if not re.search(r'[\\:\x00-\x1f]',path)
            and all(v and not v.startswith('.') for v in path.split('/'))}


def candidates(records,keys):
    weights=dict(core=4,api=2,ui=2,storage=2,tests=2,contract=2)
    rows=[]
    for row in records:
        if not keys.intersection(row['capabilities']):
            continue
        parts=visible(row['parts'])
        if set(parts)-{'tests'}:
            rows.append(dict(row,parts=parts,tags=list(parts),
                             coverage=sum(weights.get(k,0) for k in parts)))
    return sorted(rows,key=lambda row:(-row['coverage'],row['asset_id']))


def local(query,inspect=False):
    sha=git('rev-parse','HEAD').decode().strip()
    paths={}
    for entry in git('ls-tree','-rz',sha).split(b'\0'):
        if not entry: continue
        meta,raw=entry.split(b'\t',1)
        mode,kind,oid=meta.decode().split()
        p=raw.decode(errors='replace')
        if mode not in ('100644','100755') or not SOURCE.search(p) or EXCLUDED.search(p): continue
        if query.casefold() not in p.casefold() or not visible({'path':p}): continue
        paths[p]=dict(blob=oid)
        if inspect:
            if int(git('cat-file','-s',oid))<=1048576:
                paths[p].update(inspect_source(git('cat-file','blob',oid)))
            else: paths[p]['review']='large file'
    return dict(head=sha,files=paths)

def compare(query,folder):
    base=Path(folder)
    s=json.loads((base/'scope.json').read_text(encoding='utf8'))
    index=json.loads((base/'index.json').read_text(encoding='utf8'))
    if not s['repos'] or set(index['scope'])!=set(s['repos']): raise ValueError('incomplete portfolio')
    digest=hashlib.sha256(json.dumps([s,index],sort_keys=True).encode()).hexdigest()
    keys=[k for k,label in s['functions'].items() if query.casefold() in k.casefold() or query in label]
    rows=candidates(index['records'],set(keys))
    log=base/'handoffs'
    handoffs=[json.loads(f.read_text(encoding='utf8')) for f in sorted(log.glob('*.json'))]
    return dict(digest=digest,scope=len(s['repos']),candidates=rows,
                work=[a for a in handoffs if a['function'] in keys],
                local={k:local(k) for k in keys},decision='review required' if rows else 'expand search')

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('query')
    p.add_argument('--catalog',type=Path,help='Authorized local directory with scope.json and index.json')
    p.add_argument('--inspect',action='store_true',help='Review approximate table and import dependencies')
    a=p.parse_args()
    if not a.query.strip(): p.error('nonempty query required')
    result=compare(a.query,a.catalog) if a.catalog else local(a.query,a.inspect)
    print(json.dumps(result,ensure_ascii=False,indent=2))

if __name__=='__main__': main()
