"""Readiness percentages must retain an explicit denominator and operational blockers."""
from pathlib import Path
import importlib.util
import pytest


def load_module():
    path=Path('tools/readiness_report.py')
    assert path.is_file(),'Readiness evaluator is missing'
    spec=importlib.util.spec_from_file_location('readiness_report',path)
    module=importlib.util.module_from_spec(spec);spec.loader.exec_module(module)
    return module


def item(ident,scope='source',status='implemented',required=False):
    return {'id':ident,'scope':scope,'status':status,'trial_required':required,'title':'criterion',
            'evidence':['tests/test_readiness_report.py'] if status=='implemented' else [],'remaining':'follow-up' if status!='implemented' else ''}


def test_percentage_counts_partial_as_remaining_and_never_promotes_deployment():
    evaluate=load_module().evaluate
    result=evaluate({'criteria':[item('a',required=True),item('b',status='partial'),item('c',status='open'),
                    item('d',scope='operational',status='unverified'),item('e',scope='optional',status='open')]})
    assert result['source']=={'completed':1,'total':3,'remaining':2,'percentage':33.3,'remaining_percentage':66.7}
    assert result['internal_trial_source_ready'] is True
    assert result['production_verified'] is False
    assert result['operational_unverified']==['d']
    assert result['optional_open']==['e']


def test_unknown_states_duplicate_ids_and_missing_evidence_are_rejected():
    evaluate=load_module().evaluate
    for rows in ([item('a'),item('a')],[item('a',status='probably')],
                 [{**item('a'),'evidence':[]}],[item('a',scope='guess')]):
        with pytest.raises(ValueError):evaluate({'criteria':rows})
    assert evaluate({'criteria':[item('a',status='partial',required=True)]})['internal_trial_source_ready'] is False


def test_checked_in_inventory_has_real_references_and_open_items():
    import json
    module=load_module();path=Path('ops/plusx-readiness.json')
    assert path.is_file(),'Readiness inventory is missing'
    data=json.loads(path.read_text());result=module.evaluate(data)
    assert result['source']['total']>=40
    assert 0<result['source']['remaining']<result['source']['total']
    assert result['production_verified'] is False
    for row in data['criteria']:
        assert row['title']
        if row['status']!='implemented':assert row['remaining']
        for reference in row['evidence']:assert Path(reference).is_file(),(row['id'],reference)


def test_declared_verified_rows_never_attest_production():
    evaluate=load_module().evaluate
    operational={**item('ops',scope='operational',status='verified'),'evidence':['tests/test_readiness_report.py']}
    result=evaluate({'criteria':[item('source',required=True),operational]})
    assert result['production_verified'] is False
    assert result['declared_checklist_complete'] is True


def test_inventory_retains_known_unfinished_backlog():
    import json
    rows={r['id']:r for r in json.loads(Path('ops/plusx-readiness.json').read_text())['criteria']}
    for ident in ('lost_owner_recovery','chat_moderation','unsubscribed_policy','tax_invoice_policy'):
        assert ident in rows,ident
        assert rows[ident]['scope']=='source' and rows[ident]['status']!='implemented'


def test_channel_cost_completion_retains_manual_evidence_limits():
    import json
    rows={r['id']:r for r in json.loads(Path('ops/plusx-readiness.json').read_text())['criteria']}
    cost=rows['channel_cost_reconciliation']
    assert cost['scope']=='source' and cost['status']=='implemented'
    assert 'tests/test_tenant_channel_costs.py' in cost['evidence']
    assert 'tests/browser_tenant_channel_costs.py' in cost['evidence']
    assert load_module().evaluate({'criteria':list(rows.values())})['production_verified'] is False
