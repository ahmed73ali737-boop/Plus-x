"""Provisioned v1 relay; no tenant URL, secret or destination input is accepted."""
import http.client
import ipaddress
import json
import os
import re
import ssl
import socket
import threading
import time
from urllib.parse import urlsplit

class RelayRegistry:
    def __init__(self, entries=None, verified_emails=None, *, allow_local_test=False):
        self.entries=entries if isinstance(entries,dict) else {}
        self.verified_emails=verified_emails if isinstance(verified_emails,dict) else {}
        self.allow_local_test=allow_local_test

    @classmethod
    def from_env(cls):
        # Operator-only configuration. Never serialized into API responses.
        try:
            return cls(json.loads(os.environ.get('PX_CHANNEL_RELAYS','{}')),
                       json.loads(os.environ.get('PX_CHANNEL_VERIFIED_EMAILS','{}')))
        except (ValueError,TypeError):
            return cls()

    def available(self, tenant_id, channel):
        return sorted(k for k,v in self.entries.items() if isinstance(k,str) and isinstance(v,dict) and
            v.get('tenant_id')==tenant_id and isinstance(v.get('channels'),list) and channel in v['channels'] and self._valid(v))

    def _valid(self, item, *, event=False):
        try:
            if (not isinstance(item.get('url'),str) or not isinstance(item.get('ip'),str) or
                not isinstance(item.get('channels'),list) or not item['channels'] or
                any(not isinstance(ch,str) or ch not in ('email','sms','whatsapp') for ch in item['channels'])):return False
            url=urlsplit(item['url']);address=ipaddress.ip_address(item['ip']);port=url.port
            if port is not None and not 1<=port<=65535:return False
            local=self.allow_local_test and address.is_loopback and url.scheme=='http'
            return bool((url.scheme=='https' and address.is_global or local) and url.hostname and
                not url.username and not url.password and not url.query and not url.fragment and
                url.path==('/v2/notifications' if event else '/v1/notifications') and
                (not event or type(item.get('version')) is int and item['version']==2) and
                isinstance(item.get('token_env'),str) and re.fullmatch('[A-Z][A-Z0-9_]{0,100}',item['token_env']) and
                os.environ.get(item['token_env']))
        except (KeyError,TypeError,ValueError,AttributeError):return False

    def event_templates(self, tenant_id, channel):
        from app.domain.tenant_event_channels import REFERENCE
        result={}
        for key,item in self.entries.items():
            if (not isinstance(key,str) or not REFERENCE.fullmatch(key) or not isinstance(item,dict) or
                item.get('tenant_id')!=tenant_id or not isinstance(item.get('channels'),list) or
                channel not in item['channels'] or not self._valid(item,event=True)):
                continue
            templates=item.get('event_templates')
            if isinstance(templates,list) and 0<len(templates)<=100 and all(isinstance(v,str) and REFERENCE.fullmatch(v) for v in templates):
                result[key]=sorted(set(templates))
        return result

    def deliver_event(self, row, destination):
        if row['template_ref'] not in self.event_templates(row['tenant_id'],row['channel']).get(row['provider_ref'],[]):
            return {'status':'unconfigured','receipt_ref':None}
        payload={'version':2,'idempotency_key':row['id'],'channel':row['channel'],'recipient':destination,
            'notification':{k:row[k] for k in ('tenant_id','notification_id','category','kind','target_id','template_ref')}}
        return self._transmit(self.entries[row['provider_ref']],payload)

    def receipt_event(self, row, receipt_ref):
        if row['template_ref'] not in self.event_templates(row['tenant_id'],row['channel']).get(row['provider_ref'],[]):
            return {'status':'unconfigured','receipt_ref':None}
        return self._transmit(self.entries[row['provider_ref']],{'version':2,'operation':'receipt',
            'idempotency_key':row['id'],'receipt_ref':receipt_ref,'tenant_id':row['tenant_id']})

    def deliver(self, row, destination):
        if row['provider_ref'] not in self.available(row['tenant_id'],row['channel']):
            return 'unconfigured'
        payload={'version':1,'idempotency_key':row['id'],'channel':row['channel'],
            'recipient':destination,'notification':{'tenant_id':row['tenant_id'],
            'room_id':row['room_id'],'message_id':row['message_id']}}
        return self._transmit(self.entries[row['provider_ref']],payload)['status']

    def _transmit(self, item, payload):
        url=urlsplit(item['url']);unknown={'status':'unknown','receipt_ref':None}
        # Literal operator-provisioned address; five-second total transport deadline.
        conn=http.client.HTTPConnection(item['ip'],url.port or (443 if url.scheme=='https' else 80),timeout=3)
        sockets=[]
        started=time.monotonic()
        def expire():
            try:
                if sockets:sockets[-1].shutdown(socket.SHUT_RDWR)
            except OSError:pass
        deadline=threading.Timer(5,expire);deadline.daemon=True;deadline.start()
        try:
            conn.connect();sockets.append(conn.sock)
            conn.sock.settimeout(max(0.01,min(3,5-(time.monotonic()-started))))
            if url.scheme=='https':
                conn.sock=ssl.create_default_context().wrap_socket(conn.sock,server_hostname=url.hostname)
                sockets.append(conn.sock)
            if time.monotonic()-started>=5:return unknown
            conn.request('POST',url.path,body=json.dumps(payload).encode(),headers={'Host':url.netloc,
                'Authorization':'Bearer '+os.environ[item['token_env']],'Content-Type':'application/json',
                'Idempotency-Key':payload['idempotency_key']})
            response=conn.getresponse();raw=response.read(4097)
            if len(raw)>4096 or response.status not in (200,202):return unknown
            result=json.loads(raw)
            receipt_query=payload.get('operation')=='receipt'
            allowed=('delivered','undeliverable','pending') if receipt_query else ('accepted','rejected')
            if (not isinstance(result,dict) or result.get('version')!=payload['version'] or
                result.get('idempotency_key')!=payload['idempotency_key'] or result.get('status') not in allowed):
                return unknown
            receipt=result.get('receipt_ref') if payload['version']==2 else None
            if receipt_query:
                return {'status':result['status'],'receipt_ref':receipt} if receipt==payload['receipt_ref'] else unknown
            if payload['version']==2 and result['status']=='accepted' and (not isinstance(receipt,str) or
                re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.:/-]{0,159}',receipt) is None):return unknown
            return {'status':result['status'],'receipt_ref':receipt if result['status']=='accepted' else None}
        except Exception:
            # Lost acknowledgement is never promoted to delivered or definite failure.
            return unknown
        finally:
            deadline.cancel();conn.close()
