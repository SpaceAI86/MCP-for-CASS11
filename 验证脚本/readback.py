"""Audit saved drawings without opening them for editing. Generate local, geometry-only JSON for the handbook."""
import math,json,sys,collections,time
from pathlib import Path
import win32com.client as com
import win32process
import shapely as sh
dev=Path(__file__).resolve().parent
sys.path.insert(0,str(dev.parent))
import cad_cartography as cc,cartography as cg,terrain as tr,server as s,cad_terrain as ct
out=Path(sys.argv[1])
a=com.GetActiveObject("AutoCAD.Application.24")
assert win32process.GetWindowThreadProcessId(a.HWND)[1]==int(sys.argv[2]) and a.GetAcadState().IsQuiescent
entries=[]
for f in sorted((out/'图纸').glob('*.dwg')):
    if f.stem[:2] not in sys.argv[3:] and len(sys.argv)>3:continue
    db=a.GetInterfaceObject("ObjectDBX.AxDbDocument.24")
    db.Open(str(f))
    start=time.perf_counter()
    counts=collections.Counter()
    curves=[]
    labels=[]
    patches=[]
    solids=collections.Counter()
    xyText=[]
    paths=[]
    coords=[]
    for ob in db.ModelSpace:
        name=ob.ObjectName
        layer=ob.Layer
        counts[(name,layer)]+=1
        if name=='AcDbSolid':
            xyz=ob.Coordinates
            pts=list(zip(xyz[::3],xyz[1::3]))
            poly=[pts[i] for i in (0,1,3,2)]
            kind="cut" if layer.endswith('_CUT') else 'fill'
            solids[kind]+=sh.Polygon(poly).area
            patches.append(dict(k=kind,pts=poly))
        elif name=='AcDbText' and layer=='DGX':
            x,y,h=ob.TextAlignmentPoint
            text=ob.TextString
            code=ct.get_xdata(ob)
            assert abs(h-float(text))<2e-6 and code[1][1]=='201200'
            labels.append(dict(x=x,y=y,h=h,text=text,r=ob.Rotation))
        elif name=='AcDbText':
            xyText.append(dict(text=ob.TextString,ht=ob.Height,at=ob.TextAlignmentPoint if ob.Alignment else ob.InsertionPoint,
                               color=ob.Color,align=ob.Alignment))
        elif name in ('AcDb2dPolyline','AcDbPolyline') and layer=='DGX':
            row=cc.path_from(ob,8)
            path=cg.shape(row)
            assert math.isclose(path.length,ob.Length,abs_tol=1e-6,rel_tol=1e-6)
            assert path.is_simple and row['code'] in ('201101','201102')
            curves.append(dict(h=row['height'],xy=list(path.coords),index=row["index"],closed=row["closed"],fit=row["fit"]))
            paths.append(path)
        elif name=='AcDbPolyline':
            cs=ob.Coordinates
            pts=list(zip(cs[::2],cs[1::2]))
            if ob.Closed:pts.append(pts[0])
            coords.append(dict(xy=pts,layer=layer,color=ob.Color))
    rec=dict(drawing=f.name,entities=sum(counts.values()),counts={x+'/'+y:n for (x,y),n in counts.items()})
    if curves:
        collisions=sum(paths[i].intersects(paths[j]) for i in range(len(paths)) for j in range(i) if curves[i]['h']!=curves[j]['h'])
        assert collisions==0
        rec.update(crossings=collisions,closed=sum(x['closed'] for x in curves),labels=len(labels))
        if f.stem.startswith("02"):
            raw=tr.contours(s.new_mesh("",str(out/'样例数据'/'hills.dat'),s.inspect_dat(str(out/'样例数据'/'hills.dat'))['sha256'],None)[0],.5,0,5)
            assert all(c['fit']=='bspline' for c in curves) and len(curves)==40 and len(labels)==66
            dists=[sh.hausdorff_distance(g,cg.shape(r),densify=.5) for g,r in zip(paths,raw,strict=True)]
            assert max(dists)<.4+1e-7
            rec.update(max_offset_m=max(dists))
            geo=dict(curves=curves,labels=labels,raw=raw)
            (dev/'hill-xy.json').write_text(json.dumps(geo,ensure_ascii=False),encoding='utf-8')
    if solids:
        name={3:"方格网法",4:"两期土方",5:"起伏地形方格网",6:"起伏地形两期对比"}[int(f.stem[:2])]
        meta=json.loads((out/'计算书'/name/'summary.json').read_text(encoding='utf8'))['summary']
        rec.update(coloured_area=dict(solids))
        for k in ("cut","fill"):
            assert math.isclose(solids[k],meta[k+"_area_m2"],abs_tol=1e-5,rel_tol=1e-8),(f,k,solids[k],meta[k+"_area_m2"])
        (dev/(f.stem[:2]+'-map.json')).write_text(json.dumps(dict(patches=patches,labels=xyText,coords=coords),ensure_ascii=False),encoding='utf-8')
    print(f.name,'OK',rec['entities'],'time',round(time.perf_counter()-start,1),'areas',dict(solids),flush=True)
    entries.append(rec)
    del db
if len(entries)==6:
    (out/'验证记录'/'dwg-readback.json').write_text(json.dumps(entries,ensure_ascii=False,indent=2),encoding='utf8')

