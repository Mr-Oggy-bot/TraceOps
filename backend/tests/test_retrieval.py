"""Pure chunking invariants; model/DB behavior is tested against real infrastructure."""
import hashlib
import unittest
from uuid import uuid4
from app.retrieval.chunks import chunk_document


def document(text):
    return {'id':str(uuid4()),'version':'v1','text':text,'canonical_sha256':hashlib.sha256(text.encode()).hexdigest(),
            'service':'checkout','release':None,'kind':'runbook','available_at':'2026-01-01T00:00:00Z','title':'Operations'}


class Chunks(unittest.TestCase):
    def test_offsets_unicode_and_hash(self):
        value=document('# Récovery\n\n'+' café 漢字 payment '*600)
        rows=chunk_document(value)
        self.assertGreater(len(rows),1)
        for row in rows:
            self.assertEqual(value['text'][row['start']:row['end']],row['excerpt'])
            self.assertEqual(hashlib.sha256(row['excerpt'].encode()).hexdigest(),row['sha256'])

    def test_overlap_and_tail_coverage(self):
        value=document(' '.join('w'+str(i) for i in range(1401)))
        rows=chunk_document(value,400,60)
        self.assertEqual(rows[-1]['end'],len(value['text']))
        for previous,current in zip(rows,rows[1:]):
            self.assertEqual(previous['excerpt'].split()[-60:],current['excerpt'].split()[:60])

    def test_headings_remain_distinct(self):
        rows=chunk_document(document('Intro\n# Diagnosis\nCheck queue\n## Recovery\nInspect consumers'))
        self.assertEqual([row['heading'] for row in rows],['','Diagnosis','Recovery'])

    def test_reproducible_ids_and_config_identity(self):
        value=document('word '*1000)
        self.assertEqual(chunk_document(value),chunk_document(value))
        self.assertNotEqual(chunk_document(value,400,60)[0]['id'],chunk_document(value,800,100)[0]['id'])

    def test_blank_and_invalid_configuration(self):
        self.assertEqual(chunk_document(document(' \n\t')),[])
        for size,overlap in ((0,80),(900,80),(600,0),(600,101)):
            with self.assertRaises(ValueError): chunk_document(document('x'),size,overlap)

    def test_short_text_has_one_exact_excerpt(self):
        row=chunk_document(document(' \nshort text\n'))[0]
        self.assertEqual(row['excerpt'],'short text')
        self.assertEqual(row['token_count'],2)
