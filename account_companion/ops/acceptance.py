"""After start: python account_companion/ops/acceptance.py. Only the private socket, no customer data."""
import http.client
import json
import socket
import sys
from pathlib import Path


class Private(http.client.HTTPConnection):
    def connect(self):
        self.sock = socket.socket(socket.AF_UNIX, socket.SOCK_STREAM)
        self.sock.settimeout(90)
        self.sock.connect(str(path))


def expect(route, code):
    client = Private('localhost')
    try:
        client.request('GET', route, headers={'X-Companion': '1'})
        response = client.getresponse()
        if response.status != code or 'no-store' not in response.getheader('Cache-Control', ''):
            raise SystemExit('Unexpected status or cache policy for '+route)
        return response.read(200000)
    finally:
        client.close()


if __name__ == '__main__':
    path = Path(sys.argv[1]) if len(sys.argv) == 2 else Path('/run/companion00/service.sock')
    expect('/internal/ready', 204)
    script = expect('/_companion/v1/client.mjs', 200)
    if b'export function connect' not in script:
        raise SystemExit('Client module is missing')
    error = json.loads(expect('/_companion/v1/state', 401))
    if error != {'status': 401}:
        raise SystemExit('Unexpected guest response')
    print('companion00 ready on private socket. Client loaded. Anonymous request refused.')
