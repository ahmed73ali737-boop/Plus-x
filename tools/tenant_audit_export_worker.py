#!/usr/bin/env python3
"""One bounded worker invocation, suitable for an operator-owned scheduler."""
import argparse
import os
import sys
import signal
from threading import Event
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from app.application import tenant_audit_exports as exports
from app.application.ports import persistence
from app.infrastructure.persistence.tables import make_engine
from app.infrastructure.persistence.tenant_audit_export_repository import SqlTenantAuditExports
from app.infrastructure.tenant_audit_artifacts import PrivateAuditArtifacts


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--database-url', default=os.environ.get('DATABASE_URL'))
    parser.add_argument('--artifact-root',required=True,help='Private 0700 directory, outside public media/web roots')
    parser.add_argument('--cleanup-expired',action='store_true',help='Explicitly remove artifacts only after their requested TTL')
    parser.add_argument('--loop',action='store_true',help='Poll every 5 seconds until SIGINT/SIGTERM; finish current job')
    args = parser.parse_args()
    if not args.database_url: parser.error('--database-url or DATABASE_URL is required')
    engine = make_engine(args.database_url)
    persistence.install(tenant_audit_exports=SqlTenantAuditExports())
    artifacts = PrivateAuditArtifacts(args.artifact_root)
    stopping = Event()
    for signum in (signal.SIGINT, signal.SIGTERM):
        signal.signal(signum,lambda *_:stopping.set())
    try:
        while not stopping.is_set():
            if args.cleanup_expired:
                print({'expired_jobs_cleaned':exports.cleanup(engine,artifacts)},flush=True)
            if not args.cleanup_expired or args.loop:
                job = exports.claim(engine)
                success = exports.build(engine,artifacts,job,heartbeat=engine.dialect.name=='postgresql') if job else None
                print({'job_id':job['id'] if job else None,'completed':success},flush=True)
            if not args.loop: break
            stopping.wait(5)
    finally:
        artifacts.close(); engine.dispose()


if __name__ == '__main__': main()
