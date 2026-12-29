"""python -m unittest account_companion.test_service. Only disposable databases."""
import io
import json
import os
import tempfile
import unittest
import uuid

from .service import Companion, MOUNT, GUIDE

DISPLAY = dict(size='120', color='blue', language='ar', font='serif', theme='night', motion=True)
ORIGIN = 'https://example.test'


class Accounts(unittest.TestCase):
    def setUp(self):
        self.directory = tempfile.TemporaryDirectory()
        self.addCleanup(self.directory.cleanup)
        self.db = os.getenv('COMPANION_TEST_DB') or self.directory.name+'/accounts.db'
        self.tenant = uuid.uuid4().hex
        self.operators = [(self.tenant,'service')]
        self.app = Companion(self.db, ORIGIN, operators=self.operators)

    def request(self, action='state', user='one', tenant=None, status=200, data=None, origin=ORIGIN):
        raw = json.dumps(data).encode()
        env = {'REQUEST_METHOD':'POST' if data is not None else 'GET', 'PATH_INFO':MOUNT+action,
               'HTTP_ORIGIN':origin, 'HTTP_X_COMPANION':'1', 'HTTP_X_VERIFIED_SUBJECT':'ignored',
               'CONTENT_TYPE':'application/json','CONTENT_LENGTH':str(len(raw)),
               'REMOTE_USER':user, 'COMPANION_TENANT':tenant or self.tenant,
               'wsgi.input':io.BytesIO(raw), 'wsgi.errors':io.StringIO()}
        result = []
        reply = b''.join(self.app(env, lambda s,h:result.append(int(s[:3]))))
        self.assertEqual(result, [status], env['wsgi.errors'].getvalue())
        return json.loads(reply)

    def test_auth_scope_and_concurrent_devices(self):
        self.request(user=None, status=401)
        self.request(origin='https://other.test', status=403)
        a = self.request()
        self.assertIsNone(a['display'])
        self.assertEqual(a['product'], GUIDE['name'][1])
        write = dict(viewer=a['viewer'], revision=0, display=DISPLAY)
        for bad in [dict(write, revision=True),dict(write, user='two'),
                    dict(write, display=dict(DISPLAY,desktop=True)),dict(write, display=dict(DISPLAY,size='0'))]:
            self.request('display',data=bad,status=400)
        self.request('display',data=write)
        self.app=Companion(self.db, ORIGIN, operators=self.operators)
        self.assertEqual(self.request()['display'], DISPLAY)
        self.assertIsNone(self.request(user='two')['display'])
        self.assertIsNone(self.request(tenant='unrelated-'+self.tenant)['display'])
        self.request('display',data=write,status=409)
        self.request('display',data=dict(write,revision=1),user='two',status=409)
        self.assertEqual(self.request('display',data=dict(write,revision=1))['revision'],2)

    def test_private_thread_and_agent(self):
        viewer=self.request()['viewer']
        other=self.request(user='two')['viewer']
        staff=self.request(user='service')['viewer']
        self.request('inbox',data=dict(viewer=viewer),status=403)
        data=dict(viewer=viewer,room=viewer,clientId=uuid.uuid4().hex,text='متى يبدأ الاشتراك؟')
        first=self.request('message',data=data)
        self.assertEqual(first,self.request('message',data=data))
        self.request('message',data=dict(data,text='different'),status=409)
        self.request('message',data=dict(data,text=''),status=400)
        self.request('history',user='two',data=dict(viewer=other,room=viewer),status=403)
        self.request('message',user='two',data=dict(data,viewer=other),status=403)
        self.assertEqual(self.request('inbox',user='service',data=dict(viewer=staff))['rooms'],[viewer])
        self.request('message',user='service',data=dict(data,clientId=uuid.uuid4().hex,viewer=staff,text='راجع الباقة'))
        thread=self.request('history',data=dict(viewer=viewer,room=viewer))['items']
        self.assertEqual([m['support'] for m in thread],[False,True])
        self.assertEqual(thread[-1]['text'],'راجع الباقة')
        self.request('ask',data=dict(viewer=viewer,text='help',language='en'),status=503)
        self.assertEqual(len(self.request('history',data=dict(viewer=viewer,room=viewer))['items']),2)

    def test_operator_tenant(self):
        other='tenant-'+self.tenant
        room=self.request(tenant=other)['viewer']
        staff=self.request(user='service')['viewer']
        self.request('history',user='service',data=dict(viewer=staff,room=room),status=403)
        self.assertFalse(self.request(user='service',tenant=other)['staff'])

    def test_one_database_multiple_sites(self):
        a=self.request()
        self.app=Companion(self.db,ORIGIN,guide=dict(GUIDE,name=['اختبار','temporary-'+uuid.uuid4().hex]))
        self.assertNotEqual(a['viewer'],self.request()['viewer'])

    def test_native_identity_contract(self):
        from unittest.mock import patch
        from .service import Failure, NativeAccount
        path, account, tenant = GUIDE['identity']
        native = NativeAccount('http://127.0.0.1', GUIDE['identity'])
        with self.assertRaises(Failure):
            native({'HTTP_X_VERIFIED_SUBJECT': 'untrusted'})
        source = {}
        def set_field(field, value):
            target = source
            *parts, last = field.split('.')
            for part in parts:
                target = target.setdefault(part, {})
            target[last] = value
        set_field(account, 27)
        if tenant:
            set_field(tenant, 'dept')
        env = {'HTTP_COOKIE': 'session=test', 'HTTP_X_VERIFIED_SUBJECT': 'ignored'}
        with patch('account_companion.service.HTTPConnection') as http:
            conn = http.return_value
            response = conn.getresponse.return_value
            response.status = 200
            response.read.return_value = json.dumps(source).encode()
            self.assertEqual(native(env), ('dept' if tenant else 'global', '27'))
            self.assertEqual(conn.request.call_args.args, ('GET', path))
            self.assertNotIn('X-Verified-Subject', conn.request.call_args.kwargs['headers'])
            for status, payload in [(302, source), (403, source), (200, {}), (200, dict(source, authenticated=False))]:
                response.status = status
                response.read.return_value = json.dumps(payload).encode()
                with self.assertRaises(Failure):
                    native(env)
            if tenant:
                set_field(tenant, None)
                response.read.return_value = json.dumps(source).encode()
                with self.assertRaises(Failure):
                    native(env)

    def test_exact_guide_and_privacy_answers(self):
        from .model import Advisor
        advisor = Advisor(GUIDE, 'unused-for-exact-titles')
        self.assertTrue(GUIDE['faq'])
        for index, language in enumerate(('ar', 'en')):
            result = advisor.answer(GUIDE['quick'][index], language)
            self.assertEqual(result['target'], 'guide')
            self.assertEqual(result['answer'], GUIDE['start'][index])
        self.assertIn('موظفو الدعم', advisor.answer('أين تُحفظ المحادثة؟', 'ar')['answer'])
        self.assertIn('authorized staff', advisor.answer('Where is the chat saved?', 'en')['answer'])
        self.assertEqual(advisor.answer('How do I sync my display?', 'en')['target'], 'cloud')
        self.assertIsNone(advisor.llm)
