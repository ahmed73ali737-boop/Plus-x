import json
import sys

import pytest

from tools import backup_planner as planner
from tools.backup_capacity import policy, reserved_archive


def draft(root, current=None):
    state=planner.snapshot(root,['a','b'],current)
    return dict(schema=state['schema'],snapshot=state['snapshot'],reserve='1048576',
                limits={'a':'524288','b':'524288'},weights={'a':'1','b':'1'})


def test_round_trip_pinned_policy_accepts_one_archive(tmp_path,monkeypatch):
    root=tmp_path/'backups'
    root.mkdir()
    plan=draft(root)
    spec=planner.compile_plan(root,['b','a'],plan)
    target=tmp_path/'approved.json'
    planner.write_new(target,spec,root)
    monkeypatch.setenv('PX_BACKUP_BUDGET_FILE',str(target))
    archive=root/'one.zip'
    assert policy(archive)==json.loads(spec)
    with reserved_archive(archive) as (staged,reserve):
        assert reserve==1048576
        staged.write_bytes(b'x'*8192)
    assert archive.read_bytes()==b'x'*8192
    with pytest.raises(ValueError,match='stale'):
        planner.compile_plan(root,['a','b'],plan)
    with pytest.raises(FileExistsError):
        planner.write_new(target,b'bad',root)
    assert target.read_bytes()==spec
    with pytest.raises(ValueError):
        planner.write_new(root/'other',spec,root)


def test_import_and_reject_changed_baseline(tmp_path):
    root=tmp_path/'private'
    root.mkdir()
    current=tmp_path/'current'
    spec=planner.compile_plan(root,['a','b'],draft(root))
    current.write_bytes(spec)
    state=planner.snapshot(root,['a','b'],current)
    assert state['current']['reserve']=='1048576'
    assert str(root) not in json.dumps(state)
    pending=draft(root,current)
    assert planner.compile_plan(root,['a','b'],pending,current)==spec
    with pytest.raises(ValueError):
        planner.snapshot(root,['a'],current)
    current.write_text(json.dumps(dict(json.loads(spec),reserve_bytes=8192)))
    for path in (current,None):
        with pytest.raises(ValueError):
            planner.compile_plan(root,['a','b'],pending,path)


def test_reject_ambiguous_inputs_and_overage(tmp_path):
    for ids in [[],['a','a'],['bad<id>'],['a'*65]]:
        with pytest.raises(ValueError):
            planner.snapshot(tmp_path,ids)
    plan=draft(tmp_path)
    for change in [dict(extra=1),dict(weights={'a':'1'}),dict(limits={'a':'1','c':'1'}),
                   dict(schema='unknown'),dict(weights={'a':'1','b':'0'}),
                   *[dict(reserve=n) for n in [True,0,'0','1e5','-1','٠١','01',str(2**63)]]]:
        with pytest.raises(ValueError):
            planner.compile_plan(tmp_path,['a','b'],dict(plan,**change))
    with pytest.raises(RuntimeError,match='CAPACITY_EXCEEDED'):
        planner.compile_plan(tmp_path,['a','b'],dict(plan,reserve='1048577'))
    (tmp_path/'.px-reserved').mkdir()
    with pytest.raises(ValueError):
        planner.snapshot(tmp_path,['a'])


def test_cli_duplicate_fields_no_policy(tmp_path,monkeypatch):
    root=tmp_path/'empty'
    root.mkdir()
    source=tmp_path/'draft'
    output=tmp_path/'new.json'
    source.write_text('{"schema":0,"schema":1}')
    monkeypatch.setattr(sys,'argv',['backup_planner',str(root),str(output),'--tenant','a','--draft',str(source)])
    with pytest.raises(SystemExit) as err:
        planner.main()
    assert err.value.code==2 and not output.exists()
