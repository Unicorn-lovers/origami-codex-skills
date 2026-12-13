import sys, unittest, copy, math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from creative_design import load, validate, audit_layout, optimize
from creative_geometry import accordion, audit, bisector
from creative_feature_gate import evaluate
from creative_iteration import route
S=load(Path(__file__).resolve().parents[1]/'assets/templates/creative-design-spec.json')
class Tests(unittest.TestCase):
    def test_tree(self):
        _,l,p,_=validate(S); self.assertEqual(len(l),2); self.assertEqual(p[0][2],2)
    def test_invalid_tree(self):
        s=copy.deepcopy(S); s['edges'][1]['b']='left'; self.assertRaises(ValueError,validate,s)
    def test_metric(self):
        self.assertEqual(audit_layout(S,{'left':[0,0],'right':[1,1]},.7)['status'],'metric_feasible')
        self.assertEqual(audit_layout(S,{'left':[0,0],'right':[1,1]},.8)['status'],'metric_infeasible')
    def test_continuous(self):
        c=optimize(S,17,3); self.assertTrue(c); self.assertAlmostEqual(c[0]['audit']['scale'],math.sqrt(2)/2,places=6); self.assertEqual(c[0]['audit']['cp_status'],'not_generated')
    def test_grid(self):
        c=optimize(S,17,3,8); self.assertTrue(c); self.assertTrue(all(abs(v*8-round(v*8))<1e-8 for p in c[0]['points'].values() for v in p))
    def test_accordion(self):
        for axis in ['x','y']:
            self.assertTrue(audit(accordion(8,axis))['local_screen_passed'])
    def test_crossing(self): self.assertFalse(audit([(2,0,0,10,10),(3,0,10,10,0)])['local_screen_passed'])
    def test_four_vertex(self):
        cp=[(1,0,0,10,0),(1,10,0,10,10),(1,10,10,0,10),(1,0,10,0,0),(2,0,0,5,5),(2,10,0,5,5),(2,10,10,5,5),(3,0,10,5,5)]
        self.assertTrue(audit(cp)['local_screen_passed']); cp[-1]=(2,*cp[-1][1:]); self.assertFalse(audit(cp)['local_screen_passed'])
    def test_bisector(self): self.assertAlmostEqual(bisector([0,0],[2,0])['offset'],1)
    def test_route(self):
        self.assertEqual(route({'required':['global'],'checks':{}})['status'],'blocked'); self.assertEqual(route({'required':['allocation'],'checks':{'allocation':'fail'}})['next'],'paper_allocation'); self.assertTrue(route({'required':['topology'],'checks':{'topology':'pass'}})['complete'])
    def test_feature(self):
        state={'fold':{'V':[[0,0],[1,0]],'Vf':[[0,0],[1,0]]}}; mp={'cp_sha256':'abc','target_scale':1,'essential_ids':['ear'],'features':[{'id':'ear','priority':'essential','tip':[0,0],'root':[1,0],'target_length':1,'outline_required':True}]}
        self.assertEqual(evaluate(state,mp,'abc')['dimension_gate'],'unknown'); self.assertRaises(ValueError,evaluate,state,mp,'wrong')
        mp['features'][0]['outline_required']=False; self.assertEqual(evaluate(state,mp,'abc')['dimension_gate'],'pass'); mp['features'][0]['target_length']=2; self.assertEqual(evaluate(state,mp,'abc')['dimension_gate'],'fail')
if __name__=='__main__': unittest.main()
