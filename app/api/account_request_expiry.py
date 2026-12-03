"""Expire account requests before an operational HTTP transaction acquires scope."""
from fastapi import Depends
from app.application import account_requests


def account_request_expiry(engine):
    def expire_before_operation():
        # Complete and release request/legacy-row locks before identify or tenant
        # authorization. Never move this batch into the route's transaction.
        with engine.begin() as tx:
            account_requests.expire_pending(tx)
    return Depends(expire_before_operation)
