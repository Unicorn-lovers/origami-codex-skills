import sys, unittest, tempfile, math
from pathlib import Path
from fractions import Fraction as F
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from creative_exact import audit_exact, vertex, tree_certificate, parse_exact
from creative_geometry import audit, accordion
from creative_cp_engine import grid_cp
from creative_angle22 import Q2,direction,intersection,cross
from creative_design import load
EX=Path(__file__).resolve().parents[1]/'assets/examples'
class ExactTests(unittest.TestCase):
 def test_square(self): self.assertEqual(audit_exact(grid_cp([],[]))['interior_vertex_status'],'pass')
 def test_open_boundary(self): self.assertFalse(audit(grid_cp([],[])[:-1])['local_screen_passed'])
 def test_rectangle(self): self.assertEqual(audit_exact([(1,0,0,2,0),(1,2,0,2,1),(1,2,1,0,1),(1,0,1,0,0)])['interior_vertex_status'],'fail')
 def test_outside(self): self.assertTrue(audit_exact(grid_cp([],[])+[(2,0,0,1001,1001)])['topology_issues'])
 def test_unsplit(self): self.assertTrue(audit_exact(grid_cp([],[])+[(2,0,0,1000,1000),(3,1000,0,0,1000)])['topology_issues'])
 def test_duplicate(self): self.assertTrue(audit_exact(grid_cp([],[])*2)['topology_issues'])
 def test_blb(self):
  # Exact rational directions: angles 0, atan(1/2), 90, 270+atan(1/2) ?
  # Use rays 0, atan(1/2), 90, 180+90-atan(1/2) giving alternating pi.
  # Last angle = 270 - atan(1/2); sectors a,90-a,180-a,90+a.
  r=[((F(1),F(0)),2),((F(2),F(1)),2),((F(0),F(1)),2),((F(-1),F(-2)),3)]
  self.assertEqual(vertex(r)['reason'],'big_little_big')
  r[1]=(r[1][0],3);r[3]=(r[3][0],2)
  self.assertEqual(vertex(r)['status'],'pass')
 def test_grid_witness(self): self.assertEqual(audit_exact(grid_cp([.25,.5,.75],[.25,.5,.75]))['interior_vertex_status'],'pass')
 def test_straight(self): self.assertEqual(vertex([((1,0),2),((-1,0),2)])['status'],'pass')
 def test_rounded_not_proven(self):
  r=[((F(1),F(0)),2),((F(2),F(1)),3),((F(0),F(1)),2),((F(-1),F('-2.000000001')),2)]
  self.assertEqual(vertex(r)['status'],'unknown')
 def test_decimal_parser(self):
  with tempfile.TemporaryDirectory() as d:
   p=Path(d)/'a.cp';p.write_text('1 0.00000000000000000001 0 1 0\n');self.assertEqual(parse_exact(p)[0][1],F(1,10**20))
 def test_tree_exact_active(self):
  s=load(EX/'two-terminal-design.json');l=load(EX/'two-terminal-layout.json');r=tree_certificate(s,l['points'],l['scale']);self.assertEqual(r['pairs'][0]['status'],'active_exact')
 def test_tree_exact_tiny_violation(self):
  s=load(EX/'two-terminal-design.json');l=load(EX/'two-terminal-layout.json');r=tree_certificate(s,l['points'],str(F(str(l['scale']))+F(1,10**12)));self.assertEqual(r['status'],'metric_exact_infeasible')
 def test_q2(self): self.assertEqual(Q2(0,1)*Q2(0,1),Q2(2));self.assertEqual(Q2(1)/Q2(0,1),Q2(0,F(1,2)))
 def test_angle(self): self.assertEqual(direction(1),(Q2(1),Q2(-1,1)));self.assertEqual(cross(direction(4), (Q2(),Q2(1))),Q2())
 def test_intersection(self): self.assertEqual(intersection([0,0],1,[1,0],4),(Q2(1),Q2(-1,1)))
 def test_parallel(self):
  with self.assertRaises(ValueError):intersection([0,0],1,[1,0],9)
if __name__=='__main__':unittest.main()
