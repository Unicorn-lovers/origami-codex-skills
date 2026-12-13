import sys, unittest, tempfile, json, math
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from creative_cp_engine import grid_cp, radial_molecule, project_axis, construct, external_tree
from creative_geometry import audit, write_cp
from creative_cp_to_mesh import convert
from creative_shape3d import solve, mesh
from creative_design import load
from creative_river_regions import reserve
EX=Path(__file__).resolve().parents[1]/'assets/examples'
class Engines(unittest.TestCase):
 def test_grid(self):
  for x,y in [([.5],[.5]),([.2,.4,.8],[.25,.75]),([],[.1,.6])]:self.assertTrue(audit(grid_cp(x,y))['local_screen_passed'])
 def test_grid_invalid(self):
  with self.assertRaises(ValueError):grid_cp([.5,.5],[])
 def test_projection(self):self.assertAlmostEqual(project_axis(1,[.25,.5,.75]),0)
 def test_radial(self):
  self.assertTrue(audit(radial_molecule(.715,.71))['local_screen_passed'])
  # Formerly accepted patterns violate a strict local minimum MV condition.
  for x,y in [(.74,.74),(.8,.76)]:
   with self.assertRaises(ValueError):radial_molecule(x,y)
 def test_radial_invalid(self):
  with self.assertRaises(ValueError):radial_molecule(.2,.2)
 def test_candidates(self):
  s=load(EX/'two-terminal-design.json'); l=load(EX/'two-terminal-layout.json')
  with tempfile.TemporaryDirectory() as d:
   r=construct(s,l['points'],l['scale'],Path(d)/'out',budget=5)
   self.assertEqual(r['tree_realization'],'unverified');self.assertTrue(r['candidates']);self.assertTrue(all(c['local_screen_passed'] for c in r['candidates']))
 def test_external_adapter(self):
  s=load(EX/'two-terminal-design.json'); l=load(EX/'two-terminal-layout.json')
  with tempfile.TemporaryDirectory() as d:
   cp=Path(d)/'fixture.cp';write_cp(grid_cp([.5],[]),cp)
   rows=external_tree(s,l['points'],l['scale'],[sys.executable,'-c','import shutil,sys;shutil.copyfile(sys.argv[1],sys.argv[3])',str(cp),'{input}','{output}'])
   self.assertTrue(audit(rows)['local_screen_passed'])
 def test_pose(self):
  r=solve(load(EX/'hinge-3d.json'),restarts=2);self.assertEqual(r['status'],'pose_constraints_passed');self.assertLess(r['max_relative_edge_error'],1e-5);self.assertEqual(r['physical_gate'],'unknown')
 def test_mesh_from_cp(self):
  spec=convert(grid_cp([.5],[]));r=solve(spec,restarts=2);self.assertEqual(r['status'],'pose_constraints_passed');self.assertTrue(any(abs(v[2])>.01 for v in r['vertices_3d']))
 def test_mesh_hole(self):
  with self.assertRaises(ValueError):mesh({'vertices':[[0,0],[1,0],[0,1]],'triangles':[[0,1,2]],'hinges':[]})
 def test_river(self):
  s=load(EX/'two-terminal-design.json'); l=load(EX/'two-terminal-layout.json'); r=reserve(s,l['points'],l['scale']);self.assertEqual(r['river_geometry_gate'],'unknown');self.assertLessEqual(r['reserved_union_area'],1.000001)
 def test_river_internal(self):
  s={'subject':'four terminal','paper':{'shape':'square','sheets':1,'cuts':False,'glue':False},'nodes':[{'id':x,'kind':'flap','width':.1,'priority':'essential'} for x in 'abcd']+[{'id':x,'kind':'junction'} for x in 'uv'],'edges':[{'a':x,'b':y,'length':.2} for x,y in [('a','u'),('b','u'),('c','v'),('d','v'),('u','v')]],'surfaces':[]}
  r=reserve(s,dict(zip('abcd',[[0,0],[0,1],[1,0],[1,1]])),1);self.assertEqual(len(r['river_candidates']),1);self.assertGreater(r['river_candidates'][0]['area'],0)
 def test_dangling(self):
  with self.assertRaises(ValueError):convert(grid_cp([],[])+[(2,0,0,500,500)])
if __name__=='__main__':unittest.main()
