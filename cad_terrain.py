"""CASS11-specific drawing formats, local AutoCAD 2021 / South CASS 11.0.0.8."""
from pathlib import Path
import math
import re
import time
import pythoncom
import win32com.client as com

def get_xdata(obj,app="SOUTH"):
    t=com.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_VARIANT,None)
    v=com.VARIANT(pythoncom.VT_BYREF|pythoncom.VT_VARIANT,None)
    result=obj.GetXData(app,t,v)
    types,values=result if result else (t.value,v.value)
    return list(zip(types,values)) if values else []

def south(obj,code):
    types=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_I2,[1001,1000,1001,1071])
    vals=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,["SOUTH",code,"S_GXRQ",int(time.time())])
    obj.SetXData(types,vals)
    assert get_xdata(obj)[1][1]==code

def height_template(d,ms):
    """Clone a block created locally by CASS ZHKZD. Preserve reference attributes."""
    db=d.Application.GetInterfaceObject("ObjectDBX.AxDbDocument.24")
    db.Open(str(Path(__file__).with_name("gc200-seed.dwg")))
    source=db.ModelSpace.Item(0)
    if source.Name.upper()!="GC200" or source.Layer.upper()!="GCD":
        raise ValueError("本机高程块模板无效。")
    copied=db.CopyObjects(com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_DISPATCH,[source]),ms)
    return com.Dispatch(copied[0][0])

def height(obj,row,scale,decimals,vec):
    xyz=row["enh"]
    text=f"{xyz[2]:.{decimals}f}"
    obj.Move(vec(obj.InsertionPoint),vec(xyz))
    ratio=scale/1000./obj.XScaleFactor
    if ratio!=1.:obj.ScaleEntity(vec(xyz),ratio)
    attr=obj.GetAttributes()[0]
    attr.TextString=text
    attr.Update()
    obj.SetXData(com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_I2,[1001,1000,1000,1001,1071]),
                 com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,["SOUTH","202101",row["id"],"S_GXRQ",int(time.time())]))
    obj.Update()
    if (obj.Name.upper()!="GC200" or obj.Layer.upper()!="GCD"
        or attr.TagString.lower()!="height" or attr.TextString!=text
        or any(abs(a-b)>1e-8 for a,b in zip(obj.InsertionPoint,xyz))
        or [v for k,v in get_xdata(obj) if k==1000]!=['202101',row['id']]):
        raise RuntimeError("高程块回读不符，已停止。")
    return obj.Handle

def read_source(d,handles,xyz):
    if not handles or len(handles)>10000 or not all(re.fullmatch("[0-9a-fA-F]{1,16}",h) for h in handles):
        raise ValueError("请传入高程块或三角网的十六进制句柄。")
    points,tris=[],[]
    for h in handles:
        ob=d.HandleToObject(h)
        if ob.OwnerID!=d.ModelSpace.ObjectID:raise ValueError("仅接受模型空间中的图元。")
        if ob.ObjectName=="AcDbBlockReference" and ob.Name.upper()=="GC200" and ob.Layer.upper()=="GCD":
            if "202101" not in [v for k,v in get_xdata(ob) if k==1000]:
                raise ValueError(f"{h} 缺少 SOUTH 高程编码。")
            points.append(xyz(ob.InsertionPoint))
        elif ob.ObjectName=="AcDb3dPolyline" and ob.Layer.upper()=="SJW" and ob.Closed and len(ob.Coordinates)==9:
            cs=ob.Coordinates
            tris.append(tuple(xyz(cs[i:i+3]) for i in (0,3,6)))
        else:raise ValueError(f"{h} 并非可用的 GCD 高程块或 SJW 三角形。")
    if points and tris:raise ValueError("请选择同一类输入，不能混用点和三角形。")
    return points,tris



def draw_triangle(ms,t,vec):
    obj=ms.Add3DPoly(vec([v for pt in t for v in pt]))
    obj.Layer="SJW"
    obj.Closed=True
    return obj.Handle

def draw_contour(ms,line,vec):
    obj=ms.AddLightWeightPolyline(vec([v for pt in line['xy'] for v in pt]))
    obj.Layer="DGX"
    obj.Elevation=line['height']
    obj.Closed=line['closed']
    obj.Color=3 if line['index'] else 256
    south(obj,"201102" if line['index'] else "201101")
    return obj.Handle

