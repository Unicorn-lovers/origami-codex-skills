import unittest, tempfile, sys, copy, json, hashlib
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/'scripts'))
from oriedita_loop_gate import audit, CORE

class DirectLoopTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(); self.addCleanup(self.tmp.cleanup); self.base=Path(self.tmp.name)
        self.spec=self.write('spec.json',{'subject':'synthetic test'})
        self.raw=self.write('raw.json',{'synthetic':True}); self.image=self.write('fixture.png',b'\x89PNG\r\n\x1a\nsynthetic header only')
        self.a=self.write('a.cp','1 0 0 10 0\n1 10 0 10 10\n1 10 10 0 10\n1 0 10 0 0\n')
        self.b=self.write('b.cp',(self.base/'a.cp').read_text()+'2 0 0 10 10\n')
        self.c=self.write('c.cp',(self.base/'a.cp').read_text()+'3 0 0 10 10\n')
        self.data={'mode':'mcp_direct','isolated_document':True,'initial_status':self.raw,'specification':self.spec,'required':sorted(CORE),'rounds':[self.round('r1',self.a,self.b,True)],'final_candidate':'r1'}
    def write(self,name,data):
        b=data if isinstance(data,bytes) else (data if isinstance(data,str) else json.dumps(data)).encode(); (self.base/name).write_bytes(b); return {'path':name,'sha256':hashlib.sha256(b).hexdigest()}
    def round(self,id,a,b,passed):
        h=b['sha256']; events=[{'tool':n,'ok':True,'response':self.raw} for n in ['get_crease_pattern','export_file','add_line','get_crease_pattern','export_file','calculate_fold','get_folded_figure','get_folded_model']]
        return {'id':id,'before_cp':a,'after_cp':b,'hypothesis':'test design','events':events,'validation':self.write(id+'-validation.json',{'cp_sha256':h,'source':'oriedita_mcp','violationCount':0,'started':True,'completed':True}),'folded_image':self.image,'folded_model':self.raw,'folded_evidence_cp_sha256':h,'image_observation':'synthetic observation, not actual folding','gate_report':self.write(id+'-gates.json',{'candidate_cp_sha256':h,'spec_sha256':self.spec['sha256'],'required':sorted(CORE),'checks':{k:'pass' if passed or k!='fidelity' else 'fail' for k in CORE},'evidence_paths':{k:self.raw for k in CORE}})}
    def run_audit(self): return audit(self.data,self.base)
    def test_first_pass(self): self.assertTrue(self.run_audit()['complete'])
    def test_missing_edit(self): self.data['rounds'][0]['events'].pop(2); self.assertFalse(self.run_audit()['complete'])
    def test_import_rejected(self): self.data['rounds'][0]['events'][2]['tool']='open_file'; self.assertFalse(self.run_audit()['complete'])
    def test_missing_image(self): self.data['rounds'][0].pop('folded_image'); self.assertFalse(self.run_audit()['complete'])
    def test_missing_model_call(self): self.data['rounds'][0]['events'].pop(); self.assertFalse(self.run_audit()['complete'])
    def test_same_cp(self): self.data['rounds'][0]['before_cp']=self.b; self.assertFalse(self.run_audit()['complete'])
    def test_tampered_cp(self): (self.base/'b.cp').write_text('changed'); self.assertFalse(self.run_audit()['complete'])
    def test_missing_required(self): self.data['required'].remove('fidelity'); self.assertFalse(self.run_audit()['complete'])
    def test_revision(self):
        r1=self.round('r1',self.a,self.b,False); r2=self.round('r2',self.b,self.c,True); r2.update(responds_to='r1',revision_reason='test feedback'); self.data.update(rounds=[r1,r2],final_candidate='r2'); self.assertTrue(self.run_audit()['complete']); r2.pop('revision_reason'); self.assertFalse(self.run_audit()['complete'])
    def test_unmet(self): self.data['rounds']=[self.round('r1',self.a,self.b,False)]; self.assertFalse(self.run_audit()['complete'])
    def test_bad_binding(self): self.data['rounds'][0]['folded_evidence_cp_sha256']='wrong'; self.assertFalse(self.run_audit()['complete'])
    def test_wrong_order(self): self.data['rounds'][0]['events'][2],self.data['rounds'][0]['events'][5]=self.data['rounds'][0]['events'][5],self.data['rounds'][0]['events'][2]; self.assertFalse(self.run_audit()['complete'])
if __name__=='__main__': unittest.main()
