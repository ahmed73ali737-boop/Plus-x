"""Registration receipts and event views do not disclose another event's profile."""
from uuid import uuid4
import pytest
from test_tenant_audit import app, actors


@pytest.mark.parametrize('channel',['register','sync','staff'])
def test_new_event_receipt_never_discloses_existing_global_phone(app,actors,channel):
    (admin,_),_,_=actors
    receipts=[]
    for name in ['Alpha','Beta']:
        slug='profile-'+uuid4().hex
        created=admin.post('/api/admin/sites',json={'kind':'event','parent_id':'platform','slug':slug,'title':name})
        assert created.is_success,created.text
        ident=created.json()['id']
        assert admin.post('/api/admin/sites/'+ident+'/publish',json={'draft_rev':1}).is_success
        body={'phone':'+967777501777','name':name,'consent':True}
        if channel=='staff':
            response=admin.post('/api/admin/events/'+ident+'/guests',json=body)
            assert response.is_success,response.text
            result=response.json()
        else:
            if channel=='sync':
                response=admin.post('/api/public/events/'+slug+'/guests/sync',json={'items':[{'client_id':uuid4().hex,**body}]})
            else:
                response=admin.post('/api/public/events/'+slug+'/guests/register',json=body)
            assert response.is_success,response.text
            result=response.json()['receipts'][0] if channel=='sync' else response.json()
            assert 'name' not in result and 'phone' not in result
        assert result['created'] is True,'receipt must describe this event, not global phone existence'
        receipts.append(result['guest_number'])
        rows=admin.get('/api/admin/events/'+ident+'/guests').json()['guests']
        assert rows[0]['name']==name
    assert receipts[0]!=receipts[1]
