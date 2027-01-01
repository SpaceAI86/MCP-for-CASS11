import math, random, unittest
from pathlib import Path
import terrain as tr
from shapely.geometry import Polygon

class TerrainTests(unittest.TestCase):
    def setUp(self):
        self.t=tr.triangulate([(0,0,0),(10,0,10),(10,10,10),(0,10,0),(5,5,5)])
    def test_asymmetric(self):
        v=tr.volumes(self.t,3)
        self.assertAlmostEqual(v['cut_m3'],245)
        self.assertAlmostEqual(v['fill_m3'],45)
        self.assertAlmostEqual(v['net_cut_minus_fill_m3'],200)
        self.assertAlmostEqual(v['cut_area_m2'],70)
    def test_wholly_above_below(self):
        for h,c,f in ((-1,600,0),(11,0,600)):
            v=tr.volumes(self.t,h)
            self.assertAlmostEqual(v['cut_m3'],c)
            self.assertAlmostEqual(v['fill_m3'],f)
    def test_flat(self):
        ts=tr.triangulate([(0,0,3),(1,0,3),(1,1,3)])
        self.assertEqual(tr.contours(ts,.5,0,5),[])
        self.assertEqual(tr.volumes(ts,3)['level_area_m2'],.5)
    def test_hill(self):
        t=tr.triangulate([(0,0,0),(10,0,0),(10,10,0),(0,10,0),(5,5,4)])
        lines=tr.contours(t,1,0,2)
        self.assertEqual([l['height'] for l in lines],[1,2,3])
        self.assertTrue(all(l["closed"] for l in lines))
        self.assertAlmostEqual(Polygon(lines[1]["xy"]).area,25)
        self.assertAlmostEqual(tr.volumes(t,0)['cut_m3'],400/3)
    def test_reject_degenerate(self):
        for pts in [[(0,0,1),(0,0,2),(2,1,3)],[(0,0,1),(1,1,1),(2,2,1)]]:
            with self.assertRaises(ValueError):tr.triangulate(pts)
        with self.assertRaises(ValueError):tr.validate([self.t[0]]*2)
        with self.assertRaises(ValueError):tr.contours(self.t,0,0,5)
    def test_hole(self):
        ring=[(0,0),(10,0),(10,10),(0,10)]
        hole=[(2,3),(4,3),(4,6),(2,6)]
        t=tr.clipped(self.t,ring,[hole])
        self.assertAlmostEqual(tr.summary(t)['area_m2'],94)
        self.assertAlmostEqual(tr.volumes(t,0)['cut_m3'],482)
        self.assertEqual(len([l for l in tr.contours(t,1,0,5) if l['height']==3]),2)
    def test_mask(self):
        with self.assertRaises(ValueError):tr.clipped(self.t,[(0,0),(20,0),(10,10)])
        with self.assertRaises(ValueError):tr.clipped(self.t,[(0,0),(8,8),(2,8),(8,0)])
        t=tr.clipped(self.t,[(0,0),(10,0),(10,4),(4,4),(4,10),(0,10)])
        self.assertAlmostEqual(tr.summary(t)['area_m2'],64)
    def test_negative_levels(self):
        t=tr.triangulate([(0,0,-1),(0,1,-1),(2,0,1),(2,1,1)])
        self.assertEqual([l['height'] for l in tr.contours(t,.5,0,5)],[-.5,0,.5,1])
    def test_survey_coordinates(self):
        r=random.Random(7)
        x,y=433725.723,3491725.245
        pts=[(0,0),(100,0),(100,100),(0,100)]+[(r.random()*100,r.random()*100) for _ in range(100)]
        t=tr.triangulate([(x+i,y+j,10+0.02*i+0.03*j) for i,j in pts])
        tr.validate(t)
        v=tr.volumes(t,12.5)
        self.assertAlmostEqual(v['cut_m3'],v['fill_m3'],places=5)
        self.assertAlmostEqual(v['area_m2'],10000)
        self.assertAlmostEqual(tr.volumes(t,10,.02,.03,[x,y])['level_area_m2'],10000)

if __name__=='__main__': unittest.main(verbosity=2)

