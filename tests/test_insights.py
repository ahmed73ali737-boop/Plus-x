from app.server import create_app
from harness_support import app_client


def test_library_revision_and_account_isolation(tmp_path):
    app = create_app('sqlite:///'+str(tmp_path/'library.db'), origin='http://testserver', seed_demo=True)
    a, b = app.state.seed_credentials[:2]
    path = '/api/account/preferences'
    with app_client(app) as client:
        def login(user):
            res = client.post('/api/auth/login', json=user)
            return {'X-CSRF': res.json()['csrf'], 'Origin': 'http://testserver'}
        headers = login(a)
        defaults = client.get(path).json()
        item = dict(name='ملخص', source='overview', section='content', columns=['الاسم'])
        body = dict(report_library=dict(revision=0, items=[item]))
        assert client.put(path, json=body, headers=headers).json()['report_library']['revision'] == 1
        assert client.put(path, json=body, headers=headers).status_code == 409
        assert client.put(path, json={**defaults, 'theme':'dark'}, headers=headers).is_success
        headers = login(a)
        assert client.get(path).json()['report_library']['items'] == [item]
        body['report_library']['revision'] = 1
        item['rows'] = ['forbidden']
        assert client.put(path, json=body, headers=headers).status_code == 422
        body['report_library']['items'] = []
        assert client.put(path, json=body, headers=headers).json()['report_library']['revision'] == 2
        assert client.get(path).json()['theme'] == 'dark'
        login(b)
        assert 'report_library' not in client.get(path).json()
