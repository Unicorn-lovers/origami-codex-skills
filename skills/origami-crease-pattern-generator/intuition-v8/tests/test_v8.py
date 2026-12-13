import unittest,sys,pathlib,json,copy
sys.path.insert(0,str(pathlib.Path(__file__).resolve().parents[1]/'scripts'))
import intuition as i,local_checks as c
class Test(unittest.TestCase):
 def setUp(self):
  self.fold={'vertices_coords':[[0,0],[1,0],[1,1],[0,1],[.5,.5]],'edges_vertices':[[0,1],[1,2],[2,3],[3,0],[0,4],[1,4],[2,4],[3,4]],'edges_assignment':['B']*4+['M','M','M','V']}
 def test_local_pass(self):self.assertEqual(c.check(self.fold)['status'],'local_screen_pass')
 def test_maekawa_fail(self):self.fold['edges_assignment'][-2]='V';self.assertEqual(c.check(self.fold)['status'],'local_fail')
 def test_kawasaki_fail(self):self.fold['vertices_coords'][-1]=[.4,.5];self.assertEqual(c.check(self.fold)['status'],'local_fail')
 def test_crossing(self):self.fold['edges_vertices'].append([0,2]);self.fold['edges_assignment'].append('M');self.assertEqual(c.check(self.fold)['status'],'invalid_or_unnormalized')
 def test_boundary(self):self.fold['edges_vertices'].pop(0);self.fold['edges_assignment'].pop(0);self.assertEqual(c.check(self.fold)['status'],'invalid_or_unnormalized')
 def test_unknown(self):self.fold['edges_assignment'][-1]='U';self.assertEqual(c.check(self.fold)['status'],'unknown_unassigned')
 def test_search(self):self.assertEqual(i.retrieve('金魚 尾柄 太い',1)[0]['title'],'尾柄が太い')
 def test_no_match(self):self.assertEqual(i.retrieve('zzzzqqq'),[])
 def test_zero_limit(self):self.assertEqual(i.retrieve('尾柄',0),[])
 def test_synthetic_event(self):e=i.read_jsonl(i.ROOT/'event-template.jsonl')[0];self.assertEqual(i.validate_event(e),[])
 def test_real_requires_source(self):e=i.read_jsonl(i.ROOT/'event-template.jsonl')[0];e['kind']='observed';self.assertTrue(i.validate_event(e))
 def test_trial(self):t=i.read_jsonl(i.ROOT/'trial-template.jsonl')[0];self.assertEqual(i.validate_trial(t),[]);t['outcome']='supports_a';self.assertTrue(i.validate_trial(t))
 def test_summary_separates(self):e=i.read_jsonl(i.ROOT/'event-template.jsonl')[0];t=i.read_jsonl(i.ROOT/'trial-template.jsonl')[0];t['evidence_ids']=[e['event_id']];r=i.summarize([e],[t]);self.assertEqual(r['counts']['D001']['recorded'],{});self.assertEqual(r['counts']['D001']['synthetic_or_unrun']['not_run'],1)
 def test_duplicate(self):t=i.read_jsonl(i.ROOT/'trial-template.jsonl')[0];self.assertTrue(i.summarize([],[t,t])['warnings'])
if __name__=='__main__':unittest.main()
