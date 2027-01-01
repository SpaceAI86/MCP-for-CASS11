"""Independent checks for cartography, coverage, grid volumes and two-epoch overlay."""
import unittest,math,json,tempfile,csv
from pathlib import Path
import numpy as np
import shapely as sh
import server as s
import terrain as tr,cartography as cg,quantities as q,surfaces as sf,soil_report as reports
BASE=Path(__file__).resolve().parent

def survey(name):
    p=str(BASE/name)
    return dict(path=p,sha256=(s.inspect_sjw if name.endswith('sjw') else s.inspect_dat)(p)['sha256'])
def surface(name):
    return sf.Surface(*s.new_mesh("",**survey(name),handles=None))
def flat(h,dx=0):
    return sf.Surface(tr.triangulate([(dx+x,y,h) for x,y in [(100,100),(110,100),(110,110),(100,110),(103,104)]]))
def answer(test,res,cut,fill,area=100,places=6):
    for key,value in (('area_m2',area),('cut_m3',cut),('fill_m3',fill),('net_cut_minus_fill_m3',cut-fill)):
        test.assertAlmostEqual(res[key],value,places=places,msg=key)
    test.assertAlmostEqual(res['cut_area_m2']+res['fill_area_m2']+res['level_area_m2'],area,places=places)

class SurfaceTests(unittest.TestCase):
    def test_native_sjw(self):
        a=surface("slope.sjw")
        self.assertEqual(len(a.triangles),4)
        self.assertTrue(np.allclose(a.sample([[100,100],[100,103],[105.125,105],[110,110]]),[10,10,15.125,20]))
        with self.assertRaises(ValueError):a.sample([[99,99]])
    def test_roundtrip_no_overwrite(self):
        with tempfile.TemporaryDirectory() as d:
            name=str(Path(d)/'三角网.sjw')
            res=s.export_sjw(name,**survey("slope.dat"))
            self.assertEqual(s.inspect_sjw(name)['sha256'],res['sha256'])
            self.assertEqual(s.inspect_sjw(name)['area_m2'],100)
            with self.assertRaises(ValueError):s.export_sjw(name,**survey("epoch2.dat"))
            with self.assertRaises(ValueError):s.earthwork(15,path=name,sha256='bad')
    def test_broken_sjw(self):
        with tempfile.TemporaryDirectory() as d:
            p=Path(d)/"invalid.sjw"
            for a in ["","0 1 nil","0 0 0 1 1 1 2 2 2 nil","0 0 1 0 1 nan 1 0 1 nil"]:
                p.write_text(a,encoding='ascii')
                with self.assertRaises(ValueError):s.inspect_sjw(str(p))
    def test_input_validation(self):
        with self.assertRaises(ValueError):s.grid_earthwork(5,15,**survey('slope.dat'),design_handles=["1"],design_path='x')
        with self.assertRaises(ValueError):s.grid_earthwork(0,15,**survey('slope.dat'))
        with self.assertRaises(ValueError):s.grid_earthwork(5,15,**survey('slope.dat'),slope_e=.015)
        with self.assertRaises(ValueError):s.grid_earthwork(5,15,**survey('slope.dat'),holes=[[[1,1],[2,2],[1,2]]])
        with self.assertRaises(ValueError):s.grid_earthwork(5,15,**survey('slope.dat'),boundary=[])
        with self.assertRaises(ValueError):s.grid_earthwork(5,15,**survey('slope.dat'),angle_deg=float("nan"))
    def test_spots(self):
        res=s.spot_heights([[100,104],[105.125,105.9]],**survey('slope.dat'))
        self.assertEqual([p['enh'][2] for p in res['points']],[10.,15.125])
        with self.assertRaises(ValueError):s.spot_heights([[190,150]],**survey("slope.dat"))
    def test_source_identity(self):
        self.assertEqual(s.inspect_dat(survey("hills.dat")["path"])['count'],187)
        with self.assertRaises(ValueError):s.grid_earthwork(5,15,path=survey('slope.dat')['path'],sha256="xx")

class VolumeTests(unittest.TestCase):
    def setUp(self):
        self.one=surface('slope.sjw')
        self.two=surface('epoch2.sjw')
    def test_native_grid(self):
        ref=json.loads((BASE/'fgwtf.json').read_text(encoding='utf8'))
        res=q.grid(self.one,5,15,grid_origin=ref['grid_origin'],maps=True)
        answer(self,res['summary'],125,125)
        amounts=[f"{tag}={cell[key]:.2f}" for cell in res['cells'] for tag,key in [('T','fill_m3'),('W','cut_m3')] if cell[key]>1e-10]
        self.assertEqual(amounts,ref['cells'])
        self.assertEqual(sum(sh.LineString(line).length for line in res['zero_lines']),10.)
        for field in ('row_totals','column_totals'):
            self.assertAlmostEqual(sum(x["cut_m3"] for x in res[field]),125)
            self.assertAlmostEqual(sum(x["fill_m3"] for x in res[field]),125)
    def test_native_epochs(self):
        v=q.compare(self.one,self.two,maps=True,details=True)
        answer(self,v['summary'],245,45)
        self.assertAlmostEqual(sum(sh.LineString(line).length for line in v['zero_lines']),10.)
        self.assertAlmostEqual(sum(p['area_m2'] for p in v['details']),100.)
        self.assertAlmostEqual(sum(sh.Polygon(p).area for tag,p in v['patches'] if tag=='cut'),70.)
    def test_reverse_is_opposite(self):
        answer(self,q.compare(self.two,self.one)['summary'],45,245)
    def test_level_area(self):
        a=flat(13)
        answer(self,q.compare(a,self.two)['summary'],0,0)
        self.assertAlmostEqual(q.compare(a,self.two)['summary']["level_area_m2"],100)
    def test_single_cell_crossing(self):
        r=q.grid(self.one,10,15,maps=True)
        self.assertEqual(r['summary']['cells'],1)
        answer(self,r['summary'],125,125)
    def test_slope(self):
        answer(self,q.grid(self.one,2.5,10.,slope_e=1,origin=[100.,100.])['summary'],0,0)
        answer(self,q.grid(self.one,2.5,12.,slope_e=1,origin=[100.,100.])['summary'],0,200)
    def test_second_as_design(self):
        answer(self,q.grid(self.one,2.5,second=self.two)['summary'],245,45)
        with self.assertRaises(ValueError):q.grid(self.one,2.5,design_height=20.,second=self.two)
    def test_rotated(self):
        for angle in [0,30,90,180,-180,-72.1]:
            answer(self,q.grid(self.one,3.1,13,grid_origin=[95.5,102],angle_deg=angle)['summary'],245,45)
    def test_different_masks(self):
        r=q.compare(self.one,flat(15,2))
        answer(self,r['summary'],125,45,80)
        self.assertEqual(r['summary']['first_only_m2'],20)
        self.assertEqual(r['summary']['second_only_m2'],20)
        with self.assertRaises(ValueError):q.compare(self.one,flat(15,10))
        with self.assertRaises(ValueError):q.compare(self.one,flat(15,20))
        with self.assertRaises(ValueError):q.compare(self.one,flat(15,2),boundary=[[100,100],[108,100],[108,105]])
    def test_holes(self):
        box=[[101.,101.],[109.,101.],[109.,109.],[101.,109.]]
        hole=[[[104.,104.],[106.,104.],[106.,106.],[104.,106.]]]
        for v in [q.grid(self.one,11.,15,boundary=box,holes=hole),q.compare(self.one,flat(15),box,hole)]:
            answer(self,v['summary'],63,63,60)
    def test_concave_different_levels(self):
        bound=[[100,100],[110,100],[110,104],[104,104],[104,110],[100,110]]
        answer(self,q.compare(flat(17),flat(13),bound)['summary'],256,0,64)
        answer(self,q.grid(flat(17),3.5,13,boundary=bound)['summary'],256,0,64)
    def test_nested_peak_in_single_cell(self):
        a=sf.Surface(tr.triangulate([(0,0,0),(10,0,0),(10,10,0),(0,10,0),(5,5,6)]))
        b=sf.Surface(tr.triangulate([(0,0,0),(10,0,0),(10,10,0),(0,10,0)]))
        answer(self,q.compare(a,b)['summary'],200,0)
        # A single square cannot resolve a central peak. This is a genuine distinction.
        answer(self,q.grid(a,10,0)['summary'],0,0)
        answer(self,q.grid(a,5,0)['summary'],150,0)
    def test_independent_mesh_integral(self):
        a,b=surface("before.dat"),surface("after.dat")
        def net(s):return math.fsum(tr.area(t)*sum(v[2] for v in t)/3 for t in s.triangles)
        f=q.compare(a,b)['summary']
        r=q.compare(b,a)['summary']
        self.assertAlmostEqual(net(a)-net(b),f["net_cut_minus_fill_m3"],places=5)
        answer(self,f,r['fill_m3'],r['cut_m3'],9600,places=5)
    def test_reports(self):
        with tempfile.TemporaryDirectory() as tmp:
            for v in (q.grid(self.one,5,15,maps=True),q.compare(self.one,self.two,maps=True,details=True)):
                path=Path(tmp)/v['summary']['method']
                result=reports.export(str(path),v,{"输入":'<测试>'})
                html=Path(result).read_text(encoding="utf8")
                self.assertIn("&lt;测试&gt;",html)
                self.assertNotIn('<测试>',html)
                self.assertIn('<svg',html)
                with self.assertRaises(ValueError):reports.export(str(path),v,{})
                detail="cells.csv" if 'cells' in v else "overlay.csv"
                with (path/detail).open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
                self.assertAlmostEqual(sum(float(x['挖方(m³)']) for x in rows),v["summary"]["cut_m3"])

class MapTests(unittest.TestCase):
    def test_native_lengths(self):
        r=json.loads((BASE/'native-label.json').read_text(encoding="utf8"))
        for ref in r['fit']:
            shape=cg.samples([(0,0),(20,0),(20,20),(40,20),(50,10)],ref['closed'])
            self.assertAlmostEqual(shape.length,ref["length"],places=8)
            self.assertEqual(shape.is_closed,ref['closed'])
    def test_native_label(self):
        r=json.loads((BASE/'native-label.json').read_text(encoding="utf8"))
        rows=[cg.as_line([(150+x,0),(150+x,50)],h,False,x==0) for x,h in [(0,10),(10,11),(20,12)]]
        labels,stats=cg.layout(rows)
        v=labels[0]
        self.assertEqual((v['x'],v['y']),tuple(r['center'][:2]))
        self.assertEqual(v['text'],r['text'])
        self.assertEqual(v['angle'],r['rotation'])
        self.assertEqual(stats['uphill_confirmed'],3)
        self.assertEqual(cg.layout(rows,index_only=True)[1]["labels"],1)
    def test_head_downhill(self):
        rows=[cg.as_line([(0,0),(100,0)],20,False,True),cg.as_line([(0,5),(100,5)],19,False,False)]
        labels,_=cg.layout(rows,spacing=20)
        self.assertEqual(len(labels),10)
        self.assertTrue(all(abs(l['angle']-math.pi)<1e-10 for l in labels))
    def test_obstacles(self):
        row=cg.as_line([(0,0),(40,0)],-4,False,False)
        labs,_=cg.layout([row],obstacles=[sh.box(16,-2,24,2)])
        self.assertGreater(abs(labs[0]['x']-20),5)
        self.assertEqual(labs[0]['text'],'-4.0')
        self.assertEqual(cg.layout([row],obstacles=[sh.box(-2,-2,42,2)])[1]['labels'],0)
    def test_closed_mask_and_tolerance(self):
        row=cg.as_line([(0,0),(20,0),(20,20),(0,20)],10.,True,True)
        mask=sh.box(0,0,20,20)
        fit,stats=cg.fit([row],.25,mask=mask)
        path=cg.shape(fit[0])
        self.assertTrue(path.is_ring)
        self.assertTrue(mask.buffer(1e-9).covers(path))
        self.assertLessEqual(stats['max_sampled_deviation_m'],.25)
        self.assertEqual(stats['fitted'],1)
    def test_protected(self):
        row=cg.as_line([(0,0),(10,0),(10,10),(20,10)],10.,False,True)
        fit,stats=cg.fit([row],2,protect=[sh.LineString([(4,-5),(4,5)])])
        self.assertEqual(stats["fitted"],0)
        self.assertEqual(stats["reasons"]["neighbour"],1)
    def test_hills(self):
        surf=surface('hills.dat')
        rows=tr.contours(surf.triangles,.5,0,5)
        fitted,stats=cg.fit(rows,.4,mask=surf.footprint)
        self.assertGreater(stats["fitted"],20)
        paths=[cg.shape(r) for r in fitted]
        self.assertTrue(all(g.is_simple for g in paths))
        self.assertFalse(any(paths[i].intersects(paths[j]) for i in range(len(paths)) for j in range(i) if rows[i]['height']!=rows[j]['height']))
        labels,stats=cg.layout(fitted,1.2,60.,offset=1.1,mask=surf.footprint)
        self.assertGreaterEqual(len(labels),40)
        self.assertGreater(stats["uphill_confirmed"],30)
    def test_critical_short(self):
        line=cg.as_line([(0,0),(1,1)],12.34,False,False)
        self.assertEqual(cg.fit([line],.4)[1]['linear_fallbacks'],1)
        self.assertEqual(cg.layout([line])[1]["skipped"],dict(too_short=1))

class RegressionTests(unittest.TestCase):
    def test_shared_edge_must_have_one_height(self):
        common=((0,0,0),(2,0,2),(0,2,0))
        # The first edge is split by a vertex on the opposite triangle only.
        good=((1,0,1),(2,0,2),(1,-1,1))
        bad=((1,0,1.1),(2,0,2),(1,-1,1))
        tr.validate([common,good])
        with self.assertRaisesRegex(ValueError,'公共边高程冲突'):tr.validate([common,bad])
    def test_linked_labels_ignore_only_the_original(self):
        from types import SimpleNamespace as NS
        from unittest.mock import patch
        import cad_cartography as cc
        def obj(z=7.,owner=22,name="AcDbPolyline"):
            return NS(Elevation=z,OwnerID=owner,ObjectName=name)
        items={"A":obj(),"B":obj(),"C":obj(7.01),"D":obj(owner=23),"E":obj(name="AcDbLine")}
        d=NS(ModelSpace=NS(ObjectID=22),HandleToObject=items.__getitem__)
        data=[(1001,"MCP_DGX_SRC"),(1000,"FF")]+[(1005,h) for h in ["B","C","D","E","F","!!!"]]
        with patch.object(cc.ct,"get_xdata",return_value=data):
            self.assertEqual(cc.source_handles(d,["A"]),["B"])
    def test_disjoint_and_touching_are_not_a_site(self):
        for dx in [10.,11.]:
            a,b=flat(1.),flat(2.,dx)
            with self.assertRaisesRegex(ValueError,"共同覆盖"):q.compare(a,b)
            with self.assertRaisesRegex(ValueError,"共同覆盖"):q.grid(a,1.,second=b)

if __name__=="__main__":unittest.main(verbosity=2)

