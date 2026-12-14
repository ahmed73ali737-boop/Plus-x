#!/usr/bin/env python3
"""Validate a declared readiness inventory and compute explicit coverage, not live health."""
import argparse
import json
import re
from pathlib import Path

ROOT=Path(__file__).resolve().parents[1]


def evaluate(data):
    rows=data.get('criteria')
    if not isinstance(rows,list) or not rows:raise ValueError('READINESS_CRITERIA_REQUIRED')
    ids=set()
    states={'source':{'implemented','partial','open'},'operational':{'verified','unverified'},'optional':{'implemented','partial','open'}}
    for row in rows:
        if not isinstance(row,dict):raise ValueError('READINESS_CRITERION_INVALID')
        ident=row.get('id');scope=row.get('scope');status=row.get('status')
        if not isinstance(ident,str) or not re.fullmatch(r'[a-z][a-z0-9_-]*',ident) or ident in ids:
            raise ValueError('READINESS_ID_INVALID')
        ids.add(ident)
        if scope not in states or status not in states[scope] or type(row.get('trial_required')) is not bool:
            raise ValueError('READINESS_STATE_INVALID')
        if row['trial_required'] and scope!='source':raise ValueError('READINESS_TRIAL_SCOPE_INVALID')
        if not isinstance(row.get('title'),str) or not row['title'].strip():raise ValueError('READINESS_TITLE_REQUIRED')
        refs=row.get('evidence')
        if not isinstance(refs,list) or any(not isinstance(p,str) for p in refs):raise ValueError('READINESS_REFERENCES_INVALID')
        if status in ('implemented','verified') and not refs:raise ValueError('READINESS_EVIDENCE_REQUIRED')
        if status not in ('implemented','verified') and not row.get('remaining'):raise ValueError('READINESS_REMAINING_REQUIRED')
        for ref in refs:
            path=(ROOT/ref).resolve()
            if Path(ref).is_absolute() or not path.is_relative_to(ROOT) or not path.is_file():
                raise ValueError('READINESS_REFERENCE_UNAVAILABLE:'+ref)
    source=[r for r in rows if r['scope']=='source']
    if not source:raise ValueError('READINESS_SOURCE_REQUIRED')
    completed=sum(r['status']=='implemented' for r in source)
    percentage=round(100*completed/len(source),1)
    required=[r for r in source if r['trial_required']]
    operations=[r for r in rows if r['scope']=='operational']
    return {'source':{'completed':completed,'total':len(source),'remaining':len(source)-completed,
                      'percentage':percentage,'remaining_percentage':round(100-percentage,1)},
            'progress':{
                'partial':[r['id'] for r in source if r['status']=='partial'],
                'open':[r['id'] for r in source if r['status']=='open'],
                'trial_implemented':sum(r['status']=='implemented' for r in required),
                'trial_required':len(required),
                'operations_verified':sum(r['status']=='verified' for r in operations),
                'operations_total':len(operations)},
            'internal_trial_source_ready':bool(required) and all(r['status']=='implemented' for r in required),
            'declared_checklist_complete':completed==len(source) and bool(operations) and all(r['status']=='verified' for r in operations),
            # Existing source references and declared statuses cannot attest a live deployment.
            'production_verified':False,
            'operational_unverified':[r['id'] for r in operations if r['status']!='verified'],
            'optional_open':[r['id'] for r in rows if r['scope']=='optional' and r['status']!='implemented']}


def compare(previous, current):
    # Compare the same criteria even when new capabilities are added elsewhere.
    def indexed(data):
        evaluate(data)
        return {r['id']:r['status'] for r in data['criteria'] if r['scope']=='source'}
    old, new = indexed(previous), indexed(current)
    shared = sorted(old.keys() & new.keys())
    if not shared:
        raise ValueError('READINESS_NO_SHARED_CRITERIA')
    delta = sum((new[key]=='implemented') - (old[key]=='implemented') for key in shared)
    return {'shared':len(shared), 'percentage_point_change':round(100*delta/len(shared),1),
            'changes':[{'id':k,'before':old[k],'after':new[k]} for k in shared if old[k]!=new[k]],
            'added':sorted(new.keys()-old.keys()), 'removed':sorted(old.keys()-new.keys())}


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--inventory',type=Path,default=ROOT/'ops/plusx-readiness.json')
    parser.add_argument('--previous',type=Path,help='Compare matching source IDs with an earlier inventory')
    args=parser.parse_args()
    try:
        current=json.loads(args.inventory.read_text(encoding='utf-8'))
        result=evaluate(current)
        if args.previous:
            result['comparison']=compare(json.loads(args.previous.read_text(encoding='utf-8')),current)
    except (ValueError,OSError) as exc:parser.error(str(exc))
    print(json.dumps(result,ensure_ascii=False,indent=2))


if __name__=='__main__':main()
