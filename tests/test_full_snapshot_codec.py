import copy
import json
import unittest
from arvexq.ingest.full_snapshot_codec import pack_raw, pack_detail, unpack_raw, unpack_detail, KEY


class FullSnapshotTests(unittest.TestCase):
    def test_exact_original_and_all_career_fields(self):
        value = {'id':'test', 'horses':[{'horseNumber':1,'name':'原本',
            'pastRuns':[{'distance':1800,'unknown':{'value':'保持'*100}} for _ in range(25)]}],
            'preRacePrediction':{'frozen':False,'horses':[{'horseNumber':1,'mark':'◎'}]},
            'preRaceBet':{'fixedBeforePost':True,'items':[{'kind':'馬連','combos':[[1,2]]}]},
            'result':{'order':[1,2]},'futureUnknown':{'preserved':True}}
        before = copy.deepcopy(value)
        raw = json.dumps(value, ensure_ascii=False, indent=2) + '\n'
        packed = pack_raw(raw)
        self.assertEqual(unpack_raw(packed), raw)
        self.assertEqual(unpack_detail(packed), before)
        self.assertEqual(unpack_detail(pack_detail(packed)), before)
        self.assertEqual(value, before)
        self.assertLess(len(json.dumps(packed)), len(raw.encode()))
        self.assertFalse(packed['preRacePrediction']['frozen'])

    def test_compact_snapshot_preserves_lossless_career_archive(self):
        from arvexq.ingest.career_transport import pack_horse, recover_horse
        import app

        runs = [
            {'date': f'2026-{month:02d}-01', 'track': '金沢',
             'raceNumber': 1, 'finish': month}
            for month in range(1, 8)
        ]
        horse = pack_horse({
            'horseNumber': 1, 'name': 'テスト馬',
            'allPastRuns': runs, 'recentRaces': runs[:5],
        }, '2026-10-17')
        compact = app._compact_display_snapshot({
            'id': 'nar-2026-10-17-金沢-01', 'date': '2026-10-17',
            'track': '金沢', 'horses': [horse],
        })
        saved = compact['horses'][0]
        self.assertEqual(len(saved.get('recentRaces') or []), 5)
        self.assertNotIn('allPastRuns', saved)
        self.assertIsInstance(saved.get('careerArchive'), dict)
        recovered = recover_horse(saved, '2026-10-17')
        self.assertEqual(len(recovered.get('allPastRuns') or []), 7)

    def test_tampering_is_rejected(self):
        packed = pack_raw('{"id":"original","unknown":[1,2,3]}')
        for field, replacement in [('sha256','0'*64), ('bytes',1), ('version','other')]:
            damaged = copy.deepcopy(packed)
            damaged[KEY][field] = replacement
            with self.assertRaises(ValueError):
                unpack_raw(damaged)

    def test_protect_detail_preserves_compressed_original(self):
        from scripts.arvexq_protect_sync import protect_detail
        old = {'id':'protected','date':'2020-01-01','startTime':'13:00',
               'preRacePrediction':{'raceId':'protected','raceDate':'2020-01-01',
                   'capturedAtEpoch':1577830000,'frozen':True,
                   'horses':[{'horseNumber':1,'mark':'◎'},{'horseNumber':2,'mark':'○'}]},
               'preRaceBet':{'fixedAt':'2020-01-01T08:00:00+09:00','items':[],'decision':'見送り'}}
        candidate = {'id':old['id'],'date':old['date'],'startTime':old['startTime'],
                     'result':{'status':'確定'}}
        result = protect_detail(old, pack_detail(candidate))
        original = unpack_detail(result)
        self.assertEqual(original['preRacePrediction'],old['preRacePrediction'])
        self.assertEqual(original['preRaceBet'],old['preRaceBet'])
        self.assertEqual(original['result'],candidate['result'])


if __name__ == '__main__':
    unittest.main()
