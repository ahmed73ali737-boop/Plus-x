import json
import pytest

from tools.link_planner import snapshot, compile_plan, load
from tools.storage_review import review, apportion


@pytest.fixture
def scope(tmp_path):
    roots = [tmp_path / s for s in ('first', 'second')]
    for root in roots:
        root.mkdir()
    asset = roots[0] / 'source'
    asset.write_bytes(b'x' * 9000)
    (roots[1] / 'link').hardlink_to(asset)
    (roots[0] / 'independent').write_bytes(b'local')
    return [dict(root=str(p), tenant_id=owner, category='media')
            for p, owner in zip(roots, ['b', 'a'], strict=True)]


def draft(scope):
    state = snapshot(scope)
    return dict(schema=state['schema'], snapshot=state['snapshot'], weights=[{'a':'2','b':'1'}])


def test_compiled_manifest_exact_accounting(scope):
    state = snapshot(scope)
    spec, totals = compile_plan(scope, draft(scope))
    result = review(**spec)
    assert not result['requires_review'] and result['proposed_bytes']==totals
    share = apportion(int(state['pools'][0]['allocated_bytes']), {'a':2, 'b':1})
    assert totals['a']==share['a'] and totals['b']==share['b']+int(state['base']['b'])
    assert sum(totals.values())==int(state['total'])
    assert result['financial_effect']=='none' and result['deleted_files']==0


@pytest.mark.parametrize('weights', [[],[{}],[{'a':'1'}],[{'a':'1','b':'1','c':'1'}],
                                     [{'a':'1','b':True}],[{'a':'1','b':'0'}],[{'a':'1000000001','b':'1'}]])
def test_reject_changed_owners_and_invalid_weights(scope, weights):
    with pytest.raises(ValueError):
        compile_plan(scope, dict(draft(scope),weights=weights))


def test_reject_alias_rename_even_if_totals_match(scope,tmp_path):
    old = draft(scope)
    (tmp_path/'second/link').rename(tmp_path/'second/new')
    with pytest.raises(ValueError):
        compile_plan(scope,old)


def test_no_inference_for_uncovered_or_conflicting_links(scope,tmp_path):
    for bad in (scope[:1], [scope[0],dict(scope[1],category='chat')],
                [scope[0],dict(scope[1],tenant_id=None)]):
        with pytest.raises(ValueError):
            snapshot(bad)
    (tmp_path/'outside').hardlink_to(tmp_path/'first/source')
    with pytest.raises(ValueError):
        snapshot(scope)


def test_reject_duplicate_keys_and_excess_input(tmp_path):
    data = tmp_path/'input'
    for text in ('{"weights":{"a":"1","a":"2"}}',' '*1048576+'{}'):
        data.write_text(text)
        with pytest.raises(ValueError):
            load(data)
