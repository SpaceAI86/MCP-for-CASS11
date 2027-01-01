"""CASS-native editable DGX contour and text I/O. Never run arbitrary commands."""
import math
import re
from uuid import uuid4
import pythoncom
import win32com.client as com
import shapely as sh
import cartography as cg
import cad_terrain as ct

def get_segs(d):
    segs=int(d.GetVariable("SPLINESEGS"))
    if not 1<=segs<=1024:
        raise ValueError("当前 SPLINESEGS 非标准，无法核对拟合效果，请先在测试图设为 8。")
    return segs

def check_handles(handles):
    if not handles or len(handles)>5000 or not all(re.fullmatch(r'[0-9A-Fa-f]{1,16}',x) for x in handles):
        raise ValueError("需要 1 至 5000 个等高线十六进制句柄。")
    if len(set(int(x,16) for x in handles))!=len(handles):
        raise ValueError("存在重复句柄。")

def path_from(obj,segs,strict=True):
    if obj.ObjectName not in ('AcDbPolyline','AcDb2dPolyline'):
        raise ValueError(f"{obj.Handle} 不是 CASS 等高线多段线。")
    if max(abs(a-b) for a,b in zip(obj.Normal,(0,0,1)))>1e-8:
        raise ValueError("只支持法向朝上的平面等高线。")
    cs=obj.Coordinates
    old=obj.ObjectName=='AcDb2dPolyline'
    mode=int(obj.Type) if old else 0
    step=3 if old else 2
    pts=list(zip(cs[::step],cs[1::step]))
    if mode not in (0,3) or len(pts)<2:
        raise ValueError("仅支持原始折线和三次拟合的等高线。")
    if strict and mode==0 and any(abs(obj.GetBulge(i))>1e-10 for i in range(len(pts)-int(not obj.Closed))):
        raise ValueError("所选折线含圆弧段，拒绝按直线代替。")
    data=[str(v) for k,v in ct.get_xdata(obj) if k==1000]
    code=data[0] if data else ''
    if strict and code not in ('201101','201102','201103') and (code or obj.Layer.upper()!="DGX"):
        raise ValueError(f"{obj.Handle} 不是 DGX 等高线或未标注等高线编码。")
    line=cg.as_line(pts,float(obj.Elevation),bool(obj.Closed),code=="201102" or (not code and obj.Color==3),
                    fit='bspline' if mode==3 else 'linear',segs=segs,source_handle=obj.Handle,
                    code=code,source_color=obj.Color)
    if mode==3:
        line["length"]=cg.shape(line).length
        if strict and not math.isclose(line['length'],float(obj.Length),rel_tol=1e-6,abs_tol=1e-6):
            raise ValueError(f"{obj.Handle} 的样条分段与系统设置不同，未据此定位注记。")
    return line

def read_lines(d,handles):
    check_handles(handles)
    owner=d.ModelSpace.ObjectID
    segs=get_segs(d)
    out=[]
    for h in handles:
        ob=d.HandleToObject(h)
        if ob.OwnerID!=owner:raise ValueError("请选择模型空间图元。")
        out.append(path_from(ob,segs))
    return out

def nearby(d,exclude,with_lines=True):
    """Use a transient, filtered selection without modifying the user's selection."""
    out=[]
    other=[]
    omitted=set(int(x,16) for x in exclude)
    owner=d.ModelSpace.ObjectID
    segs=get_segs(d) if with_lines else 8
    sel=d.SelectionSets.Add('MCP_'+uuid4().hex[:12])
    try:
        types='TEXT,MTEXT,INSERT'+(',POLYLINE,LWPOLYLINE' if with_lines else '')
        keys=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_I2,[0])
        vals=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[types])
        sel.Select(5,pythoncom.Empty,pythoncom.Empty,keys,vals)
        for obj in sel:
            if obj.OwnerID!=owner or int(obj.Handle,16) in omitted:continue
            if obj.ObjectName in ('AcDbText','AcDbMText','AcDbBlockReference'):
                try:lo,hi=obj.GetBoundingBox()
                except Exception:continue
                if hi[0]>lo[0] and hi[1]>lo[1]:
                    out.append(sh.box(lo[0],lo[1],hi[0],hi[1]))
            elif with_lines and obj.Layer.upper() in ('DGX','MCP_DGX_FIT') and obj.ObjectName in ('AcDbPolyline','AcDb2dPolyline'):
                try:other.append(cg.shape(path_from(obj,segs,strict=False)))
                except (ValueError,AttributeError):
                    lo,hi=obj.GetBoundingBox()
                    other.append(sh.box(lo[0],lo[1],hi[0],hi[1]))
    finally:
        sel.Delete()
    return out,other

def source_handles(d,handles):
    """Exclude only exact legacy source references of the selected copies."""
    result=[]
    for h in handles:
        ob=d.HandleToObject(h)
        for code,value in ct.get_xdata(ob,"MCP_DGX_SRC"):
            if code!=1005 or not re.fullmatch("[0-9a-fA-F]{1,16}",str(value)):continue
            try:
                old=d.HandleToObject(str(value))
                if (old.ObjectName in ("AcDb2dPolyline","AcDbPolyline") and
                    old.OwnerID==d.ModelSpace.ObjectID and
                    math.isclose(old.Elevation,ob.Elevation,rel_tol=0,abs_tol=1.e-8)):
                    result.append(str(value))
            except (pythoncom.com_error,AttributeError,KeyError):
                # A source can have been erased or purged since the copy was saved.
                continue
    return result

def add_contour(ms,row,vec,layer="DGX"):
    if row.get("fit")=="bspline":
        obj=ms.AddPolyline(vec([v for x,y in row["xy"] for v in (x,y,0.)]))
    else:
        obj=ms.AddLightWeightPolyline(vec([v for p in row["xy"] for v in p]))
    obj.Layer=layer
    obj.Closed=row['closed']
    obj.Elevation=row["height"]
    if row.get('fit')=='bspline':
        obj.Type=3
        if obj.Type!=3 or not math.isclose(obj.Length,row['length'],abs_tol=1e-6,rel_tol=1e-6):
            raise RuntimeError("CAD 拟合线和预览长度不一致，请复核图纸。")
    obj.Color=row.get('source_color',3 if row["index"] else 256)
    ct.south(obj,row.get('code') or ('201102' if row["index"] else '201101'))
    if row.get("source_handle"):
        # DXF 1005 lets AutoCAD remap this link when copying drawings.
        types=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_I2,[1001,1005])
        vals=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,["MCP_DGX_SRC",row["source_handle"]])
        obj.SetXData(types,vals)
    return obj.Handle

def text_style(d):
    styles={st.Name for st in d.TextStyles}
    return next((s for s in ("正等线体","HZ","STANDARD","Standard") if s in styles),d.ActiveTextStyle.Name)

def add_label(ms,label,vec,style,layer="DGX"):
    pt=vec([label["x"],label["y"],label["height"]+1e-6])
    ob=ms.AddText(label['text'],pt,label["text_height"])
    ob.Layer=layer
    ob.StyleName=style
    ob.Height=label['text_height']
    ob.ScaleFactor=.8
    ob.Alignment=4
    ob.TextAlignmentPoint=pt
    ob.Rotation=label["angle"]
    ob.Color=256
    ct.south(ob,"201200")
    return ob.Handle

