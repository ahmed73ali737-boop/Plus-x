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
        return sorted(k for k,v in self.entries.items() if isinstance(v,dict) and
            v.get('tenant_id')==tenant_id and channel in v.get('channels',[]) and self._valid(v))

    def _valid(self, item):
        try:
            url=urlsplit(item['url']); address=ipaddress.ip_address(item['ip'])
            local=self.allow_local_test and address.is_loopback and url.scheme=='http'
            return bool((url.scheme=='https' and address.is_global or local) and url.hostname and
                not url.username and not url.password and not url.query and not url.fragment and
                url.path=='/v1/notifications' and re.fullmatch('[A-Z][A-Z0-9_]{0,100}',item['token_env']) and
                os.environ.get(item['token_env']))
        except (KeyError,TypeError,ValueError):
            return False

    def deliver(self, row, destination):
        if row['provider_ref'] not in self.available(row['tenant_id'],row['channel']):
            return 'unconfigured'
        item=self.entries[row['provider_ref']]; url=urlsplit(item['url'])
        # Connect to the provisioned literal address, never resolve tenant-controlled DNS.
        conn=http.client.HTTPConnection(item['ip'],url.port or (443 if url.scheme=='https' else 80),timeout=3)
        sockets=[]
        started=time.monotonic()
        def expire():
            try:
                if sockets: sockets[-1].shutdown(socket.SHUT_RDWR)
            except OSError:
                pass
        deadline=threading.Timer(5,expire)
        deadline.daemon=True
        deadline.start()
        try:
            conn.connect()
            sockets.append(conn.sock)
            conn.sock.settimeout(max(0.01,min(3,5-(time.monotonic()-started))))
            if url.scheme=='https':
                conn.sock=ssl.create_default_context().wrap_socket(conn.sock,server_hostname=url.hostname)
                sockets.append(conn.sock)
            if time.monotonic()-started>=5: return 'unknown'
            payload=json.dumps({'version':1,'idempotency_key':row['id'],'channel':row['channel'],
                'recipient':destination,'notification':{'tenant_id':row['tenant_id'],
                'room_id':row['room_id'],'message_id':row['message_id']}}).encode()
            conn.request('POST',url.path,body=payload,headers={'Host':url.netloc,
                'Authorization':'Bearer '+os.environ[item['token_env']], 'Content-Type':'application/json',
                'Idempotency-Key':row['id']})
            response=conn.getresponse(); raw=response.read(4097)
            if len(raw)>4096 or response.status not in (200,202):
                return 'unknown'
            result=json.loads(raw)
            if result.get('version')!=1 or result.get('idempotency_key')!=row['id']:
                return 'unknown'
            return result.get('status') if result.get('status') in ('accepted','rejected') else 'unknown'
        except Exception:
            # A lost acknowledgement must never be labeled delivery failure or success.
            return 'unknown'
        finally:
            deadline.cancel()
            conn.close()
