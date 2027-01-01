"""Shared plan geometry for model-space, vector proof and soil reports."""
import math
from collections import Counter
import shapely as sh
from surfaces import parts
from cad_cartography import text_style

def outlines(mask):
    for p in parts(mask):
        yield list(p.exterior.coords)
        for ring in p.interiors:yield list(ring.coords)

def distance_height(result,h):
    xmin,ymin,xmax,ymax=result["mask"].bounds
    meta=result['summary']
    width=max(xmax-xmin,ymax-ymin)
    if h is not None:
        if not math.isfinite(h) or h<=0:raise ValueError("图面字高必须大于零。")
        return h
    return min(width*.018,meta.get('cell_size_m',width)*.055)

def plan(result,text_height=None,annotate_nodes=True,shading=True):
    """Return a 2D cartographic plan without moving any survey point."""
    meta=result['summary']
    grid=meta['method']=='square_grid'
    xmin,ymin,xmax,ymax=result["mask"].bounds
    h=distance_height(result,text_height)
    ink=[]
    skipped=0
    def text(x,y,t,color="ink",size=h,align="mid",role="anno"):
        ink.append(dict(kind="text",p=(x,y),text=t,color=color,size=size,align=align,role=role))
    def line(v,color,role):
        if len(v)>=2:ink.append(dict(kind="line",xy=v,color=color,role=role))
    if shading:
        for tag,poly in result["patches"] or []:
            ink.append(dict(kind='fill',xy=poly,color=tag+'_tint',role=tag))
    for xy in result.get("grid_lines",[]):line(xy,"grid","grid")
    for xy in outlines(result["mask"]):line(xy,"ink","outline")
    for xy in result["zero_lines"]:line(xy,"zero","zero")
    if grid:
        s=meta["cell_size_m"]
        for cell in result['cells']:
            x,y=cell['center']
            if cell['area_m2']<max(h*h*22.,.08*s*s):
                skipped+=1
                continue
            v=[]
            if cell["cut_m3"]>=.005:v.append(("W="+format(cell['cut_m3'],'.2f'),"cut"))
            if cell["fill_m3"]>=.005:v.append(("T="+format(cell['fill_m3'],'.2f'),"fill"))
            if not v:v=[("0.00","grid")]
            if not cell["full"]:
                minx=min(result["nodes"][k-1][0] for k in cell['nodes'])
                maxx=max(result["nodes"][k-1][0] for k in cell['nodes'])
                if maxx-minx<h*max(len(t) for t,_ in v)*.75:
                    skipped+=1
                    continue
            for i,(t,color) in enumerate(v):text(x,y+(len(v)-1-2*i)*h*.83,t,color)
        if annotate_nodes:
            occupied=set()
            for x,y,z,d in result['nodes']:
                key=(round(x/(h*5)),round(y/(h*3)))
                if key in occupied:
                    skipped+=1
                    continue
                occupied.add(key)
                text(x+h*.4,y+h*.8,f"{z:.2f}","ink",h*.68,'left','node')
                text(x+h*.4,y-h*.8,f"{d:.2f}","design",h*.68,'left','node')
        if abs(meta['angle_deg']%360)<1e-9 and s>=10*h:
            gx,gy=meta['grid_origin']
            west=gx+s*math.floor((xmin-gx)/s+1e-10)
            south=gy+s*math.floor((ymin-gy)/s+1e-10)
            for r in result['row_totals']:
                y=min(ymax-h,max(ymin+h,south+(r['row']-.5)*s))
                text(xmax+h*9,y+h*.84,f"W {r['cut_m3']:.2f}","cut",.85*h,'mid','summary')
                text(xmax+h*9,y-h*.84,f"T {r['fill_m3']:.2f}","fill",.85*h,'mid','summary')
            for c in result['column_totals']:
                x=min(xmax-s*.35,max(xmin+s*.35,west+(c['col']-.5)*s))
                text(x,ymin-h*4.8,f"W {c['cut_m3']:.2f}","cut",.85*h,'mid','summary')
                text(x,ymin-h*6.4,f"T {c['fill_m3']:.2f}","fill",.85*h,'mid','summary')
    else:
        for sign in ("cut","fill"):
            selection=[p for tag,p in result['patches'] if tag==sign]
            if selection and len(selection)<15000:
                union=sh.union_all([sh.Polygon(p) for p in selection],grid_size=1.e-8)
                for piece in parts(union):
                    if piece.area<25*h*h:continue
                    spot=sh.maximum_inscribed_circle(piece,tolerance=h*.12)
                    if spot.length>h*1.65:
                        x,y=spot.coords[0]
                        text(x,y,'挖方' if sign=='cut' else '填方',sign,h*1.1)
    # Summary outside the work boundary. All quantities are horizontal projection values.
    th=min(h*1.18,max(xmax-xmin,ymax-ymin)/42)
    heading="方格网土方计算" if grid else "两期土方对比"
    text(xmin,ymax+th*9,heading,"ink",th*1.7,"left","summary")
    info=f"面积 {meta['area_m2']:.2f} m²"
    info+=f"    格宽 {meta['cell_size_m']:g} m" if grid else "    一期减二期"
    text(xmin,ymax+th*6.45,info,"ink",th,"left","summary")
    text(xmin,ymax+th*4.45,f"挖 W {meta['cut_m3']:.2f}    填 T {meta['fill_m3']:.2f}    净挖 {meta['net_cut_minus_fill_m3']:.2f} m³","ink",th,"left","summary")
    return ink,skipped

def draw(ms,result,vec,guard,text_height=None,annotate_nodes=True,shading=True):
    ink,skipped=plan(result,text_height,annotate_nodes,shading)
    if len(ink)>12000:raise ValueError("图面超过 12000 个图元，请缩小范围，或只导出报告。")
    grid=result["summary"]["method"]=="square_grid"
    root="FGW" if grid else "MCP_EPOCH"
    layers=dict(grid=root,outline=root,anno=root,cut=root+"_CUT",fill=root+"_FILL",zero=root+"_ZERO",
                node=root+"_Z",summary=root+"_SUMMARY")
    colors=dict(cut=1,fill=5,zero=3,grid=8,ink=7,design=4,cut_tint=17,fill_tint=157)
    d=ms.Document
    style=text_style(d)
    existing={o.Name.upper():o for o in d.Layers}
    names=sorted({layers[q["role"]] for q in ink})
    for name in names:
        if name in existing:
            layer=existing[name]
            if layer.Lock or layer.Freeze or not layer.LayerOn:raise ValueError(f"图层 {name} 不可用。")
    guard()
    for name in names:
        if name not in existing:d.Layers.Add(name)
    handles=[]
    counts=Counter()
    def v(p):return vec([p[0],p[1],0.])
    for i,q in enumerate(ink):
        if i%30==0:guard()
        if q['kind']=='text':
            p=v(q['p'])
            text=q["text"].replace('²','2').replace('³','3')
            obj=ms.AddText(text,p,q['size'])
            obj.StyleName=style
            obj.Height=q['size']
            obj.ScaleFactor=.83
            if q["align"]=="mid":
                obj.Alignment=4
                obj.TextAlignmentPoint=p
        elif q['kind']=='line':
            pts=q['xy']
            close=pts[0]==pts[-1] and len(pts)>3
            if close:pts=pts[:-1]
            obj=ms.AddLightWeightPolyline(vec([v for pt in pts for v in pt[:2]]))
            obj.Elevation=0.
            obj.Closed=close
        elif q['kind']=='fill':
            pts=q['xy']
            if len(pts) not in (3,4):raise ValueError("分色多边形顶点无效。")
            obj=ms.AddSolid(v(pts[0]),v(pts[1]),v(pts[-1]),v(pts[2]))
        obj.Layer=layers[q['role']]
        obj.Color=colors[q['color']]
        handles.append(obj.Handle)
        counts[obj.Layer]+=1
    guard()
    return dict(drawn=len(handles),layer_counts=dict(counts),handles=handles[:100],handles_truncated=len(handles)>100,
                skipped_small_labels=skipped,saved=False)

