"""Local production entry point contract. No live connection or model download."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from . import production as prod
from .service import DDL, GUIDE


class ReleaseConfiguration(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name)
        self.credentials = root
        self.model = root / 'model.gguf'
        self.model.write_bytes(b'GGUFformat-check-only')
        self.env = dict(COMPANION_MODEL=str(self.model), COMPANION_ORIGIN='https://site.test',
                        COMPANION_UPSTREAM='http://127.0.0.1:4125', CREDENTIALS_DIRECTORY=str(root),
                        COMPANION_MODEL_SHA256=hashlib.sha256(self.model.read_bytes()).hexdigest())
        (root / 'operators').write_text(json.dumps([['global', 'agent']]))
        self.dsn = 'postgresql://' + prod.ROLE + '@127.0.0.1:5432/' + prod.NAME
        (root / 'database').write_text(self.dsn)

    def test_production_guards(self):
        try:
            import psycopg
        except ImportError:
            self.skipTest('Install the PostgreSQL dependency')
        dsn, origin, auth, operators, model = prod.settings(self.env)
        self.assertEqual(dsn, self.dsn)
        self.assertEqual(auth.path, GUIDE['identity'][0])
        self.assertEqual(operators, [['global', 'agent']])
        for bad in ('http://site.test', 'https://site.test/path', 'https://app.invalid', 'https://user@site.test'):
            with self.assertRaises(ValueError):
                prod.settings(dict(self.env, COMPANION_ORIGIN=bad))
        remote = self.dsn.replace('127.0.0.1', 'db.test')
        self.assertTrue(prod.connection(remote + '?sslmode=verify-full'))
        for bad in (remote, remote + '?sslmode=require', self.dsn + '?options=extra',
                    self.dsn.replace(prod.ROLE, 'postgres'), self.dsn+'2'):
            with self.assertRaises(ValueError):
                prod.connection(bad)

    def test_reject_invalid_operator_or_model(self):
        self.model.write_bytes(b'GGUFmodified')
        with self.assertRaisesRegex(ValueError, 'model file'):
            prod.settings(self.env)
        (self.credentials / 'operators').write_text('[]')
        with self.assertRaisesRegex(ValueError, 'operators'):
            prod.settings(self.env)

    def test_database_install_matches_service(self):
        sql = (Path(__file__).parent / 'ops' / 'postgres.sql').read_text()
        for statement in DDL:
            self.assertIn(statement.replace('id INTEGER PRIMARY KEY', 'id BIGSERIAL PRIMARY KEY'), sql)
        self.assertIn('GRANT SELECT, INSERT ON companion_messages TO ' + prod.ROLE, sql)

    def test_startup_errors_do_not_print_credentials(self):
        with patch.object(prod, 'settings', side_effect=ValueError('sensitive data')):
            with self.assertRaises(RuntimeError) as err:
                prod.create_app()
            self.assertNotIn('sensitive data', str(err.exception))
