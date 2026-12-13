import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import creative_intuition
class IntegrationTests(unittest.TestCase):
    def test_joint_retrieval(self):
        r=creative_intuition.retrieve('尾柄が太い 層 紙面配分','tree,packing',2)
        self.assertEqual(r['status'],'hypotheses_only');self.assertTrue(r['diagnosis']['candidates']);self.assertTrue(r['knowledge']['cards']);self.assertLessEqual(len(r['knowledge']['cards']),2)
        for c in r['knowledge']['cards']: self.assertTrue(all(s in r['knowledge']['sources'] for s in c['source_ids']))
    def test_invalid_input(self):
        for q,n in [('',4),('紙',0),('紙',11)]:
            with self.assertRaises(ValueError):creative_intuition.retrieve(q,limit=n)
