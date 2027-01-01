"""Local CASS 11 / AutoCAD 2021 bridge. stdio only, attach to running CAD only."""
import csv
import tin_io as ti
import tin_console as core
import tin_cad as tc
import cad_terrain as ct
import terrain as tr
import surfaces as sf
import quantities as q
import cartography as cg
import cad_cartography as cc
import plans
import soil_report as sr
import hashlib
import io
import math
import os
import re
import time
from contextlib import contextmanager
from pathlib import Path
import winreg
import pythoncom
import pywintypes
import win32com.client as com
import win32process
import win32gui
from mcp.server.fastmcp import FastMCP
from mcp.types import ToolAnnotations

TIN_RELEASE="2026.12.30-sjw.3"
mcp = FastMCP("cass11", instructions=(
    "南方 CASS11 测绘工具。先用 list_drawings 和 status 确认目标文件路径、图名和进程。仅写用户指定的图，切勿把另一个空白图当目标。三角网存取时要按用户希望的数据流选择工具。SJW 文件展到图上用 read_sjw，图上实际网写回新文件用 write_sjw，读图面网用 inspect_drawing_tin，核对网形用 verify_sjw。inspect_sjw 只检查文件，不展图。图上已有网但看不见时，用 activate_drawing 且 zoom_sjw=true 定位，避免重复展绘。无法连接指定窗口时说明情况，若允许生成副本可用 drawing_path 配合 output_dwg 处理最后保存的 DWG，绝不能声称已改活动图。"
    "坐标一律东 E、北 N、高 H 顺序，对应 CAD x,y,z 及测量 Y,X,H。plot_dat 为普通 CAD 点，南方高程块用 plot_cass_heights。DAT 建网默认覆盖凸包。先核对边界、坐标系及标高。SJW 文件先 inspect_sjw，DAT 先 inspect_dat。两期输入先后顺序不可颠倒。"
), log_level="WARNING")
READ = ToolAnnotations(readOnlyHint=True, openWorldHint=False)
ADD = ToolAnnotations(readOnlyHint=False, destructiveHint=False, idempotentHint=False, openWorldHint=False)
def system_directory():
    if os.environ.get("CASS11_SYSTEM"):
        return Path(os.environ['CASS11_SYSTEM'])
    candidate=Path(r"E:\CASS11\CASS11 For AutoCAD 2021\system")
    if (candidate/"Feature.txt").is_file():return candidate
    for hive in (winreg.HKEY_LOCAL_MACHINE,winreg.HKEY_CURRENT_USER):
        for bit in (winreg.KEY_WOW64_64KEY,winreg.KEY_WOW64_32KEY):
            try:
                with winreg.OpenKey(hive,r"SOFTWARE\Microsoft\Windows\CurrentVersion\Uninstall",0,winreg.KEY_READ|bit) as key:
                    for i in range(winreg.QueryInfoKey(key)[0]):
                        try:
                            with winreg.OpenKey(key,winreg.EnumKey(key,i)) as k:
                                title=winreg.QueryValueEx(k,"DisplayName")[0]
                                if "CASS11" in title.upper() and "2021" in title:
                                    folder=Path(winreg.QueryValueEx(k,"InstallLocation")[0])/"system"
                                    if (folder/"Feature.txt").is_file():return folder
                        except OSError:pass
            except OSError:pass
    return candidate

BASE=system_directory()

def windows():
    out = []
    def visit(h, _):
        if win32gui.IsWindowVisible(h) and win32gui.GetClassName(h).startswith("AfxMDIFrame"):
            title = win32gui.GetWindowText(h)
            if "CASS11" in title.upper() or "AUTOCAD 2021" in title.upper():
                out.append({"pid":win32process.GetWindowThreadProcessId(h)[1], "title":title})
    win32gui.EnumWindows(visit, None)
    return out

def key(a, d):
    pid = win32process.GetWindowThreadProcessId(a.HWND)[1]
    return f"{pid}/{d.HWND}/{d.FullName or d.Name}"

def arx(a):
    return sorted(Path(s).name.lower() for s in a.ListArx() if 'cass' in s.lower())

@contextmanager
def live(target=None,requested_pid=None):
    chosen=tc.app_for_target(target) if target is not None else requested_pid
    a=tc.connection(chosen)
    if not a.GetAcadState().IsQuiescent or not a.Documents.Count:
        raise RuntimeError("CAD 忙碌或无图纸，请先完成命令或对话框。")
    d = a.ActiveDocument
    if d.GetVariable("CMDACTIVE") or d.GetVariable("CMDNAMES"):
        raise RuntimeError("CAD 有命令在执行，停止操作。")
    if target is not None:
        if not target or key(a, d) != target:
            raise RuntimeError("活动图纸不匹配，先用 status 核对图名和 target。")
        if "cass10.arx" not in arx(a):
            raise RuntimeError("此实例未加载 CASS11 核心模块。")
    yield a, d

@mcp.tool(annotations=READ)
def status(pid:int|None=None) -> dict:
    """检查指定进程或默认 COM 的真实连接、图名、修改状态和模型空间数量。只看见窗口标题不能用于写图。不可达时返回 connected=false 和可用的副本方式。"""
    try:
        with live(requested_pid=pid) as (a,d):
            modules=arx(a)
            current=tc.pid(a)
            wins=windows()
            other=any(w['pid']!=current for w in wins)
            return dict(release=TIN_RELEASE,connected=True,pid=current,target=key(a,d),drawing=d.Name,path=d.FullName or "",
                        visible=bool(a.Visible),profile=a.Preferences.Profiles.ActiveProfile,
                        version=a.Version,cass_loaded="cass10.arx" in modules,cass_modules=modules,
                        windows=wins,layers=d.Layers.Count,entities=d.ModelSpace.Count,
                        dbmod=d.GetVariable("DBMOD"),read_only=bool(d.ReadOnly),
                        documents=[x.Name for x in a.Documents],copy_engine=bool(core.engine()),
                        warning="另有 CAD 窗口，当前连接不一定是目标图。请先 list_drawings。" if other else "")
    except (RuntimeError,pywintypes.com_error) as exc:
        return dict(release=TIN_RELEASE,connected=False,pid=pid,cass_loaded=False,target=None,windows=windows(),
                    copy_engine=bool(core.engine()),error=str(exc)[:480],
                    hint="请先 list_drawings。若指定实例不可连接，可用 inspect_drawing_tin 的 drawing_path 参数读取已保存的 DWG，处理独立副本。")

@mcp.tool(annotations=READ)
def layers(target:str, contains:str="", limit:int=100) -> dict:
    """读取活动图纸中的图层名称、颜色、开关、冻结和锁定状态，可按关键字过滤。"""
    with live(target) as (_,d):
        rows=[]
        for l in d.Layers:
            if contains.casefold() in l.Name.casefold():
                rows.append(dict(layer=l.Name,color=l.Color,on=bool(l.LayerOn),frozen=bool(l.Freeze),locked=bool(l.Lock)))
                if len(rows)>=min(500,max(1,limit)):break
        return dict(current=d.ActiveLayer.Name, layers=rows)

def describe(obj):
    info = dict(handle=obj.Handle, kind=obj.ObjectName, layer=obj.Layer)
    fields = {"AcDbPoint":["Coordinates"],"AcDbLine":["StartPoint","EndPoint","Length"],
              "AcDbText":["TextString","InsertionPoint"],"AcDbMText":["TextString","InsertionPoint"],
              "AcDbCircle":["Center","Radius"],"AcDbBlockReference":["Name","InsertionPoint"],
              "AcDbPolyline":["Closed","Length","Elevation","Coordinates"]}
    for k in fields.get(info["kind"],[]):
        val=getattr(obj,k)
        if isinstance(val,tuple) and len(val)>120:
            info["coordinate_values"]=len(val)
            val=val[:120]
        info[k]=val[:512] if isinstance(val,str) else val
    if info["kind"]=="AcDbText":
        info.update(Rotation=obj.Rotation,Height=obj.Height,Alignment=obj.Alignment,StyleName=obj.StyleName,
                    TextAlignmentPoint=obj.TextAlignmentPoint)
    if info["kind"]=="AcDb2dPolyline":
        info.update(Closed=bool(obj.Closed),Coordinates=obj.Coordinates[:120],FitType=int(obj.Type),
                    Elevation=obj.Elevation,Length=obj.Length)
    if info["kind"]=="AcDb3dPolyline":
        info.update(Closed=bool(obj.Closed),Coordinates=obj.Coordinates[:120])
    if info["kind"]=="AcDb3dPolyline" and obj.Layer.upper()=="SJW":
        data=ct.get_xdata(obj,ti.TAGS)
        if data:info["mesh_tag"]=next((v for k,v in data if k==1000),'')
    if info["kind"]=="AcDbBlockReference" and obj.HasAttributes:
        info["attributes"]={at.TagString:at.TextString for at in obj.GetAttributes()}
        info["scale"]=obj.XScaleFactor
    try:
        data=ct.get_xdata(obj)
        if data:info["south_xdata"]=data[:40]
    except pywintypes.com_error:
        info["south_xdata_unavailable"]=True
    return info

@mcp.tool(annotations=READ)
def entities(target:str, layer:str="", start:int=0, limit:int=20, handles:list[str]|None=None) -> dict:
    """按句柄或模型空间序号读取实体和 SOUTH 扩展数据。按层过滤时每次最多扫描 500 项，用 next_start 翻页。"""
    with live(target) as (_,d):
        if handles:
            if len(handles)>100 or not all(re.fullmatch("[0-9a-fA-F]{1,16}",h) for h in handles):
                raise ValueError("传入 1 到 100 个十六进制句柄。")
            return {"items":[describe(d.HandleToObject(h)) for h in handles]}
        ms=d.ModelSpace
        n=ms.Count
        rows=[]
        i=max(start,0)
        end=min(n,i+500)
        while i<end and len(rows)<min(100,max(limit,1)):
            obj=ms.Item(i)
            i+=1
            if not layer or layer.casefold()==obj.Layer.casefold():
                rows.append(describe(obj))
        return dict(items=rows,next_start=i if i<n else None,model_count=n)

def xyz(nums):
    if len(nums) not in (2,3) or not all(math.isfinite(n) and abs(n)<=1e10 for n in nums):
        raise ValueError("点必须为 [东,北] 或 [东,北,高] 的有限数值。")
    return tuple(float(n) for n in nums) + ((0.0,) if len(nums)==2 else ())

def measure(target,cmd,pts):
    args=" ".join('"_non" (list '+" ".join(f"{n:.12f}".rstrip("0").rstrip(".") for n in xyz(pt))+")" for pt in pts)
    with live(target) as (a,d):
        if d.ActiveSpace!=1 or not d.GetVariable("WORLDUCS"):
            raise ValueError("请先切到模型空间和世界坐标系。")
        expr='(progn (command "'+cmd+'" '+args+') (if (> (getvar "cmdactive") 0) (command)) (princ))'
        if len(expr)>250:raise ValueError("查询坐标过长，无法安全送入 CAD。")
        d.SendCommand(expr+"\r")
        time.sleep(.12)
        result=str(d.GetVariable("LASTPROMPT")).strip()
        if key(a,a.ActiveDocument)!=target or d.GetVariable("CMDACTIVE") or ("测量坐标" if cmd=="CXZB" else "两点间距离") not in result:
            raise RuntimeError("未确认 CASS 命令结果。"+result[:200])
        return dict(command=cmd, cass_output=result)

@mcp.tool(annotations=READ)
def survey_coordinate(target:str, point:list[float]) -> dict:
    """执行 CASS 原生 CXZB 查询测量坐标。传入 CAD 世界坐标 [东,北,高]。"""
    return measure(target,"CXZB",[point])

@mcp.tool(annotations=READ)
def distance_azimuth(target:str, first:list[float], second:list[float]) -> dict:
    """执行 CASS 原生 distuser，查询两点距离及方位角。两点均按 [东,北,高] 输入。"""
    if xyz(first)[:2]==xyz(second)[:2]: raise ValueError("请提供两个平面位置不同的点。")
    return measure(target,"distuser",[first,second])

def parse_dat(path):
    p=Path(path)
    if not p.is_absolute() or not re.fullmatch("[a-zA-Z]:",p.drive) or p.suffix.lower()!=".dat" or not p.is_file():
        raise ValueError("请指定本地 .dat 文件绝对路径。")
    if p.stat().st_size > 16*1024*1024: raise ValueError("文件超过 16 MiB，请分批。")
    raw=p.read_bytes()
    try: s=raw.decode("utf-8-sig")
    except UnicodeDecodeError:s=raw.decode("gb18030")
    rows=[]
    seen=set()
    dup=0
    for i,r in enumerate(csv.reader(io.StringIO(s)),1):
        if not r or not any(col.strip() for col in r):continue
        try:
            name,code,e,n,h=map(str.strip,r)
            if not name or len(name)>100: raise ValueError()
            point=xyz([float(e),float(n),float(h)])
        except ValueError:
            raise ValueError(f"第 {i} 行有误。要求 点号,编码,东坐标,北坐标,高程。") from None
        if name in seen:dup+=1
        seen.add(name)
        rows.append(dict(id=name,code=code,enh=point))
    if not rows:raise ValueError("无测点。")
    return rows,dup,hashlib.sha256(raw).hexdigest()

@mcp.tool(annotations=READ)
def inspect_dat(path:str, limit:int=10) -> dict:
    """只读检查南方 CASS 五列 DAT，返回点数、重复点号数、范围、预览、校验值。无需启动 CAD。"""
    points,dup,digest=parse_dat(path)
    return dict(count=len(points),duplicate_ids=dup,sha256=digest,order=["E","N","H"],
        bounds=[[min(col),max(col)] for col in zip(*(r["enh"] for r in points))],
        sample=points[:max(0,min(100,limit))])

def vec(v):
    return com.VARIANT(pythoncom.VT_ARRAY|pythoncom.VT_R8, v)

@contextmanager
def adding(target,layer):
    if not re.fullmatch(r"[\w .-]{1,80}",layer) or layer!=layer.strip():
        raise ValueError("请使用汉字、字母、数字、空格、下划线、点或短横线命名图层。")
    with live(target) as (a,d):
        if d.ReadOnly or d.ActiveSpace!=1 or d.ActiveLayer.Lock or not d.GetVariable("UNDOCTL")&1:
            raise ValueError("要求可写的模型空间、当前层未锁定、撤销开启。")
        existing=next((l for l in d.Layers if l.Name.casefold()==layer.casefold()),None)
        if existing and (existing.Lock or existing.Freeze or not existing.LayerOn): raise ValueError("目标图层不可用。")
        if key(a,a.ActiveDocument)!=target: raise ValueError("活动图纸已改变。")
        own_mark = not (d.GetVariable("UNDOCTL") & 8)
        if own_mark: d.StartUndoMark()
        try:
            if not existing:d.Layers.Add(layer)
            yield d.ModelSpace
        except Exception as ex:
            raise RuntimeError(f"绘制中断，可能已有部分图元。请核对图元及既有撤销组范围。{ex}") from ex
        finally:
            if own_mark: d.EndUndoMark()

@mcp.tool(annotations=ADD)
def plot_dat(target:str,path:str,sha256:str,layer:str="MCP_SURVEY",label_height:float=0) -> dict:
    """按 inspect_dat 校验值将最多 2000 个点写入模型空间。生成普通三维 CAD 点，正数 label_height 添加点号文字。非 CASS 专用高程块。写入前核对目标图纸，重复调用会重复绘制，不保存。"""
    rows,dup,digest=parse_dat(path)
    if digest!=sha256 or len(rows)>2000 or not 0<=label_height<=1e5:
        raise ValueError("校验值不符、超过 2000 点或文字高度越界。请先检查 DAT。")
    handles=[]
    with adding(target,layer) as ms:
        d=ms.Document
        for i,r in enumerate(rows):
            if i%25==0:assert_active(d,target)
            x,y,z=r["enh"]
            pt=ms.AddPoint(vec([x,y,z]))
            pt.Layer=layer
            handles.append(pt.Handle)
            if label_height:
                txt=ms.AddText(r["id"],vec([x+label_height*.5,y,z]),label_height)
                txt.Layer=layer
        assert_active(d,target)
    return dict(points=len(rows),labels=len(rows) if label_height else 0,duplicate_ids=dup,layer=layer,point_handles=handles[:100],saved=False)

@mcp.tool(annotations=ADD)
def draw_polyline(target:str, vertices:list[list[float]], closed:bool=False, layer:str="MCP_LINE") -> dict:
    """按世界坐标 [东,北,高] 绘制同高程 CAD 多段线，返回句柄、长度及闭合时的面积。不保存。仅在明确指定的活动图纸中使用。"""
    pts=[xyz(p) for p in vertices]
    if closed and pts and pts[0]==pts[-1]: pts.pop()
    if not (3 if closed else 2)<=len(pts)<=5000 or len({p[2] for p in pts})!=1:
        raise ValueError("使用 2 至 5000 个同高程的点，闭合线至少 3 点。")
    with adding(target,layer) as ms:
        ent=ms.AddLightWeightPolyline(vec([v for p in pts for v in p[:2]]))
        ent.Elevation=pts[0][2]
        ent.Layer=layer
        ent.Closed=closed
        return dict(handle=ent.Handle,length=ent.Length,area=ent.Area if closed else None,layer=layer,saved=False)

@mcp.tool(annotations=READ)
def lookup_code(keyword:str) -> dict:
    """从本机 CASS11 的 JCODE.DEF 简码表及 Feature.txt 要素分类查找匹配项。"""
    if not keyword.strip():raise ValueError("请输入编码、简码或名称。")
    out={}
    for filename in ("JCODE.DEF","Feature.txt"):
        lines=(BASE/filename).read_text(encoding="gb18030",errors="replace").splitlines()
        out[filename]=[s for s in lines if keyword.casefold() in s.casefold()][:40]
    return out


def check_dat(path,sha256):
    rows,dup,digest=parse_dat(path)
    if digest!=sha256:raise ValueError("请先用 inspect_dat 获取当前文件的 sha256。")
    return rows,dup

def assert_active(d,target):
    if key(d.Application,d.Application.ActiveDocument)!=target:raise RuntimeError("目标图纸已切换。")

@mcp.tool(annotations=ADD)
def plot_cass_heights(target:str,path:str,sha256:str,scale:int=500,decimals:int=2) -> dict:
    """从已检查的 DAT 生成 CASS11 专用 GC200 高程块，含 GCD 层、height 属性、SOUTH 202101 和点号。scale 为比例尺分母，decimals 只控制显示，Z 保留原值。最多1000点，写入前先核对当前图纸，不自动保存。"""
    rows,dup=check_dat(path,sha256)
    if not 1<=scale<=100000 or not 0<=decimals<=6 or len(rows)>1000:
        raise ValueError("比例尺分母为 1 到 100000，小数位为 0 到 6，一次不超过 1000 点。")
    if any(any(ord(c)<32 for c in r["id"]) or len(r["id"].encode("utf8"))>240 for r in rows):
        raise ValueError("点号无效或过长。")
    handles=_write_heights(target,rows,scale,decimals)
    return dict(block="GC200",layer="GCD",code="202101",points=len(rows),duplicate_ids=dup,
                scale=scale,decimals=decimals,handles=handles,saved=False)

def _write_heights(target,rows,scale,decimals):
    handles=[]
    with adding(target,"GCD") as ms:
        d=ms.Document
        assert_active(d,target)
        first=ct.height_template(d,ms)
        for i,row in enumerate(rows):
            if i%20==0:assert_active(d,target)
            obj=first.Copy() if i else first
            handles.append(ct.height(obj,row,scale,decimals,vec))
        assert_active(d,target)
    return handles


Ring=list[list[float]]|str
Rings=list[Ring]

def _ring(d,handle):
    if not re.fullmatch("[0-9a-fA-F]{1,16}",handle):raise ValueError("无效的边界句柄。")
    ob=d.HandleToObject(handle)
    if ob.OwnerID!=d.ModelSpace.ObjectID or ob.ObjectName not in ("AcDbPolyline","AcDb2dPolyline") or not ob.Closed:
        raise ValueError("边界必须为模型空间内闭合的二维多段线。")
    row=cc.path_from(ob,cc.get_segs(d),strict=False)
    if row.get("fit")=="bspline" or any(abs(ob.GetBulge(i))>1e-10 for i in range(len(row['xy']))):
        raise ValueError("为避免误计，范围线须为直线段组成的闭合多段线。")
    return [list(p) for p in row["xy"]]

def resolve(target,boundary,holes):
    rings=[boundary]+list(holes or [])
    if any(isinstance(r,str) for r in rings):
        if not target:raise ValueError("按句柄读取边界时需要图纸 target。")
        with live(target) as (_,d):
            rings=[_ring(d,r) if isinstance(r,str) else r for r in rings]
    sf.region(rings[0],rings[1:])
    return rings[0],rings[1:]

def new_mesh(target,path,sha256,handles):
    if bool(path)==bool(handles):raise ValueError("每个地形只指定一种来源，传 DAT 或 SJW 路径，或一组图元句柄。")
    if path:
        if Path(path).suffix.lower()=='.sjw':
            data,digest=sf.read_sjw(path,xyz)
            if sha256!=digest:raise ValueError("请先用 inspect_sjw 获取当前网文件的 sha256。")
            return data,"SJW_FILE"
        rows,_=check_dat(path,sha256)
        return tr.triangulate([r['enh'] for r in rows]),"DAT"
    if not target:raise ValueError("读取图面需要当前 target。")
    with live(target) as (_,d):points,raw=ct.read_source(d,handles,xyz)
    if raw:
        tr.validate(raw)
        return raw,"SJW"
    return tr.triangulate(points),"GCD"

def source(target,path,sha256,handles,boundary,holes):
    boundary,holes=resolve(target,boundary,holes)
    mesh,kind=new_mesh(target,path,sha256,handles)
    return tr.clipped(mesh,boundary,holes),kind

@mcp.tool(annotations=READ)
def inspect_sjw(path:str) -> dict:
    """检查 CASS 文本 SJW 三角网，返回 sha256、三角形数、范围和面积。重复覆盖、退化或无效文件会被拒绝。"""
    tris,digest=sf.read_sjw(path,xyz)
    return dict(**ti.summary(tris),sha256=digest,sample=tris[:2],drawn=0,
                next_step="已检查文件，仍未绘图。请使用 read_sjw 指定目标图展绘。")

def sjw_output(path,triangles):
    return ti.sjw_output(path,triangles)

@mcp.tool(annotations=ADD)
def export_sjw(output_path:str,path:str="",sha256:str="",target:str="",handles:list[str]|None=None,
               boundary:Ring|None=None,holes:Rings|None=None) -> dict:
    """将已核对的 DAT、SJW 文件、图上高程块或图上 SJW 网单独另存为 CASS 文本 SJW 文件。可按闭合直线段边界裁切。拒绝覆盖。"""
    if not path and handles is None and target and not boundary and not holes:
        return dict(source="SJW",**write_sjw(output_path,target=target))
    tris,kind=source(target,path,sha256,handles,boundary,holes)
    return dict(source=kind,**tr.summary(tris),**sjw_output(output_path,tris))

def _layout_options(target,ignore):
    if not target:raise ValueError("对已有图面做平滑或避让注记需提供 target。")
    with live(target) as (_,d):
        segs=cc.get_segs(d)
        obstacles,protected=cc.nearby(d,ignore)
    return segs,obstacles,protected

def _write_curves(target,rows,labels,preview,layer="DGX"):
    ids=[]
    texts=[]
    if not preview and (rows or labels):
        if len(rows)>5000 or len(labels)>5000:
            raise ValueError("一次最多 5000 条等高线与 5000 个注记，请分区或加大间距。")
        with adding(target,layer) as ms:
            d=ms.Document
            for i,row in enumerate(rows):
                if i%20==0:assert_active(d,target)
                ids.append(cc.add_contour(ms,row,vec,layer))
            if labels:
                style=cc.text_style(d)
                for i,label in enumerate(labels):
                    if i%20==0:assert_active(d,target)
                    texts.append(cc.add_label(ms,label,vec,style,layer))
            assert_active(d,target)
    return dict(handles=ids,label_handles=texts,preview=preview,saved=False)

@mcp.tool(annotations=ADD)
def generate_contours(target:str,interval:float,path:str="",sha256:str="",handles:list[str]|None=None,
                      base:float=0,index_every:int=5,boundary:Ring|None=None,holes:Rings|None=None,
                      preview:bool=False,smooth:bool=False,tolerance:float=.35,auto_label:bool=False,
                      text_height:float=1.,spacing:float=0.,decimals:int=1,index_only:bool=False,
                      orientation:str="uphill",label_offset:float=0.) -> dict:
    """从 DAT、SJW 文件或 GCD/SJW 句柄生成 DGX 等高线。interval 等高距，base 基准，index_every 计曲线倍数。smooth=true 为原生三次样条，tolerance 为平面容差（米），越界或交叉时保留折线。auto_label=true 自动标高，可配字高、间距、小数位、仅计曲线、方向及偏移。边界可传坐标环或闭合折线句柄。preview=true 不写图。"""
    tris,kind=source(target,path,sha256,handles,boundary,holes)
    lines=tr.contours(tris,interval,base,index_every)
    meta={}
    labels=[]
    if (smooth or auto_label) and lines:
        mask=sf.Surface(tris).footprint
        segs,obstacles,other=_layout_options(target,[])
        if smooth:
            lines,meta['smoothing']=cg.fit(lines,tolerance,segs,mask,other)
        if auto_label:
            labels,meta['annotation']=cg.layout(lines,text_height,spacing,decimals,index_only,orientation,label_offset,
                                                obstacles,mask=mask,extra_lines=other)
    out=_write_curves(target,lines,labels,preview)
    return dict(source=kind,interval=interval,lines=len(lines),index_lines=sum(r['index'] for r in lines),
            closed_lines=sum(r['closed'] for r in lines),length_m=sum(r['length'] for r in lines),
            heights_sample=sorted({r["height"] for r in lines})[:100],**meta,**out)

@mcp.tool(annotations=ADD)
def smooth_contours(target:str,handles:list[str],tolerance:float=.35,layer:str="MCP_DGX_FIT",
                    boundary:Ring|None=None,holes:Rings|None=None,preview:bool=False) -> dict:
    """把已有 CASS 等高折线平滑为可编辑的三次样条多段线。默认另放 MCP_DGX_FIT 层，保留原图和 SOUTH 编码。检查交叉及容差，未通过时跳过该条。传闭合边界可限制越界。"""
    boundary,holes=resolve(target,boundary,holes)
    with live(target) as (_,d):raw=cc.read_lines(d,handles)
    segs,_,other=_layout_options(target,handles)
    lines,stats=cg.fit(raw,tolerance,segs,sf.region(boundary,holes),other)
    fitted=[r for r in lines if r["fit"]=="bspline"]
    return dict(layer=layer,source_handles=[r['source_handle'] for r in fitted],
                skipped_handles=[r['source_handle'] for r in lines if r['fit']!='bspline'],**stats,
                **_write_curves(target,fitted,[],preview,layer))

@mcp.tool(annotations=ADD)
def label_contours(target:str,handles:list[str],text_height:float=1.,spacing:float=0.,decimals:int=1,
                   index_only:bool=False,orientation:str="uphill",label_offset:float=0.,preview:bool=False) -> dict:
    """在已有 DGX 折线或三次样条上自动标注真实高程。使用 CASS 201200 文字，避让已有文字、块、相邻线。spacing=0 时每条尽量标一次。uphill 依相邻等高线判断字头，证据不足时按可读方向。readable 固定为可读。label_offset 为垂直偏距（米）。"""
    with live(target) as (_,d):
        rows=cc.read_lines(d,handles)
        linked=cc.source_handles(d,handles)
    _,obstacles,other=_layout_options(target,[*handles,*linked])
    labels,stats=cg.layout(rows,text_height,spacing,decimals,index_only,orientation,label_offset,
                          obstacles,extra_lines=other)
    out=_write_curves(target,[],labels,preview)
    return dict(**stats,linked_origins=len(linked),positions_sample=labels[:10],**out)

@mcp.tool(annotations=ADD)
def spot_heights(positions:list[list[float]],target:str="",path:str="",sha256:str="",handles:list[str]|None=None,
                 draw:bool=False,scale:int=500,decimals:int=2,prefix:str="SP") -> dict:
    """由已核对的地形在指定 [东,北] 位置插值并标高。默认只读，draw=true 时按比例尺写入 GCD 高程块和注记，保留实际高程。拒绝网外推算。"""
    if (not positions or len(positions)>500 or any(len(p)!=2 for p in positions) or not re.fullmatch(r'[\w-]{1,20}',prefix)
        or not 1<=scale<=100000 or not 0<=decimals<=6):
        raise ValueError("传入 1 至 500 个 [东,北]，有效比例尺、0 至 6 位小数和简短点号前缀。")
    mesh,kind=new_mesh(target,path,sha256,handles)
    values=sf.Surface(mesh).sample(positions)
    rows=[dict(id=f'{prefix}{i+1}',enh=(*p,float(z))) for i,(p,z) in enumerate(zip(positions,values))]
    ids=_write_heights(target,rows,scale,decimals) if draw else []
    return dict(source=kind,points=rows,handles=ids,saved=False)

def _describe_source(path,digest,handles):
    if path:return f"{Path(path).name}    SHA256 {digest}"
    n=len(handles or [])
    return f"图元 {n} 个，句柄 "+", ".join((handles or [])[:20])+(" …" if n>20 else "")

def _finish(result,target,draw,report_dir,labels,text_height,annotate_nodes,shading):
    if report_dir:sr.directory(report_dir)
    out=dict(**result["summary"],drawn=0,saved=False)
    if "cells" in result:
        out.update(cell_sample=[{k:v for k,v in c.items() if k!='nodes'} for c in result["cells"][:6]],
                   rows_sample=result["row_totals"][:6],columns_sample=result['column_totals'][:6])
    if draw:
        root="FGW" if 'cells' in result else 'MCP_EPOCH'
        with adding(target,root) as ms:
            d=ms.Document
            out.update(plans.draw(ms,result,vec,lambda:assert_active(d,target),text_height,annotate_nodes,shading))
    if report_dir:
        try:out['report']=sr.export(report_dir,result,labels)
        except Exception as exc:
            if not draw:raise
            out["export_error"]=f"绘图已完成。报告失败，请使用 draw=false 重试导出。{exc}"
    return out

@mcp.tool(annotations=ADD)
def grid_earthwork(cell_size:float,design_height:float|None=None,target:str="",path:str="",sha256:str="",
                   handles:list[str]|None=None,boundary:Ring|None=None,holes:Rings|None=None,
                   slope_e:float=0.,slope_n:float=0.,origin:list[float]|None=None,
                   design_path:str="",design_sha256:str="",design_handles:list[str]|None=None,
                   grid_origin:list[float]|None=None,angle_deg:float=0.,draw:bool=False,
                   report_dir:str="",text_height:float|None=None,annotate_nodes:bool=True,shading:bool=True) -> dict:
    """方格网法挖填方。cell_size 为格宽（米），现状用已核对 DAT/SJW 或图元句柄。设计用水平/斜面 design_height 或第二地形 design_path、design_handles。平面坡度为小数，origin 为设计基点。grid_origin 是格网起算点，angle_deg 自东逆时针。边界和扣除区可给坐标环或闭合折线句柄。默认只计算，draw=true 出图，report_dir 可指定不存在的本地文件夹导出计算书与明细。"""
    boundary,holes=resolve(target,boundary,holes)
    tr1,k1=new_mesh(target,path,sha256,handles)
    a=sf.Surface(tr1,k1)
    b=None
    labels={"现状":_describe_source(path,sha256,handles)}
    if design_path or design_handles:
        t2,k2=new_mesh(target,design_path,design_sha256,design_handles)
        b=sf.Surface(t2,k2)
        labels["设计"]=_describe_source(design_path,design_sha256,design_handles)
    if target and (handles or design_handles):labels["图纸"]=target
    if report_dir:sr.directory(report_dir)
    result=q.grid(a,cell_size,design_height,slope_e,slope_n,origin,b,boundary,holes,grid_origin,angle_deg,
                  maps=draw or bool(report_dir))
    return _finish(result,target,draw,report_dir,labels,text_height,annotate_nodes,shading)

@mcp.tool(annotations=ADD)
def compare_epochs(first_path:str="",first_sha256:str="",second_path:str="",second_sha256:str="",
                   target:str="",first_handles:list[str]|None=None,second_handles:list[str]|None=None,
                   boundary:Ring|None=None,holes:Rings|None=None,draw:bool=False,report_dir:str="",
                   text_height:float|None=None,shading:bool=True) -> dict:
    """两期土方对比。first 为一期原地形，second 为二期实测，各用 DAT/SJW 路径及校验值或同图 GCD/SJW 句柄。叠加网后分片积分，正挖负填。默认共同覆盖范围，单侧面积单列。指定边界须两期均覆盖。默认只算，draw=true 绘制分区，report_dir 传新的本地文件夹输出计算书和 CSV。"""
    boundary,holes=resolve(target,boundary,holes)
    if report_dir:sr.directory(report_dir)
    a=sf.Surface(*new_mesh(target,first_path,first_sha256,first_handles))
    b=sf.Surface(*new_mesh(target,second_path,second_sha256,second_handles))
    labels={"一期":_describe_source(first_path,first_sha256,first_handles),
            "二期":_describe_source(second_path,second_sha256,second_handles)}
    if target and (first_handles or second_handles):labels["图纸"]=target
    result=q.compare(a,b,boundary,holes,maps=draw or bool(report_dir),details=bool(report_dir))
    return _finish(result,target,draw,report_dir,labels,text_height,False,shading)


@mcp.tool(annotations=ADD)
def build_tin(target:str,path:str="",sha256:str="",handles:list[str]|None=None,
              boundary:Ring|None=None,holes:Rings|None=None,
              preview:bool=False,expected_drawing:str="") -> dict:
    """由 DAT 或 GCD 块建立 Delaunay 三角网。已有 SJW 文件要展图并核对时推荐 read_sjw。写入 SJW 闭合三维多段线。默认凸包，boundary 为 [东,北] 环，holes 为扣除环列表。preview=true 只计算。重复调用会重复绘制，不保存。"""
    if path.lower().endswith(".sjw") and handles is None and not boundary and not holes:
        # Compatibility with the old multi-epoch workflow, where overlay is intentional.
        # The explicit read_sjw entry point checks overlap by default.
        if not target and preview:
            tris=ti.read_checked(path,sha256,xyz)
            return dict(source='SJW_FILE',**ti.summary(tris),handles=[],preview=True,saved=False)
        return read_sjw(path,sha256,target=target,expected_drawing=expected_drawing,zoom=False,preview=preview,allow_overlap=True)
    if expected_drawing:
        with live(target) as (_,doc):tc.check_name(doc,expected_drawing)
    tris,kind=source(target,path,sha256,handles,boundary,holes)
    if kind=="SJW":raise ValueError("已是三角网，请直接用于等高线或土方量。")
    ids=[]
    if not preview:
        if len(tris)>5000:raise ValueError("单次绘图超过 5000 个三角形，建议分区。")
        with adding(target,"SJW") as ms:
            d=ms.Document
            for i,t in enumerate(tris):
                if i%25==0:assert_active(d,target)
                ids.append(ct.draw_triangle(ms,t,vec))
            assert_active(d,target)
    return dict(source=kind,**tr.summary(tris),handles=ids,preview=preview,saved=False)

@mcp.tool(annotations=READ)
def earthwork(design_height:float,target:str="",path:str="",sha256:str="",handles:list[str]|None=None,
              boundary:Ring|None=None,holes:Rings|None=None,
              slope_e:float=0,slope_n:float=0,origin:list[float]|None=None) -> dict:
    """只读计算 TIN 对水平或倾斜设计面的挖填方。传 DAT 或 SJW 及 sha256，或 target 和 GCD / SJW 句柄。坐标和标高单位为米。设计高程为基点 origin=[东,北] 处标高，东西和南北坡度为小数。默认覆盖整个三角网，可指定 boundary 外环及 holes 扣除环。返回挖填体积、面积和净挖方。不计松胀压实。"""
    tris,kind=source(target,path,sha256,handles,boundary,holes)
    return dict(source=kind,scope="boundary" if boundary else "entire_tin",
                **tr.volumes(tris,design_height,slope_e,slope_n,origin))


@mcp.tool(annotations=READ)
def list_drawings() -> dict:
    """列出可连接 CASS11 实例的全部打开文档、进程号、活动标志和完整 target，同时区分可见但无法访问的窗口。写图前核对文件名和路径，禁止以空白图代替指定工程。"""
    return dict(**tc.enumerate_docs(key,windows,arx),copy_engine=bool(core.engine()))

@mcp.tool(annotations=ADD)
def activate_drawing(target:str,zoom_sjw:bool=False,mesh_id:str="",handles:list[str]|None=None) -> dict:
    """按完整 target 激活已打开的 CASS 图纸。zoom_sjw=true 可定位图上已有网，必要时恢复最小化的窗口并核对实际显示范围，不重复展绘。多组网请指定 mesh_id 或句柄。只切图时不调整视图。不会添加图元、保存或关闭文档。"""
    if not zoom_sjw and (mesh_id or handles is not None):raise ValueError("指定网组或句柄进行定位时请传 zoom_sjw=true。")
    a=tc.activate(target,key,arx)
    extra={}
    if zoom_sjw:
        doc=a.ActiveDocument
        scan=tc.scan(doc)
        tris,gid=ti.choose(scan,mesh_id,handles)
        summary=ti.summary(tris)
        before=scan['model_entities']
        if scan.get('layer_state') and (not scan['layer_state']['on'] or scan['layer_state']['frozen']):
            raise ValueError("SJW 图层已关闭或冻结，请先检查图层。")
        view=tc.frame_view(doc,summary["bounds"],lambda:assert_active(doc,target),vec)
        if doc.ModelSpace.Count!=before:raise RuntimeError("定位过程中图元数量已变，请重新检查目标图。")
        extra=dict(view=view,mesh_id=gid,triangles=len(tris),zoomed=True,drawn=0,saved=False)
    reply=status(tc.pid(a))
    if reply.get('target')!=target:raise RuntimeError("当前文档切换未确认。")
    return dict(reply,**extra)

def _tin_input(target,drawing_path,drawing_sha256,expected_drawing):
    if bool(target)==bool(drawing_path):
        raise ValueError("请选择一种图源。在线用完整 target，磁盘图用 drawing_path。")
    if drawing_path:
        if expected_drawing and expected_drawing.casefold() not in (Path(drawing_path).name.casefold(),str(Path(drawing_path)).casefold()):
            raise ValueError("指定图纸名称不匹配。")
        return core.inspect(drawing_path,drawing_sha256)
    if drawing_sha256:raise ValueError("在线模式使用 target，不使用 drawing_sha256。")
    with live(target) as (_,d):
        tc.check_name(d,expected_drawing)
        records=tc.scan(d)
        assert_active(d,target)
        return records,dict(mode="live",target=target,drawing=d.Name)

@mcp.tool(annotations=READ)
def inspect_drawing_tin(target:str="",drawing_path:str="",drawing_sha256:str="",expected_drawing:str="",
                        include_handles:bool=False,offset:int=0,limit:int=50) -> dict:
    """读取图上实际 SJW 层三角网，可扫描原生 CASS 网。在线传 target，读已保存的 DWG 传 drawing_path，两者选一。返回网组 mesh_id、片数、顶点、范围、面积、重复和无效对象、磁盘图的 drawing_sha256。include_handles=true 可取得图上句柄。"""
    scan,meta=_tin_input(target,drawing_path,drawing_sha256,expected_drawing)
    return dict(**meta,**ti.inventory(scan,include_handles,offset,limit))

@mcp.tool(annotations=ADD)
def read_sjw(path:str,sha256:str,target:str="",expected_drawing:str="",drawing_path:str="",drawing_sha256:str="",
             output_dwg:str="",label:str="",label_height:float|None=None,zoom:bool=True,preview:bool=False,
             allow_overlap:bool=False) -> dict:
    """CASS 三角网存取→读出文件（SJW 文件展绘到图上）。保留原三角关系和每个顶点高程。先 inspect_sjw。在线传 target 并核对 expected_drawing，改图不保存。副本模式先 inspect_drawing_tin，再传 drawing_path、drawing_sha256、新 output_dwg，写后重开核对，无需连活动窗口。label 可指定中心中文文字，zoom 自动定位，preview 只预检。禁止重复导入。"""
    if bool(target)==bool(drawing_path):raise ValueError("请选择在线 target 或独立 drawing_path，不能同时指定。")
    tris=ti.read_checked(path,sha256,xyz)
    stats=ti.summary(tris)
    mark=ti.label_spec(label,label_height,stats)
    common=dict(source="SJW_FILE",file_sha256=sha256,**stats,label=mark,layer="SJW")
    if drawing_path:
        if expected_drawing and expected_drawing.casefold() not in (Path(drawing_path).name.casefold(),str(Path(drawing_path)).casefold()):
            raise ValueError("指定图纸名称不匹配。")
        details=core.put(drawing_path,drawing_sha256,output_dwg,tris,stats,mark,zoom,preview,allow_overlap)
        return dict(common,**details)
    if drawing_sha256 or output_dwg:raise ValueError("在线展网不会自动另存。生成副本请改用 drawing_path。")
    with live(target) as (a,d):
        tc.check_name(d,expected_drawing)
        if not preview and not expected_drawing and not d.FullName and not d.ModelSpace.Count and any(w['pid']!=tc.pid(a) for w in windows()):
            raise ValueError("存在其他 CAD 实例，当前是空白或尚未保存的图。未擅自改图，若目标确为此图需传入对应 expected_drawing。")
        if zoom:tc.verify_view(d)
        if len(tris)>ti.MAX_LIVE:raise ValueError("实时展绘超过 5000 片，请指定 drawing_path 输出副本。")
        before=tc.scan(d)
        ti.conflicts(before,tris,mark,allow_overlap)
        assert_active(d,target)
        common.update(target=target,mode="live",drawing=d.Name,model_before=before['model_entities'])
    if preview:return dict(common,drawn=0,preview=True,saved=False,handles=[],verified=False)
    with adding(target,"SJW") as ms:
        doc=ms.Document
        tc.check_name(doc,expected_drawing)
        details=tc.add_live(doc,ms,lambda:assert_active(doc,target),vec,tris,stats,mark,zoom,before)
    return dict(common,**details)

@mcp.tool(annotations=ADD)
def write_sjw(output_path:str,target:str="",drawing_path:str="",drawing_sha256:str="",mesh_id:str="",
              handles:list[str]|None=None,expected_drawing:str="",preview:bool=False) -> dict:
    """CASS 三角网存取→写入文件（图面 SJW 网保存到新 .sjw 文件）。在线传 target 或读磁盘 drawing_path。仅一组有效网可自动选择，多组先 inspect_drawing_tin 再明确 mesh_id 或句柄；合并不重叠的组用 all。无须重新建网。拒绝覆盖，写后重新解析核对 XYZ。"""
    ti.local(output_path,'.sjw',new=True)
    scan,meta=_tin_input(target,drawing_path,drawing_sha256,expected_drawing)
    tris,gid=ti.choose(scan,mesh_id,handles)
    ans=dict(**meta,mesh_id=gid,**ti.summary(tris),preview=preview,exported=False)
    if preview:return ans
    ans.update(**ti.sjw_output(output_path,tris),exported=True)
    return ans

@mcp.tool(annotations=READ)
def verify_sjw(path:str,sha256:str,target:str="",drawing_path:str="",drawing_sha256:str="",mesh_id:str="",
               handles:list[str]|None=None,expected_drawing:str="") -> dict:
    """只读核对 SJW 文件与实际图面网。原件先 inspect_sjw。逐片比较 XYZ、片数、三角关系和标高，允许顺序或顶点绕向不同。多个网可传 mesh_id 或 handles。"""
    source=ti.read_checked(path,sha256,xyz)
    scan,meta=_tin_input(target,drawing_path,drawing_sha256,expected_drawing)
    tris,gid=ti.choose(scan,mesh_id,handles)
    src=ti.summary(source)
    dst=ti.summary(tris)
    try:match=ti.compare_geometry(source,tris)
    except ValueError as exc:match=dict(verified=False,reason=str(exc))
    return dict(**meta,mesh_id=gid,**match,file_triangles=len(source),drawing_triangles=len(tris),
                file_geometry_sha256=src['geometry_sha256'],drawing_geometry_sha256=dst['geometry_sha256'],
                area_difference_m2=dst['area_m2']-src['area_m2'],file_vertices=src['vertices'],drawing_vertices=dst['vertices'])


if __name__=="__main__":
    mcp.run(transport="stdio")
