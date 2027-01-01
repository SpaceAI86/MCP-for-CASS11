"""Targeted CASS11/AutoCAD 2021 sessions and drawing I/O, no arbitrary command port."""
from pathlib import Path
import math
import time
import re
from uuid import uuid4
import pythoncom
import pywintypes
import win32com.client as com
import win32process
import win32gui
import cad_terrain as ct
import cad_cartography as cc
import tin_io as io

def pid(app):
    return win32process.GetWindowThreadProcessId(app.HWND)[1]

def app_for_target(target):
    if target is None:return None
    t=target.split('/',2)
    if len(t)!=3 or not t[0].isdigit() or not t[1].lstrip('-').isdigit() or not t[2]:
        raise ValueError("目标图纸不匹配，请重新使用 list_drawings 核对完整 target。")
    return int(t[0])

def applications(extra=False):
    """Use only already-running COM objects. Do not open a path via GetObject."""
    seen=set()
    try:
        a=com.GetActiveObject('AutoCAD.Application.24')
        n=pid(a)
        seen.add(n)
        yield a
    except (pywintypes.com_error,AttributeError,pywintypes.error):
        pass
    if not extra:return
    rot=pythoncom.GetRunningObjectTable()
    ctx=pythoncom.CreateBindCtx(0)
    for mon in rot.EnumRunning():
        try:
            name=mon.GetDisplayName(ctx,None)
            if not (name.casefold().endswith('.dwg') or name.upper()=="!{8B4929F8-076F-4AEC-AFEE-8928747B7AE3}"):
                continue
            obj=com.Dispatch(rot.GetObject(mon).QueryInterface(pythoncom.IID_IDispatch))
            a=obj.Application
            hwnd=a.HWND
            n=pid(a)
            if n in seen or not win32gui.GetClassName(hwnd).startswith("AfxMDIFrame"):continue
            if not str(a.Version).startswith('24.0'):continue
            seen.add(n)
            yield a
        except (pywintypes.com_error,AttributeError,TypeError,pywintypes.error):
            continue

def connection(requested=None):
    for a in applications(extra=requested is not None):
        if requested is None or pid(a)==requested:return a
    raise RuntimeError("没有连接到指定的 CASS11 实例。请用 list_drawings 核对可访问的进程。"
       "不同权限或独立实例可能无法直接连接。可以指定 drawing_path 在磁盘副本上读写，或在与 Codex 同权限的 CASS11 中打开工作副本。")

def enumerate_docs(key,windows,arx):
    result=[]
    access=set()
    for a in applications(extra=True):
        n=pid(a)
        try:
            if not a.GetAcadState().IsQuiescent:
                result.append(dict(pid=n,accessible=False,reason="CAD 正忙，请先结束命令或文件对话框。"))
                continue
            active=a.ActiveDocument.HWND if a.Documents.Count else None
            ready='cass10.arx' in arx(a)
            docs=[]
            for d in a.Documents:
                docs.append(dict(name=d.Name,path=d.FullName or "",target=key(a,d),active=d.HWND==active,
                                  read_only=bool(d.ReadOnly),unsaved=not bool(d.Saved)))
            result.append(dict(pid=n,accessible=True,visible=bool(a.Visible),cass_loaded=ready,documents=docs))
            access.add(n)
        except (pywintypes.com_error,AttributeError) as e:
            result.append(dict(pid=n,accessible=False,reason="实例暂不可读，请检查模态框及权限。"))
    wins=windows()
    for w in wins:w["accessible"]=w["pid"] in access
    return dict(instances=result,windows=wins,unreachable=[w["pid"] for w in wins if not w['accessible']],
        note="仅可切换能返回完整 target 的文档。只有标题不表示已连接。可用 drawing_path 读取已保存的 DWG，另存新图，不会覆盖源图。")

def activate(target,key,arx):
    wanted=app_for_target(target)
    a=connection(wanted)
    if not a.GetAcadState().IsQuiescent or "cass10.arx" not in arx(a):
        raise RuntimeError("目标实例忙碌或没有加载 CASS11。")
    if a.Documents.Count and a.ActiveDocument.GetVariable("CMDACTIVE"):
        raise RuntimeError("当前仍有活动命令，停止切图。")
    matches=[d for d in a.Documents if key(a,d)==target]
    if len(matches)!=1:raise ValueError("目标图纸不匹配。请刷新 list_drawings，未激活任何其他图纸。")
    if a.ActiveDocument.HWND!=matches[0].HWND:matches[0].Activate()
    if key(a,a.ActiveDocument)!=target:raise RuntimeError("未切至指定文档，未执行任何绘图。")
    return a

def layer_info(layer):
    return dict(on=bool(layer.LayerOn),locked=bool(layer.Lock),frozen=bool(layer.Freeze),color=int(layer.Color))

def object_row(obj):
    name=obj.ObjectName
    if name=="AcDb3dPolyline":
        if int(obj.Type)!=0:raise ValueError("曲线拟合网片不可直接用作三角形。")
        pts=obj.Coordinates
        closed=bool(obj.Closed)
        kind="POLYLINE"
    elif name in ("AcDbFace","AcDb3dFace"):
        pts=obj.Coordinates
        closed=True
        kind="3DFACE"
    else:raise ValueError("不是三维网片。")
    coords=[pts[j:j+3] for j in range(0,len(pts),3)]
    tag=next((v for k,v in ct.get_xdata(obj,io.TAGS) if k==1000 and isinstance(v,str)), '')
    return io.entry(obj.Handle,io.unpack(coords,closed,kind),tag)

def scan(doc):
    layers={item.Name.upper():layer_info(item) for item in doc.Layers if item.Name.upper() in ("SJW",io.LABEL_LAYER)}
    space=doc.ModelSpace
    owner=space.ObjectID
    data=dict(rows=[],invalid=[],ignored=0,model_entities=space.Count,
              layer_state=layers.get('SJW'),label_layer_state=layers.get(io.LABEL_LAYER))
    if "SJW" not in layers:return data
    subset=doc.SelectionSets.Add('MCP_NET_'+uuid4().hex[:12])
    try:
        keys=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_I2,[8,410])
        vals=com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,['SJW','Model'])
        # In pywin32 late binding Missing truncates all trailing arguments,
        # including the DXF filters. Empty keeps the layer filters in the call.
        subset.Select(5,pythoncom.Empty,pythoncom.Empty,keys,vals)
        if subset.Count>io.MAX_TRIANGLES:
            raise ValueError("SJW 图层图元过多，请按测区分图。")
        for obj in subset:
            if obj.OwnerID!=owner or obj.Layer.upper()!="SJW":continue
            if obj.ObjectName not in ("AcDb3dPolyline","AcDbFace","AcDb3dFace","AcDbPolyline","AcDb2dPolyline"):
                data['ignored']+=1
                continue
            try:data["rows"].append(object_row(obj))
            except (ValueError,AttributeError):data['invalid'].append(obj.Handle)
    finally:
        subset.Delete()
    data['rows'].sort(key=lambda e:int(e['handle'],16))
    if space.Count!=data['model_entities']:raise RuntimeError("扫描过程中图元数变化，请重新检查。")
    return data

def mark(obj,tag):
    obj.SetXData(com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_I2,[1001,1000]),
                 com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_VARIANT,[io.TAGS,tag]))

def check_name(doc,expected):
    if expected and expected.casefold() not in ((doc.FullName or "").casefold(),doc.Name.casefold()):
        raise ValueError("指定图纸名与活动文档不匹配，未写入。")

def verify_view(doc):
    if doc.ActiveSpace!=1 or not doc.GetVariable("WORLDUCS") or abs(float(doc.GetVariable('VIEWTWIST')))>1e-7 or math.dist(doc.GetVariable('VIEWDIR'),(0,0,1))>1.e-7:
        raise ValueError("自动定位要求模型空间、世界坐标系及俯视图，或指定 zoom=false 保持原视图。")

def actual_view(doc):
    # ActiveViewport can retain the old stored view after a minimize/restore.
    # The editor's system variables describe what the user actually sees.
    ctr=doc.GetVariable("VIEWCTR")
    h=float(doc.GetVariable("VIEWSIZE"))
    width,height=map(float,doc.GetVariable("SCREENSIZE")[:2])
    if min(h,width,height)<=0 or not all(map(math.isfinite,(h,width,height,*ctr[:2]))):
        raise RuntimeError("无法读取 CAD 窗口的视图，请恢复窗口或指定 zoom=false。")
    return dict(center=list(ctr[:2]),height=h,width=h*width/height,source="VIEWCTR/VIEWSIZE/SCREENSIZE")

def framed(view,bounds):
    cx,cy=view['center']
    h,w=view['height'],view['width']
    if min(h,w)<=0:return False
    l,b,r,t=bounds
    x,y,u,v=io.padded(bounds)
    desired=max(v-y,(u-x)*h/w)
    return (cx-w/2<=l<=r<=cx+w/2 and cy-h/2<=b<=t<=cy+h/2 and
            math.dist((cx,cy),((l+r)/2,(b+t)/2))<=max(.00001,.01*desired) and
            .90*desired<=h<=1.12*desired)

def await_editor_size(doc,guard):
    # The minimized client rectangle may still be reported after WindowState
    # changes. Do not zoom until a normal rectangle has settled.
    start=time.monotonic()
    last=None
    changed=start
    while time.monotonic()-start<6.0:
        guard()
        size=tuple(doc.GetVariable("SCREENSIZE")[:2])
        now=time.monotonic()
        if size!=last:
            last=size
            changed=now
        if min(size)>100 and now-start>=1.0 and now-changed>=.48:return
        time.sleep(.12)
    raise RuntimeError("CAD 窗口尚未恢复正常尺寸，请先恢复窗口再定位。")

def frame_view(doc,bounds,guard,vec):
    verify_view(doc)
    guard()
    a=doc.Application
    restored=False
    if a.Visible and win32gui.IsIconic(a.HWND):
        a.WindowState=3  # acMax, for an explicit zoom on a minimized CAD window
        restored=True
        guard()
        await_editor_size(doc,guard)
    x,y,u,v=io.padded(bounds)
    initial_visible=bool(a.Visible)
    for method in ("already_framed","zoom_window","viewport","zoom_window"):
        guard()
        if method=="zoom_window":
            try:a.ZoomWindow(vec([x,y,0.]),vec([u,v,0.]))
            except pywintypes.com_error:continue
        elif method=="viewport":
            vp=doc.ActiveViewport
            pixels=doc.GetVariable("SCREENSIZE")
            aspect=float(pixels[0])/max(1.,float(pixels[1]))
            if aspect<=0:raise RuntimeError("CAD 窗口没有可用的模型视图。")
            height=max(v-y,(u-x)/aspect)
            vp.Center=vec([(x+u)/2,(y+v)/2])
            vp.Height=height
            vp.Width=height*aspect
            guard()
            doc.ActiveViewport=vp
        if method!="already_framed":
            doc.Regen(0)
        guard()
        view=actual_view(doc)
        if framed(view,bounds):
            if initial_visible:
                time.sleep(.55 if restored else .22)
                guard()
                if win32gui.IsIconic(a.HWND):
                    raise RuntimeError("定位时 CAD 窗口再次最小化，请先恢复窗口。")
                view=actual_view(doc)
                if not framed(view,bounds):continue
            return dict(**view,restored=restored,method=method,screen_verified=initial_visible,
                        cad_view_verified=True,visible=initial_visible)
    raise RuntimeError("实际视图未定位至网区。请恢复 CAD 窗口，或指定 zoom=false 保留原视图。")

def label_style(doc):
    import os
    names={}
    for st in doc.TextStyles:
        name=st.Name
        if not name or '|' in name:continue
        names[name.upper()]=name
        if Path(st.FontFile).name.casefold()=="simhei.ttf":return name
    if "MCP_SJW_CN" not in names and (Path(os.environ.get("WINDIR","C:/Windows"))/"Fonts/simhei.ttf").is_file():
        style=doc.TextStyles.Add("MCP_SJW_CN")
        style.FontFile="simhei.ttf"
        style.Height=0.
        return style.Name
    return names.get('HZ',cc.text_style(doc))

def add_live(doc,space,guard,vec,tris,stats,label,zoom,before):
    """Read actual entities back. Only roll back objects just added by this call."""
    if len(tris)>io.MAX_LIVE:raise ValueError("实时绘制上限为 5000 片。可分区或改用 drawing_path 生成 DWG 副本。")
    if zoom:verify_view(doc)
    guard()
    if space.Count!=before['model_entities']:raise RuntimeError("检查后图面已变化，请重新检查。")
    made=[]
    rows=[]
    tag=stats['geometry_sha256'][:16]
    result=dict(layer="SJW",drawn=0,handles=[],label_handle=None,zoomed=False,saved=False,preview=False)
    try:
        for i,tri in enumerate(tris):
            if not i%20:guard()
            obj=space.Add3DPoly(vec([n for pt in tri for n in pt]))
            made.append(obj)
            obj.Layer="SJW"
            obj.Closed=True
            obj.Color=256
            mark(obj,tag)
            result["handles"].append(obj.Handle)
        if label:
            guard()
            if before.get("label_layer_state") is None:
                layer=doc.Layers.Add(io.LABEL_LAYER)
                layer.Color=7
            pt=vec([*label['center'],0.])
            obj=space.AddText(label['text'],pt,label['height'])
            made.append(obj)
            obj.Layer=io.LABEL_LAYER
            obj.StyleName=label_style(doc)
            obj.Height=label['height']
            obj.Alignment=4
            obj.TextAlignmentPoint=pt
            obj.Color=7
            mark(obj,tag)
            obj.Update()
            result['label_handle']=obj.Handle
        guard()
        for j,h in enumerate(result["handles"]):
            if j%25==0:guard()
            obj=doc.HandleToObject(h)
            if obj.Layer.upper()!='SJW' or obj.OwnerID!=space.ObjectID or not obj.Closed:
                raise RuntimeError("写入对象并非 SJW 模型空间闭合网片。")
            r=object_row(obj)
            if r['tag']!=tag:raise RuntimeError("网组标识校核失败。")
            rows.append(r)
        check=io.compare_geometry(tris,[r["tri"] for r in rows])
        if label:
            ob=doc.HandleToObject(result['label_handle'])
            if (ob.TextString!=label["text"] or ob.Alignment!=4 or ob.Layer.upper()!=io.LABEL_LAYER or
                   math.dist(ob.TextAlignmentPoint[:2],label['center'])>1.e-7 or abs(ob.Height-label['height'])>1.e-7):
                raise RuntimeError("标注读回未通过核对。")
        guard()
        if space.Count!=before['model_entities']+len(made):raise RuntimeError("图元计数不一致。")
        if zoom:
            view=frame_view(doc,stats['bounds'],guard,vec)
            result.update(view=view,zoomed=True)
        result.update(**check,drawn=len(rows),mesh_id=io.group_id(rows),model_before=before['model_entities'],
                      model_after=space.Count,existing_triangles=len(before['rows']))
        return result
    except Exception as exc:
        remaining=[]
        for obj in reversed(made):
            try:
                if obj.OwnerID!=space.ObjectID:raise ValueError("图元归属有变")
                obj.Delete()
            except Exception:remaining.append(1)
        detail=f"尚有 {len(remaining)} 个新对象待人工核查。" if remaining else "本次新增图元已撤回。"
        raise RuntimeError(f"{exc} {detail}") from exc

