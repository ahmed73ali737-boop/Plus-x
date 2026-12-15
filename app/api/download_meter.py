"""ASGI sends are server observations, never client receipts or charges."""
import logging
from anyio import CancelScope
from starlette.concurrency import run_in_threadpool
from starlette.responses import Response, StreamingResponse
from app.application.tenant_usage import finish_download


class Metered:
    def __init__(self, engine, ticket, *args, **kwargs):
        self.engine, self.ticket = engine, ticket
        super().__init__(*args, **kwargs)

    async def __call__(self, scope, receive, send):
        sent, ended = 0, False

        async def observe(message):
            nonlocal sent, ended
            await send(message)
            if message['type'] == 'http.response.body':
                sent += len(message.get('body', b''))
                ended = not message.get('more_body', False)

        try:
            await super().__call__(scope, receive, observe)
        finally:
            with CancelScope(shield=True):
                try:
                    await run_in_threadpool(finish_download, self.engine, self.ticket, sent, ended)
                except Exception:
                    logging.getLogger(__name__).error('download transfer measurement unavailable')


class FileDownload(Metered, Response):
    pass


class ExportDownload(Metered, StreamingResponse):
    pass
