"""Compare actual JavaScript outputs against the independent Python geometry."""

import io
import shutil
import subprocess
import unittest
from pathlib import Path

if __package__:
    from .verify_csv import verify, COLUMNS
else:
    from verify_csv import verify, COLUMNS


@unittest.skipUnless(shutil.which('node'), 'requires Node.js')
class Grid(unittest.TestCase):
    def test_grid(self):
        javascript = """
        const W = require('./geometry.js');
        const s = W.defaults;
        const model = W.model(s);
        const angles = model.solve(s.distance).angles;
        const emit = (r) => process.stdout.write(r.join(',')+'\\n');
        angles.forEach((p,i)=>{
            const pose = model.pose(p);
            for (let az=-180; az<180; az+=5) for (let el=-90; el<=90; el+=5) {
                const v = W.measure(pose,az,el,s.L);
                emit([s.L,s.a,s.b,s.c,s.d,s.distance,i?'B':'A',p,s.upper,
                      az,el,pose.distance,v.width,v.open,v.longest,
                      v.intervals.length,pose.crossing,'','']);
            }
        });
        """
        rows = subprocess.check_output(['node', '-e', javascript],
                                       text=True, cwd=Path(__file__).resolve().parent)
        stream = io.StringIO(','.join(COLUMNS) + '\n' + rows)
        self.assertEqual(verify(stream, grid=True), 5328)


if __name__ == '__main__':
    unittest.main()
