"""One local delivery record per journey, including linked Git worktrees. Stdlib only."""
import argparse
import contextlib
import hashlib
import json
import os
from pathlib import Path
import re
import shutil
import subprocess
import sys
import tempfile
import time

ROOT = Path(__file__).resolve().parents[2]
IGNORE = {'.git','node_modules','dist','bin','obj','vendor','build','generated','__pycache__'}
sha = lambda data: hashlib.sha256(data).hexdigest()


def git(*args):
    return subprocess.check_output(['git','-C',str(ROOT),*args]).decode().rstrip('\n')


def require(condition, reason):
    if not condition:
        raise ValueError(reason)


def clean(value, limit=240):
    require(isinstance(value,str) and 0 < len(value.strip()) <= limit and
            not any(ord(c)<32 for c in value), 'expected bounded plain text')
    return value.strip()


def location(name):
    clean(name,500)
    p = ROOT / name
    require(not Path(name).is_absolute() and '\\' not in name and
            all(x not in IGNORE | {'','.', '..'} for x in name.split('/')) and
            p.resolve() == p and p.is_relative_to(ROOT) and not p.is_dir(),
            'use a literal source file under this checkout')
    return p


def validate(plan):
    require(isinstance(plan,dict) and set(plan)=={'id','goal','files','requirements','external','tools','flow'},
            'plan fields: id, goal, files, requirements, external, tools, flow')
    require(re.fullmatch('[a-zA-Z0-9][a-zA-Z0-9._-]{0,79}',clean(plan['id'])), 'invalid work ID')
    clean(plan['goal']); clean(plan['flow'],600)
    for key in ('files','requirements','tools','external'):
        require(isinstance(plan[key],list) and len(plan[key])<=200, 'expected bounded list')
    require(plan['requirements'] and plan['files'], 'missing scope')
    for name in plan['files']:
        location(name)
    for name in plan['tools']:
        require(re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.+-]*',clean(name,60)), 'tool name only')
    for key in ('files','requirements','tools'):
        require(len({clean(x,500) for x in plan[key]})==len(plan[key]), 'duplicate item')
    for item in plan['external']:
        require(isinstance(item,dict) and set(item)=={'capability','mode','options','selected'} and
                item['mode'] in ('off','simulated') and isinstance(item['options'],list),
                'external options only, no activation')
        clean(item['capability'])
        require(len(item['options'])<=200 and (item['selected'] is None or item['selected'] in item['options']), 'unknown provider')
        for option in item['options']:
            clean(option,80)
    return plan


@contextlib.contextmanager
def locked(folder):
    folder.mkdir(mode=0o700, parents=True, exist_ok=True)
    with (folder/'lock').open('a+b') as f:
        if os.name=='nt':
            import msvcrt
            f.seek(0)
            msvcrt.locking(f.fileno(),msvcrt.LK_NBLCK,1)
        else:
            import fcntl
            fcntl.flock(f,fcntl.LOCK_EX | fcntl.LOCK_NB)
        yield


def save(path, data):
    with tempfile.NamedTemporaryFile(mode='w', encoding='utf8',dir=path.parent,delete=False) as f:
        json.dump(data,f,ensure_ascii=False)
        f.flush()
        os.fsync(f.fileno())
    os.replace(f.name,path)


def fingerprint(p):
    return sha(p.read_bytes()) if p.is_file() else None


def changes():
    names=set()
    for args in [('diff','--no-renames','--name-only','-z','HEAD'),
                 ('ls-files','--others','--exclude-standard','-z')]:
        names.update(filter(None,git(*args).split('\0')))
    return names


def environment(tools):
    # No tool execution, network calls or secret values.
    return {t: fingerprint(Path(path)) if (path:=shutil.which(t)) else None for t in tools}


def state(d):
    return {f:fingerprint(location(f)) for f in d['plan']['files']}


def pending(d, snapshot):
    return [n for n in range(1,len(d['plan']['requirements'])+1)
            if str(n) not in d['done'] or any(snapshot[f]!=v for f,v in d['done'][str(n)]['proof'].items())]


def summary(d):
    p=d['plan']
    missing=pending(d,state(d))
    return dict(id=p['id'],branch=d['branch'],head=d['head'],goal=p['goal'],flow=p['flow'],
                next={i:p['requirements'][i-1] for i in missing[:5]},remaining=len(missing),
                missing_tools=[k for k,v in d['env'].items() if not v],
                external=[x['mode'] for x in p['external']],closed=d['closed'],reads=d['stats'],
                checks=len(d['passes']),failures=d['failures'],note=d.get('note',''))


def run_check(d,args):
    require(not pending(d,state(d)), 'finish all agreed requirements first')
    require(git('rev-parse','HEAD')==d['head'] and not changes()-set(d['plan']['files']), 'review unrelated changes outside the plan')
    env=environment(d['plan']['tools'])
    require(env==d['env'] and all(env.values()), 'environment changed or missing: run preflight')
    cmd=args.command
    require(cmd and shutil.which(cmd[0]), 'missing local command')
    require(d['failures']<3, 'diagnose cause, evidence and change before retry')
    def stamp():
        return sha(json.dumps([git('rev-parse','HEAD'),state(d),cmd,env,
                               fingerprint(Path(shutil.which(cmd[0]))),args.context],
                               sort_keys=True).encode())
    key=stamp()
    if key in d['passes'] and not args.reason:
        return {'previous_local_result':'pass','key':key,'executed':False},0
    if key in d.get('failed',[]) and not args.reason:
        raise ValueError('same failed inputs: diagnose or specify --reason for a transient retry')
    # Run only an explicit operator command, never commands supplied by a plan.
    with tempfile.TemporaryFile() as log:
        try:
            rc=subprocess.run(cmd,cwd=ROOT,stdout=log,stderr=subprocess.STDOUT,timeout=args.timeout).returncode
        except subprocess.TimeoutExpired:
            rc=124
        log.seek(0)
        first=None
        from collections import deque
        tail=deque(maxlen=39)
        for line in iter(lambda:log.readline(8192),b''):
            text=line.decode(errors='replace').rstrip()[:280]
            if not first and re.search(r'error|failed|exception|fatal',text,re.I):
                first=text
            tail.append(text)
    if stamp()!=key or changes()-set(d['plan']['files']):
        rc=125
        first='source changed during check, result discarded'
    d.setdefault('attempts',[]).append([key,rc,args.reason,int(time.time())])
    if rc:
        d['failures']+=1
        d.setdefault('failed',[]).append(key)
        d['passes'].pop(key,None)
    else:
        d['passes'][key]=int(time.time())
        d['failures']=0
        d['failed']=[x for x in d.get('failed',[]) if x!=key]
    return dict(executed=True,exit=rc,key=key,diagnostic=([first]+list(tail) if rc else [])),int(rc!=0)


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    sub=parser.add_subparsers(dest='action',required=True)
    sub.add_parser('start').add_argument('plan',type=Path)
    for op in ('status','preflight','close'):
        sub.add_parser(op)
    for op in ('note','refresh','release'):
        sub.add_parser(op).add_argument('reason')
    diag=sub.add_parser('diagnose')
    diag.add_argument('cause'); diag.add_argument('evidence'); diag.add_argument('change')
    done=sub.add_parser('done')
    done.add_argument('number',type=int)
    done.add_argument('proof',nargs='+',help='exact changed source files')
    read=sub.add_parser('read')
    read.add_argument('file')
    read.add_argument('start',type=int)
    read.add_argument('end',type=int)
    read.add_argument('--reason')
    check=sub.add_parser('check')
    check.add_argument('--context',required=True,help='toolchain, fixture and dependency revision')
    check.add_argument('--reason')
    check.add_argument('--timeout',type=int,default=300)
    check.add_argument('command',nargs=argparse.REMAINDER)
    args=parser.parse_args()
    action=args.action
    folder=Path(git('rev-parse','--path-format=absolute','--git-common-dir'))/'journeys-v1'
    head=git('rev-parse','HEAD')
    branch=git('branch','--show-current')
    require(branch,'detached HEAD: select the existing delivery branch')
    with locked(folder):
        f=folder/'current.json'
        d=json.loads(f.read_text(encoding='utf8')) if f.exists() else None
        if action=='start':
            p=validate(json.loads(args.plan.read_text(encoding='utf8')))
            if d and not d['closed']:
                require(d['plan']==p, 'active journey: '+d['plan']['id']+'; resume it or record handoff')
            else:
                d=dict(branch=branch,root=str(ROOT),head=head,plan=p,env=environment(p['tools']),
                       done={},passes={},reads={},stats={'bytes':0,'avoided':0},failures=0,closed=False)
        require(d,'start PLAN.json first')
        if action=='status':
            view=summary(d) if d['root']==str(ROOT) and d['branch']==branch else dict(id=d['plan']['id'],branch=d['branch'],head=d['head'],closed=d['closed'])
            print(json.dumps(dict(view,current_branch=branch,current_head=head,
                                  same_checkout=d['root']==str(ROOT)),ensure_ascii=False))
            return 0
        require(not d['closed'] and d['branch']==branch and d['root']==str(ROOT),'closed or different branch/worktree')
        if action=='refresh':
            require(d['head']!=head,'base unchanged')
            d['previous']=d['head']
            d['head']=head
            changed=set(git('diff','--name-only','--no-renames','-z',d.get('previous',head),head).split('\0'))
            if changed-set(d['plan']['files'])-{''}:
                d['done'].clear()
            d['passes'].clear()
            d['note']=clean(args.reason)
        require(d['head']==head,'HEAD changed: inspect diff then refresh with reason')
        result=None
        rc=0
        if action=='preflight':
            d['env']=environment(d['plan']['tools'])
        elif action=='read':
            require(args.file in d['plan']['files'] and 1<=args.start<=args.end<args.start+120,'scope or line budget')
            p=location(args.file)
            require(p.stat().st_size<=4_000_000, 'select a smaller source')
            lines=p.read_text(encoding='utf8').splitlines()[args.start-1:args.end]
            data='\n'.join(lines)
            require(lines and len(data.encode())<=12000,'empty or oversized range')
            key=f'{args.file}:{args.start}-{args.end}'
            digest=sha(data.encode())
            repeated=d['reads'].get(key)==digest and not args.reason
            d['reads'][key]=digest
            d['stats']['avoided' if repeated else 'bytes']+=len(data.encode())
            result={'range':key,'unchanged':repeated,'data':None if repeated else data}
        elif action=='done':
            require(1<=args.number<=len(d['plan']['requirements']), 'unknown requirement')
            require(set(args.proof)<=set(d['plan']['files']), 'evidence outside scope')
            snapshot=state(d)
            require(all(snapshot[n] for n in args.proof),'missing evidence file')
            d['done'][str(args.number)]={'proof':{n:snapshot[n] for n in args.proof}}
        elif action=='check':
            if args.reason: clean(args.reason)
            if args.command[:1]==['--']:
                args.command=args.command[1:]
            clean(args.context)
            require(args.timeout>0,'positive timeout required')
            result,rc=run_check(d,args)
        elif action=='diagnose':
            d.setdefault('diagnoses',[]).append([clean(args.cause),clean(args.evidence),clean(args.change)])
            d['failures']=0
            d['failed']=[]
        elif action in ('note','release'):
            d['note']=clean(args.reason)
        if action in ('close','release'):
            if action=='close':
                require(not pending(d,state(d)) and not changes()-set(d['plan']['files']),
                        'incomplete or unrelated changes')
            d['closed']='implementation' if action=='close' else 'handoff'
            save(folder/(d['plan']['id']+'-'+str(time.time_ns())+'.json'),d)
        save(f,d)
        print(json.dumps(result or summary(d),ensure_ascii=False))
        return rc


if __name__=='__main__':
    try:
        sys.exit(main())
    except (ValueError,TypeError,KeyError,OSError,subprocess.CalledProcessError) as exc:
        sys.exit(str(exc))
