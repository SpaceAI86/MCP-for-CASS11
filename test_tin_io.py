"""File, interchange, document targeting and false-positive regression checks."""
import asyncio
from pathlib import Path
import tempfile
from types import SimpleNamespace as NS
import unittest
from unittest.mock import patch
import pythoncom
import server as s
import tin_io as io
import tin_console as core
import tin_cad as tc
base=Path(__file__).resolve().parent
file=base/'slope.sjw'
a=((0.,0.,10.),(1.,0.,10.),(1.,1.,11.))
b=((0.,0.,10.),(1.,1.,11.),(0.,1.,12.))
c=((4.,0.,12.),(5.,0.,13.),(4.,1.,14.))

def scan(*triangles):
    return dict(rows=[io.entry(format(i+1,'X'),t) for i,t in enumerate(triangles)],invalid=[],model_entities=len(triangles))

class IOTests(unittest.TestCase):
    def test_whole_native_roundtrip(self):
        with tempfile.TemporaryDirectory() as td:
            dst=Path(td)/'一号 网片.SJW'
            meta=s.inspect_sjw(str(file))
            self.assertEqual(meta["drawn"],0)
            self.assertEqual(meta["vertices"],5)
            self.assertEqual(meta["area_centroid"],[105.,105.])
            info=s.export_sjw(str(dst),path=str(file),sha256=meta['sha256'])
            self.assertEqual(dst.read_bytes(),file.read_bytes())
            self.assertEqual(info['max_coordinate_error_m'],0)
            self.assertNotIn(b'\r\r',dst.read_bytes())
            self.assertTrue(dst.read_bytes().endswith(b"nil\r\n"))
            with self.assertRaisesRegex(ValueError,"覆盖"):s.export_sjw(str(dst),path=str(file),sha256=meta["sha256"])
            self.assertEqual(dst.read_bytes(),file.read_bytes())
    def test_legacy_breaks(self):
        with tempfile.TemporaryDirectory() as td:
            old=Path(td)/'旧格式.sjw'
            new=Path(td)/'标准格式.sjw'
            old.write_bytes(file.read_bytes().replace(b'\r\n',b'\r\r\n'))
            info=s.inspect_sjw(str(old))
            self.assertEqual(info['triangles'],4)
            s.export_sjw(str(new),path=str(old),sha256=info['sha256'])
            self.assertEqual(new.read_bytes(),file.read_bytes())
    def test_non_native_decimals_not_rounded_away(self):
        t=((500000.123456789,3962000.512345678,21.261898),(500001.99,3962000.23,-2.45671),(500001.,3962002.5,1.))
        with tempfile.TemporaryDirectory() as td:
            p=Path(td)/'test.sjw'
            io.sjw_output(str(p),[t])
            self.assertEqual(s.sf.read_sjw(str(p),s.xyz)[0],[t])
    def test_separate_large_coordinate_parts(self):
        self.assertEqual(core._real('4565907~0.0169999999925494'),4565907.017)
        self.assertAlmostEqual(core._real('-1~-0.28'),-1.28,places=13)
        self.assertEqual(core._real('0~0'),0)
    def test_exact_small_and_negative_dwg_fields(self):
        import math,random
        def token(v):
            scale=2**26
            n=math.trunc(v/scale)
            r=v-scale*n
            parts=[n,math.trunc(r)]
            r-=parts[-1]
            while r:
                r*=scale
                parts.append(math.trunc(r))
                r-=parts[-1]
            return 'B'+'~'.join(map(str,parts))
        rng=random.Random(812)
        nums=[-0.648,-1.869,-3.821,-1.93,0.665,0.,-0.000031,0.001,1.e10,
              -4100572.045,4565907.017,1.0000000000000002,1e-23,1e-250]
        nums.extend(rng.uniform(-1000.,1000.) for _ in range(2048))
        for val in nums:
            self.assertEqual(core._real(token(val)),val)
        for bad in ['B0','B0~67108864','B0~1.23','B0~~1']:
            with self.assertRaises(ValueError):core._real(bad)
    def test_vertex_winding_and_order(self):
        other=[tuple(reversed(b)),(a[1],a[2],a[0])]
        self.assertTrue(io.compare_geometry([a,b],other)['verified'])
        self.assertEqual(io.fingerprint([a,b]),io.fingerprint(other))
        with self.assertRaises(ValueError):io.compare_geometry([a,b],[a,c])
        with self.assertRaises(ValueError):io.compare_geometry([a,b],[a])
    def test_same_vertices_different_diagonal(self):
        swapped=[(a[0],a[1],b[2]),(a[1],a[2],b[2])]
        self.assertNotEqual(io.fingerprint([a,b]),io.fingerprint(swapped))
        with self.assertRaises(ValueError):io.compare_geometry([a,b],swapped)
    def test_changed_elevation_only(self):
        other=[(a[0],a[1],(1.,1.,11.001))]
        with self.assertRaises(ValueError):io.compare_geometry([a],other)
    def test_duplicate_partial_and_different_epoch(self):
        with self.assertRaisesRegex(ValueError,"重复"):io.conflicts(scan(a),[tuple(reversed(a)),c],None,True)
        upper=[tuple((x,y,z+1) for x,y,z in a)]
        with self.assertRaisesRegex(ValueError,"重叠"):io.conflicts(scan(a),upper,None)
        io.conflicts(scan(a),upper,None,True)
        io.conflicts(scan(a),[b],None)
    def test_group_selection(self):
        r=scan(a,b,c)
        info=io.inventory(r,True,limit=1)
        self.assertEqual((info['mesh_count'],info['next_offset']),(2,1))
        gid=info['groups'][0]['mesh_id']
        self.assertEqual(io.choose(r,gid,None)[0],[a,b])
        with self.assertRaisesRegex(ValueError,"2 组"):io.choose(r,'',None)
        self.assertEqual(io.choose(r,'all',None)[0],[a,b,c])
        self.assertEqual(io.choose(r,'',['03'])[0],[c])
        for ids in [[],['2','02'],['9'],['XX']]:
            with self.assertRaises(ValueError):io.choose(r,'',ids)
        with self.assertRaises(ValueError):io.choose(r,gid,['1'])
    def test_tagged_islands_and_stale_id(self):
        r=scan(a,c)
        for row in r['rows']:row['tag']='a'*16
        info=io.inventory(r)
        self.assertEqual(info['mesh_count'],1)
        gid=info['groups'][0]['mesh_id']
        r['rows'].pop()
        with self.assertRaisesRegex(ValueError,"重新调用"):io.choose(r,gid,None)
    def test_live_screen_not_cached_viewport(self):
        bounds=[100.,200.,400.,600.]
        values=dict(VIEWCTR=(565.,400.,0.),VIEWSIZE=16789.,SCREENSIZE=(3151.,1897.))
        doc=NS(GetVariable=values.get,ActiveViewport=NS(Center=(250.,400.),Height=476.))
        self.assertFalse(tc.framed(tc.actual_view(doc),bounds))
        values.update(VIEWCTR=(250.,400.,0.),VIEWSIZE=476.)
        self.assertTrue(tc.framed(tc.actual_view(doc),bounds))
        values['VIEWSIZE']=100.
        self.assertFalse(tc.framed(tc.actual_view(doc),bounds))
        values['SCREENSIZE']=(400.,0.)
        with self.assertRaises(RuntimeError):tc.actual_view(doc)
    def test_zoom_existing_without_inserting(self):
        bounds=[0.,0.,100.,400.]
        values=dict(VIEWCTR=(45.,100.,0.),VIEWSIZE=16000.,SCREENSIZE=(1240.,810.))
        def zoom(a,b):
            values.update(VIEWCTR=(50.,200.,0.),VIEWSIZE=476.)
        app=NS(Visible=True,HWND=456,WindowState=2,ZoomWindow=zoom)
        doc=NS(Application=app,GetVariable=values.get,Regen=lambda n:None)
        with patch.object(tc,'verify_view'),patch.object(tc,'await_editor_size'),patch.object(tc.time,'sleep'),patch.object(tc.win32gui,'IsIconic',side_effect=[True,False]):
            result=tc.frame_view(doc,bounds,lambda:None,list)
        self.assertTrue(result['screen_verified'] and result['restored'])
        self.assertEqual((app.WindowState,result['method']),(3,'zoom_window'))
        with self.assertRaises(ValueError):s.activate_drawing('fake',mesh_id='123')
    def test_late_screen_resize_needs_second_check(self):
        bounds=[0.,0.,100.,400.]
        values=dict(VIEWCTR=(50.,200.,0.),VIEWSIZE=476.,SCREENSIZE=(1240.,810.))
        def zoom(a,b):values.update(VIEWCTR=(50.,200.,0.),VIEWSIZE=476.)
        def resize(t):
            if values.get('first',True):values.update(first=False,VIEWSIZE=17000.)
        app=NS(Visible=True,HWND=4,WindowState=3,ZoomWindow=zoom)
        doc=NS(Application=app,GetVariable=values.get,Regen=lambda n:None)
        with patch.object(tc,'verify_view'),patch.object(tc.time,'sleep',side_effect=resize),patch.object(tc.win32gui,'IsIconic',return_value=False):
            result=tc.frame_view(doc,bounds,lambda:None,list)
        self.assertTrue(result['screen_verified'])
        self.assertEqual(result['method'],'zoom_window')
        self.assertEqual(result['height'],476.)
    def test_invalid_layer_and_bad_entries(self):
        r=scan(a)
        for state in [dict(locked=True),dict(frozen=True),dict(on=False)]:
            with self.assertRaises(ValueError):io.conflicts(dict(r,layer_state=state),[b],None)
        r['invalid']=['9A']
        with self.assertRaises(ValueError):io.choose(r,'',None)
        self.assertEqual(io.choose(r,'',['1'])[0],[a])
        with self.assertRaises(ValueError):io.choose(scan(),'',None)
    def test_entity_variants_and_quads(self):
        self.assertEqual(io.unpack(a,True,'POLYLINE'),a)
        self.assertEqual(io.unpack(a+(a[0],),False,'POLYLINE'),a)
        self.assertEqual(io.unpack(a+(a[2],),True,'3DFACE'),a)
        with self.assertRaises(ValueError):io.unpack(a,False,'POLYLINE')
        with self.assertRaises(ValueError):io.unpack(a+(b[2],),True,'3DFACE')
        with self.assertRaises(ValueError):io.unpack(a+a,True,'POLYLINE')
    def test_center_on_mesh_inside_hole(self):
        import terrain
        square=terrain.triangulate([(x,y,1.) for x,y in ((0,0),(10,0),(10,10),(0,10))])
        mesh=terrain.clipped(square,[[0,0],[10,0],[10,10],[0,10]],[[[3,3],[7,3],[7,7],[3,7]]])
        info=io.summary(mesh)
        self.assertNotEqual(info['area_centroid'],info['label_center'])
        for name in ["1号地","矿区-02","（A）区 1"]:
            self.assertEqual(io.label_spec(name,2.5,info)['center'],info['label_center'])
        for name in ["a\nb",'%d','','x'*61,'abc"','(command "x")']:
            with self.assertRaises(ValueError):io.label_spec(name,2.,info)
    def test_mcp_schema(self):
        tools={i.name:i for i in asyncio.run(s.mcp.list_tools())}
        self.assertEqual(len(tools),26)
        for name in ("inspect_sjw","verify_sjw","list_drawings","inspect_drawing_tin"):
            self.assertTrue(tools[name].annotations.readOnlyHint)
        for name in ("activate_drawing","write_sjw","read_sjw"):
            self.assertFalse(tools[name].annotations.readOnlyHint)
        self.assertEqual(set(tools['read_sjw'].inputSchema['required']),{'path','sha256'})
    def test_target_and_confirmation(self):
        self.assertEqual(tc.app_for_target("123/456/C:\\test\\图1.dwg"),123)
        with self.assertRaises(ValueError):tc.app_for_target("1.dwg")
        doc=NS(FullName="D:\\a\\验收.dwg",Name="验收.dwg")
        tc.check_name(doc,'验收.DWG')
        with self.assertRaises(ValueError):tc.check_name(doc,"another.dwg")
        with self.assertRaises(ValueError):s.inspect_drawing_tin()
        with self.assertRaises(ValueError):s.inspect_drawing_tin("a",drawing_path="b")
        with self.assertRaises(ValueError):s.read_sjw(str(file),'bad',target='x')
    def test_cad_layer_filter_not_lost(self):
        # Real pywin32 Missing truncates Select, so the previous test accidentally
        # saw 9443 unrelated entities. Assert both dispatch and defensive checks.
        owner=7
        foreign=NS(OwnerID=owner,Layer='GCD',ObjectName='AcDbPolyline',Handle='12')
        paper=NS(OwnerID=13,Layer='SJW',ObjectName='AcDbPolyline',Handle='18')
        class Selection(list):
            def Select(inner,mode,p1,p2,k,v):
                self.assertEqual(mode,5)
                self.assertIs(p1,pythoncom.Empty)
                self.assertIs(p2,pythoncom.Empty)
                self.assertEqual(list(k.value),[8,410])
                self.assertEqual(list(v.value),['SJW','Model'])
            def Delete(inner):inner.deleted=True
        selection=Selection([foreign,paper])
        selection.Count=2
        doc=NS(Layers=[NS(Name='SJW',LayerOn=True,Color=1,Lock=False,Freeze=False)],
               ModelSpace=NS(ObjectID=owner,Count=9443),SelectionSets=NS(Add=lambda name:selection))
        r=tc.scan(doc)
        self.assertTrue(selection.deleted)
        self.assertEqual((r["rows"],r["invalid"]),([],[]))
    def test_reject_ambiguous_drawing_copy(self):
        with tempfile.TemporaryDirectory() as td:
            fake=Path(td)/'test.dwg'
            fake.write_bytes(b'not a drawing')
            with self.assertRaisesRegex(ValueError,"文件头"):
                with core.snapshot(str(fake)):pass
            with self.assertRaisesRegex(ValueError,"drawing_sha256"):
                core.put(str(fake),"",str(Path(td)/'output.dwg'),[a],io.summary([a]),None,True,False,False)
            with self.assertRaisesRegex(ValueError,"覆盖"):
                core.put(str(fake),"",str(fake),[a],io.summary([a]),None,True,False,False)
            self.assertEqual(fake.read_bytes(),b'not a drawing')

if __name__=='__main__':unittest.main(verbosity=2)

