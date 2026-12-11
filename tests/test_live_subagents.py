"""Live delegate_task subagents are listed per profile from a synthetic state.db."""
import importlib.util
import json
import os
from pathlib import Path
import sqlite3
import tempfile
import time
import types
import unittest
from unittest.mock import patch

try:
    import hermes_constants  # noqa: F401
    import gateway.status  # noqa: F401
    HERMES_AVAILABLE = True
except ImportError:  # pragma: no cover
    HERMES_AVAILABLE = False

REPO = Path(__file__).resolve().parents[1]


def load_module():
    spec = importlib.util.spec_from_file_location('synthetic_subagents', REPO / 'dashboard/plugin_api.py')
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


@unittest.skipUnless(HERMES_AVAILABLE, 'needs a Hermes checkout')
class LiveSubagentsTest(unittest.TestCase):
    def test_lists_running_goals_and_marks_profile_busy(self):
        with tempfile.TemporaryDirectory(prefix='office-subagents-') as tmp:
            root = Path(tmp)
            (root / 'profiles' / 'dev').mkdir(parents=True)
            db = sqlite3.connect(root / 'profiles' / 'dev' / 'state.db')
            db.execute('CREATE TABLE sessions (id TEXT, started_at REAL, ended_at REAL, last_activity_at REAL, '
                       'input_tokens INTEGER, output_tokens INTEGER, actual_cost_usd REAL, estimated_cost_usd REAL)')
            db.execute('CREATE TABLE async_delegations (delegation_id TEXT, state TEXT, dispatched_at REAL, '
                       'completed_at REAL, task_json TEXT, owner_pid INTEGER)')
            now = time.time()
            batch = {'tasks': [{'goal': '[dev] Pesquisar preços'}, {'goal': 'Montar   planilha'}]}
            db.executemany('INSERT INTO async_delegations VALUES (?,?,?,?,?,?)', [
                ('live', 'running', now - 30, None, json.dumps(batch), os.getpid()),
                ('orphan', 'running', now - 20, None, json.dumps({'goal': 'dead owner'}), 2 ** 22 + 7),
                ('done', 'completed', now - 90, now, json.dumps({'goal': 'finished'}), os.getpid()),
            ])
            db.commit()
            db.close()
            module = load_module()
            idle = types.SimpleNamespace(running=False, source=None)
            with patch.object(module, 'HERMES_HOME', str(root)), \
                    patch.object(module, 'resolve_gateway_liveness', return_value=idle):
                entry = module._read_profile('dev')
                self.assertEqual([s['goal'] for s in entry['subagents']], ['Pesquisar preços', 'Montar planilha'])
                self.assertEqual([s['id'] for s in entry['subagents']], ['live:0', 'live:1'])
                self.assertTrue(entry['busy'])
                self.assertEqual(entry['state'], 'working')
                self.assertEqual(module._read_live_subagents('default'), [])


if __name__ == '__main__':
    unittest.main()
