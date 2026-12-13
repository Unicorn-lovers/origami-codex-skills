import sys, unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
import creative_knowledge as k

class KnowledgeTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls): cls.cards,cls.sources=k.load()
    def test_catalog(self):
        s=k.check(self.cards,self.sources); self.assertGreaterEqual(s['cards'],90); self.assertGreaterEqual(s['sources'],40)
    def test_search_tree(self):
        results=k.search(self.cards,['tree','packing'],limit=4); self.assertEqual(len(results),4); self.assertTrue(all('tree' in x['tags'] or 'packing' in x['tags'] for x in results))
    def test_japanese_search(self):
        self.assertEqual(k.search(self.cards,query='川崎定理',limit=1)[0]['title'],'川崎定理')
    def test_kind(self):
        self.assertTrue(all(c['kind']=='theorem' for c in k.search(self.cards,kinds=['theorem'])))
    def test_empty(self):
        with self.assertRaises(ValueError): k.search(self.cards)
    def test_no_match(self): self.assertEqual(k.search(self.cards,query='zzzz1234notfound'),[])
    def test_limit(self):
        with self.assertRaises(ValueError): k.search(self.cards,['tree'],limit=31)
    def test_duplicate(self):
        with self.assertRaises(ValueError): k.check(self.cards+[self.cards[0]],self.sources)
    def test_bad_source(self):
        bad=dict(self.cards[0],source_ids=['FAKE']);
        with self.assertRaises(ValueError): k.check([bad],self.sources)
