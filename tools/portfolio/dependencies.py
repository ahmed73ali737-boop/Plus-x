"""Trace static local imports in committed code, without executing it."""
import argparse
import ast
from collections import deque
import json
import posixpath
import re
import sys
sys.dont_write_bytecode = True
from reuse import git, SOURCE, inspect_source

JS_EXT = ('.ts','.tsx','.js','.jsx','.mjs','.cjs','.vue','.svelte')
IMPORT_JS = re.compile(r"""(?:\bfrom\s*|\bimport\s*(?:\(\s*)?|\brequire\(\s*)['"]([^'"]+)['"]""")
USING_CS = re.compile(r'(?m)^\s*(?:global\s+)?using\s+([\w.]+)\s*;')


def links(path, data, paths):
    text=data.decode('utf8',errors='replace')
    parent=posixpath.dirname(path)
    resolved=set()
    pending=set()
    def candidates(name, variants):
        hits=set(variants).intersection(paths)
        if len(hits)==1:
            resolved.update(hits)
        else:
            pending.add(name)
    if path.endswith('.py'):
        try:
            tree=ast.parse(text)
        except SyntaxError:
            return [],['python parse failed']
        for node in ast.walk(tree):
            if isinstance(node,ast.Import):
                modules=[a.name for a in node.names]
                base=''
            elif isinstance(node,ast.ImportFrom):
                base=parent if node.level else ''
                for _ in range(max(0,node.level-1)):
                    base=posixpath.dirname(base)
                modules=[node.module] if node.module else [a.name for a in node.names]
            else:
                continue
            for name in modules:
                unit=posixpath.join(base,name.replace('.','/'))
                options=[unit+'.py',unit+'/__init__.py']
                if not base:
                    options.extend([posixpath.join(parent,p) for p in options.copy()])
                candidates(name,options)
                # from package import module can execute the submodule as well as __init__.
                if isinstance(node,ast.ImportFrom) and node.module:
                    for alias in node.names:
                        child=posixpath.join(unit,alias.name)
                        variants=[child+'.py',child+'/__init__.py']
                        if not base:
                            variants.extend([posixpath.join(parent,p) for p in variants.copy()])
                        if any(v in paths for v in variants):
                            candidates(name+'.'+alias.name,variants)
    elif path.endswith(JS_EXT):
        for name in IMPORT_JS.findall(text):
            if not name.startswith('.'):
                pending.add(name)
                continue
            unit=posixpath.normpath(posixpath.join(parent,name))
            variants=[unit]+[unit+ext for ext in JS_EXT]+[unit+'/index'+ext for ext in JS_EXT]
            if unit.endswith('.js'):
                variants.extend([unit[:-3]+ext for ext in ('.tsx','.ts')])
            candidates(name,variants)
    elif path.endswith('.cs'):
        pending.update(USING_CS.findall(text))
        pending.add('resolve project references and namespaces with host compiler')
    elif not path.endswith('.sql'):
        pending.add('unsupported import syntax')
    return sorted(resolved),sorted(pending)


def trace(entries,limit=200,git=git):
    if not entries or not 1<=limit<=1000:
        raise ValueError('invalid bounds')
    sha=git('rev-parse','HEAD').decode().strip()
    objects={}
    for raw in git('ls-tree','-rz',sha).split(b'\0'):
        if not raw: continue
        meta,name=raw.split(b'\t',1)
        path=name.decode(errors='replace')
        mode,kind,oid=meta.decode().split()
        if mode in ('100644','100755') and SOURCE.search(path):
            objects[path]=oid
    if set(entries)-objects.keys():
        raise ValueError('choose tracked source files')
    queue=deque(entries)
    nodes={}
    while queue and len(nodes)<limit:
        p=queue.popleft()
        if p in nodes: continue
        oid=objects[p]
        if int(git('cat-file','-s',oid))>1048576:
            nodes[p]={'review':['large file']}
            continue
        body=git('cat-file','blob',oid)
        refs,pending=links(p,body,objects)
        row=inspect_source(body)
        nodes[p]=dict(blob=oid,sha256=row['sha256'],dependencies=refs,
                      possible_tables=row['tables'],review=pending)
        queue.extend(refs)
    return dict(commit=sha,files=nodes,remaining=sorted(set(queue)-nodes.keys()),
                scope='advisory static references only')


if __name__=='__main__':
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument('paths',nargs='+')
    p.add_argument('--limit',type=int,default=200)
    args=p.parse_args()
    print(json.dumps(trace(args.paths,args.limit),indent=2,ensure_ascii=False))
