"""Composition regression checks using the real engine/auth, optionally PostgreSQL."""
from sqlalchemy import select, func
from test_tenant_ownership import app, setup_space
from app.infrastructure.persistence.resource_ownership_tables import resource_cutover


def test_authenticated_ownership_snapshot_and_fingerprint_revalidation(app):
    owner, _, member, _, _, _, tenant_path, _ = setup_space(app)
    tid=tenant_path.rsplit('/',1)[1]
    base='/api/admin/tenant-ownership-setup'
    response=owner.get(base)
    assert response.status_code==200,response.text
    inventory=response.json()
    assert inventory['mode']=='prepare_only'
    assert member.get(base).status_code==403
    assignments=[]
    for group in inventory['components']:
        for bucket,kind in [('event_ids','event'),('agency_ids','agency'),('organization_ids','organization')]:
            assignments.extend({'kind':kind,'id':identifier,'tenant_id':tid} for identifier in group[bucket])
    plan={'schema':'plusx.tenant-ownership-plan/1','assignments':assignments}
    result=owner.post(base+'/validate',json={'plan':plan})
    assert result.status_code==200,result.text
    checked=result.json()
    assert checked['report']['valid'],checked
    body={'plan':checked['plan'],'expected_fingerprint':checked['report']['snapshot_plan_sha256']}
    assert owner.post(base+'/export',json=body).status_code==200
    assert owner.post(base+'/export',json={**body,'expected_fingerprint':'stale'}).status_code==409
    with app.state.engine.connect() as tx:
        assert tx.execute(select(func.count()).select_from(resource_cutover)).scalar()==0
