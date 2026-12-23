import unittest
from extract import validate, read, inputs, decode


class Integrity(unittest.TestCase):
    def test_reports(self):
        for i, name in enumerate(('done', 'inconclusive')):
            _, report, records = read(name)
            validate(i, report, records, inputs()[0])

    def test_literal(self):
        self.assertEqual(decode(r'\\u{41}\u{41}'), r'\u{41}A')

    def test_corruption(self):
        for mutation in ('total', 'severity', 'quote', 'reference', 'incident', 'digest'):
            _, report, records = read('done')
            with self.subTest(mutation):
                if mutation == 'total':
                    report['service_counts'][0]['total'] += 1
                if mutation == 'severity':
                    report['service_counts'][0]['ERROR'] += 1
                if mutation == 'quote':
                    report['observations'][0]['quote'] += '!'
                if mutation == 'reference':
                    report['timeline'][0]['evidence_id'] = 'missing'
                if mutation == 'incident':
                    records[0]['source']['filters']['incident_id'] = 'other'
                if mutation == 'digest':
                    records[0]['excerpt'] += '!'
                with self.assertRaises(ValueError):
                    validate(0, report, records, inputs()[0])
