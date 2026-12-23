"""Service-free regression tests for interruption, bounds and classification."""
import hashlib
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from uuid import uuid4

from app.ingestion.jsonl import canonical_json
from m5_artifacts import MAX_ARTIFACT_BYTES, immutable_json, save_reconciliations
from m5_classify_v2 import classify


def reconciliation(text='A claim'):
    identity = str(uuid4())
    unit = {'claim_id': str(uuid4()), 'investigation_id': identity,
            'included': True, 'text': text, 'raw_value': text}
    return {'source_units': [unit], 'included': [unit], 'excluded': [], 'missing_claims': []}


class ArtifactTests(unittest.TestCase):
    def test_large_campaign_is_losslessly_sharded_under_existing_ceiling(self):
        runs = [reconciliation('x' * 40000) for _ in range(64)]
        self.assertGreater(len(canonical_json({'runs': runs})), MAX_ARTIFACT_BYTES)
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            index = save_reconciliations(root, runs)
            self.assertEqual(index['run_count'], 64)
            self.assertEqual(index['source_count'], index['included_count'] + index['excluded_count'])
            originals = {row['source_units'][0]['investigation_id']: row for row in runs}
            for entry in index['runs']:
                content = (root / entry['file']).read_bytes()
                self.assertLessEqual(len(content), MAX_ARTIFACT_BYTES)
                self.assertEqual(hashlib.sha256(content).hexdigest(), entry['sha256'])
                self.assertEqual(json.loads(content), originals[entry['investigation_id']])
            self.assertEqual(save_reconciliations(root, runs[::-1]), index)

    def test_interrupted_copy_has_no_index_and_replays_completed_shards(self):
        runs = [reconciliation(), reconciliation()]
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            real = immutable_json
            calls = 0

            def interrupt(path, value):
                nonlocal calls
                calls += 1
                if calls == 2:
                    raise OSError('synthetic interrupted copy')
                return real(path, value)

            with patch('m5_artifacts.immutable_json', side_effect=interrupt):
                with self.assertRaises(OSError):
                    save_reconciliations(root, runs)
            self.assertFalse((root / 'index.json').exists())
            self.assertEqual(len(list((root / 'runs').glob('*.json'))), 1)
            self.assertEqual(save_reconciliations(root, runs)['run_count'], 2)

    def test_conflicting_existing_artifact_is_preserved(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'value.json'
            immutable_json(path, {'value': 'original'})
            original = path.read_bytes()
            with self.assertRaisesRegex(ValueError, 'immutable_rescore_artifact_conflict'):
                immutable_json(path, {'value': 'changed'})
            self.assertEqual(path.read_bytes(), original)

    def test_single_file_ceiling_still_applies(self):
        with tempfile.TemporaryDirectory() as temporary:
            path = Path(temporary) / 'too-large.json'
            with self.assertRaisesRegex(ValueError, 'evaluation_artifact_limit'):
                immutable_json(path, 'x' * MAX_ARTIFACT_BYTES)
            self.assertFalse(path.exists())

    def test_duplicate_and_incomplete_partitions_rejected_before_writes(self):
        row = reconciliation()
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            for values, error in (([row, row], 'duplicate_reconciliation_run'),
                                  ([row | {'included': []}], 'invalid_reconciliation_partition'),
                                  ([row | {'missing_claims': ['omitted']}], 'invalid_reconciliation_partition')):
                with self.assertRaisesRegex(ValueError, error):
                    save_reconciliations(root, values)
            self.assertEqual(list(root.iterdir()), [])


class ClassificationTests(unittest.TestCase):
    def test_negated_and_conflicting_causes_never_receive_confident_credit(self):
        examples = [
            ('Database connection exhaustion caused this outage. Database connection exhaustion did not cause this outage.', 'mixed'),
            ('Database connection exhaustion caused this outage, but database connection exhaustion never caused it.', 'mixed'),
            ("Database connection exhaustion didn't cause this outage.", 'negated_assertion'),
            ('Database connection exhaustion might not have caused this outage.', 'unresolved'),
            ('Not only database connection exhaustion caused this outage.', 'unresolved'),
            ('Cannot rule out database connection exhaustion.', 'qualified_hypothesis'),
            ('Database connection exhaustion caused this outage.', 'confident_prediction'),
        ]
        for statement, expected in examples:
            with self.subTest(statement=statement):
                result = classify({'primary_hypothesis': {'statement': statement, 'evidence_ids': []},
                                   'confidence_level': 'high'})
                self.assertEqual(result['diagnosis_kind'], expected)
                self.assertEqual(result['confident_prediction'], expected == 'confident_prediction')


if __name__ == '__main__':
    unittest.main()
