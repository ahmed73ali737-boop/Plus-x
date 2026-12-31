"""Failure checks for the opt-in physical restore. No server needed."""
import pytest

from tools import rehearse_postgres_pitr as pitr


def test_recovery_requires_promoted_target_and_complete_application_state():
    expected = {'px_sites': {'rows': 1, 'sha256': 'before'}, 'px_checkins': {'rows': 100}}
    pitr.confirm_recovery(expected, expected, 1, True, True)
    for actual, revision, replayed, promoted, reason in (
        (expected, 1, True, False, 'RECOVERY_NOT_PROMOTED'),
        (expected, 1, False, True, 'RESTORE_POINT_NOT_REPLAYED'),
        (expected, 2, True, True, 'POST_TARGET_WRITE_PRESENT'),
        ({**expected, 'px_sites': {'rows': 1, 'sha256': 'changed'}}, 1, True, True,
         'RESTORED_APPLICATION_STATE_MISMATCH'),
        ({'px_sites': expected['px_sites']}, 1, True, True, 'RESTORED_APPLICATION_STATE_MISMATCH'),
    ):
        with pytest.raises(RuntimeError, match=reason):
            pitr.confirm_recovery(expected, actual, revision, replayed, promoted)
    with pytest.raises(RuntimeError, match='RESTORED_APPLICATION_STATE_MISMATCH'):
        pitr.confirm_recovery({}, {}, 1, True, True)


def test_rehearsal_rejects_missing_replay_or_inconsistent_ledger():
    operations = {name: {'operation_ms': {'count': 2}}
                  for name in ('invite', 'rsvp', 'pass', 'lookup', 'entry', 'replay')}
    complete = dict(status='passed', ledger_matches=True, error_rate=0, completed_journeys=2,
                    operations=operations)
    pitr.validate_workload(complete, 2)
    for change in (dict(ledger_matches=False), dict(status='failed'), dict(error_rate=.01),
                   dict(completed_journeys=1), dict(operations={k: v for k, v in operations.items() if k != 'replay'}),
                   dict(operations={**operations, 'entry': {'operation_ms': {'count': 1}}})):
        with pytest.raises(RuntimeError, match='INCOMPLETE_BENCHMARK_OR_LEDGER'):
            pitr.validate_workload({**complete, **change}, 2)


def test_source_evidence_binds_sql_and_workload(monkeypatch, tmp_path):
    from app.core import migrations

    monkeypatch.setattr(pitr, 'ROOT', tmp_path)
    monkeypatch.setattr(pitr, '__file__', str(tmp_path / 'tools/rehearse_postgres_pitr.py'))
    sql = tmp_path / 'ops/one.sql'
    scenario = tmp_path / 'tests/postgres_mixed_load.py'
    monkeypatch.setattr(migrations, 'MIGRATION_PATHS', (sql,))
    for source in (sql, scenario, tmp_path / 'tools/migrate_postgres.py', tmp_path / 'tools/upgrade_inventory.py',
                   tmp_path / 'tools/rehearse_postgres_pitr.py', tmp_path / 'app/application/example.py'):
        source.parent.mkdir(parents=True, exist_ok=True)
        source.write_text('before')
    before = pitr.source_digest()
    assert before['files'] == 6
    assert pitr.source_digest() == before
    sql.write_text('after')
    assert pitr.source_digest() != before
    sql.write_text('before')
    scenario.write_text('after')
    assert pitr.source_digest() != before
