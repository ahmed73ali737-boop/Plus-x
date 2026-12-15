"""Offline review only. Never writes into either checkout or runs candidate code."""
import argparse
import hashlib
import json
from pathlib import Path
import re
import shutil
import subprocess

from dependencies import SOURCE, trace
from reuse import visible


def require(condition, message):
    if not condition:
        raise ValueError(message)


def sha(data):
    return hashlib.sha256(data).hexdigest()


def digest(value):
    return sha(json.dumps(value, sort_keys=True).encode())


def validate(pack, catalog, snapshot):
    m = pack['manifest']
    require(pack['executionAllowed'] is False and m['executionAllowed'] is False
            and m['schema'] == 'reuse-transfer/1' and digest(m) == pack['sha256'], 'invalid envelope')
    require(type(m['version']) is int and m['version'] > 0 and isinstance(m['workRevision'], str)
            and m['workRevision'], 'invalid review')
    scope, index = [json.loads((catalog / name).read_bytes()) for name in ('scope.json', 'index.json')]
    raw = snapshot.read_bytes()
    view = json.loads(raw)
    require(sha(raw) == m['snapshot'] and view['schema'] == 'reuse-review/1'
            and view['digest'] == m['digest'] == digest([scope, index]), 'catalog changed')
    source, target = m['source'], m['target']
    require(source != target and all(x in scope['repos'] and x in index['scope']
            and (index['scope'][x].get('mode') != 'GitHub tree' or any(
                a['owner'] == x for a in index['records'])) for x in (source, target)), 'invalid repository')
    require(re.fullmatch('[0-9a-f]{40}', m['revision']) and
            index['scope'][source]['sha'] == m['revision'], 'unpinned revision')
    matches = [r for r in index['records'] if r['owner'] == source and
               r['asset_id'] == source + '/' + m['key']]
    require(len(matches) == 1 and matches[0]['sha'] == m['revision']
            and visible(matches[0]['parts']) == m['paths'] and set(m['paths']) - {'tests'}, 'paths differ from index')
    require(any(r['key'] == m['key'] and r['owner'] == source and r['revision'] == m['revision']
                and r['paths'] == m['paths'] for r in view['rows']), 'missing projection')
    for path in m['paths'].values():
        require(SOURCE.search(path) and not re.search(r'[\\:\x00-\x1f]', path)
                and all(v and not v.startswith('.') for v in path.split('/')), 'unsafe path')
    return m


def repo(root, name):
    def git(*args):
        return subprocess.check_output(['git', '-C', str(root), *args])
    require(root.name == name and Path(git('rev-parse','--show-toplevel').decode().strip()).resolve()
            == root, 'expected checkout named ' + name)
    return git


def compare(root, path, checksum):
    file = root
    for part in path.split('/'):
        require(not file.exists() or file.is_dir(), 'target parent is a file')
        file = file / part
        require(not file.is_symlink(), 'target symlink')
    if not file.exists():
        return dict(state='missing')
    require(file.is_file() and file.stat().st_size <= 1048576, 'unsupported target file')
    actual = sha(file.read_bytes())
    return dict(state='identical' if checksum == actual else 'different', sha256=actual)


def destinations(paths, mapping):
    require(isinstance(mapping,dict) and set(mapping) <= set(paths), 'unknown source path')
    result = {p:mapping.get(p,p) for p in paths}
    require(all(isinstance(v,str) and SOURCE.search(v) for v in result.values())
            and visible(result)==result, 'invalid local path')
    names = {v.casefold() for v in result.values()}
    require(len(names)==len(result) and not any(
        parent.as_posix() in names for name in names for parent in Path(name).parents),
        'overlapping local paths')
    return result


def stage(m, source, target, output, mapping=None):
    source, target = source.resolve(), target.resolve()
    output = output.parent.resolve(strict=True) / output.name
    require(output.name not in ('', '.', '..') and not output.exists() and not output.is_symlink()
            and all(root not in output.parents for root in (source, target)), 'choose new external directory')
    git = repo(source, m['source'])
    dest = repo(target, m['target'])
    head = dest('rev-parse','HEAD').decode().strip()
    paths = sorted(set(m['paths'].values()))
    require(visible(m['paths']) == m['paths'], 'unsafe source paths')
    local = destinations(paths, {} if mapping is None else mapping)
    graph = trace(paths, git=git)
    require(graph['commit'] == m['revision'], 'source HEAD changed')
    copies, files = {}, {}
    for path in paths:
        info = graph['files'][path]
        require('blob' in info, 'source file too large')
        data = git('cat-file','blob',info['blob'])
        require(sha(data) == info['sha256'] and b'\0' not in data
                and not data.startswith(b'version https://git-lfs.github.com/'), 'unsupported blob')
        copies[path] = data
        files[path] = dict(compare(target, local[path], info['sha256']), targetPath=local[path])
    require(git('rev-parse','HEAD').decode().strip() == m['revision']
            and dest('rev-parse','HEAD').decode().strip() == head, 'checkout moved')
    report = dict(executionAllowed=False, manifestSha256=digest(m), targetHead=head, targetFiles=files,
                  dependencies=graph, reviewOnly=sorted(set(graph['files']) - set(paths)))
    origin = dict(repository=m['source'],commit=m['revision'],localVersion='review-only',
                  files=[dict(source=path,path=path,source_sha256=sha(data),local_sha256=sha(data))
                         for path,data in copies.items()])
    output.mkdir(mode=0o700)
    try:
        for path, data in copies.items():
            new = output / 'source' / path
            new.parent.mkdir(parents=True, exist_ok=True)
            new.write_bytes(data)
        for name, obj in [('report',report), ('manifest',m), ('origin',origin)]:
            (output / (name+'.json')).write_text(json.dumps(obj,indent=2)+'\n',encoding='utf8')
    except BaseException:
        shutil.rmtree(output)
        raise
    return report


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('descriptor', type=Path)
    for flag in ('catalog','snapshot','source','target','output'):
        parser.add_argument('--'+flag,type=Path,required=flag in ('catalog','snapshot'))
    parser.add_argument('--mapping',type=Path,help='JSON map from indexed paths to target paths for comparison')
    a = parser.parse_args()
    try:
        m = validate(json.loads(a.descriptor.read_bytes()),a.catalog,a.snapshot)
        if any([a.source,a.target,a.output,a.mapping]):
            require(all([a.source,a.target,a.output]), 'specify source, target and output together')
            mapping = json.loads(a.mapping.read_bytes()) if a.mapping else {}
            require(isinstance(mapping,dict), 'expected a mapping')
            print(json.dumps(stage(m,a.source,a.target,a.output,mapping)['targetFiles'],indent=2))
        else:
            print('Catalog matches. No execution authority.',m['source'],m['key'],m['target'])
    except (ValueError,KeyError,TypeError,OSError,subprocess.CalledProcessError) as exc:
        parser.error(str(exc))
