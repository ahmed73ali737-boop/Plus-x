"""Mixin for device operations; callers hold tenant then device row locks."""
from sqlalchemy import select, insert, update
from app.infrastructure.persistence.device_acceptance_tables import device_acceptance as state, device_operation_requests as requests

class SqlDeviceAcceptance:
    def acceptance_state(self, tx, device_id):
        row = tx.execute(select(state).where(state.c.device_id == device_id)).mappings().first()
        return dict(row) if row else {'device_id':device_id,'revision':0,'generation':0,'evidence':None}

    def acceptance_save(self, tx, row):
        exists = tx.execute(select(state.c.device_id).where(state.c.device_id == row['device_id'])).first()
        if exists:
            tx.execute(update(state).where(state.c.device_id == row['device_id']).values(**row))
        else:
            tx.execute(insert(state).values(**row))

    def invalidate_acceptance(self, tx, device_id):
        row = self.acceptance_state(tx, device_id)
        self.acceptance_save(tx, {**row,'revision':row['revision']+1,'generation':row['generation']+1})

    def acceptance_request(self, tx, device_id, key):
        row = tx.execute(select(requests).where(requests.c.device_id == device_id, requests.c.request_key == key)).mappings().first()
        return dict(row) if row else None

    def acceptance_add_request(self, tx, row):
        tx.execute(insert(requests).values(**row))
