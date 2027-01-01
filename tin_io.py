"""CASS 11 SJW import/export: no retriangulation, stable geometry comparison."""
import hashlib
import math
import os
from pathlib import Path
import re
from collections import defaultdict
from decimal import Decimal
import tempfile
import terrain as tr
import surfaces as sf

MAX_TRIANGLES=100000
MAX_LIVE=5000
TAGS="MCP_SJW"
LABEL_LAYER="MCP_SJW_LABEL"

def local(path,suffix,*,new=False):
    p=Path(path)
    if (not p.is_absolute() or not re.fullmatch('[A-Za-z]:',p.drive)
        or p.suffix.casefold()!=suffix or ':' in str(p)[2:] or not p.parent.is_dir()
        or any(x in ('..','.') or x.rstrip('. ')!=x for x in p.parts[1:])
        or p.is_reserved()):
        raise ValueError(f"请指定本地 {suffix} 文件绝对路径，上级目录须存在。")
    if new:
        if os.path.lexists(p):raise ValueError(f"不覆盖已有文件，请指定全新的 {suffix} 文件名。")
    elif not p.is_file():raise ValueError(f"找不到 {suffix} 文件。")
    return p

def publish(src,dst):
    """Publish to a new name in one rename. On Windows this fails if dst exists."""
    if os.name=='nt':
        os.rename(src,dst)
    else:os.link(src,dst)

def num(value):
    if not math.isfinite(value) or abs(value)>1.e10:raise ValueError("三角网存在无效的坐标或高程。")
    if not value:value=0.
    whole,_,frac=format(Decimal(str(value)),'f').partition('.')
    return whole+'.'+frac.rstrip('0').ljust(3,'0')

def triangle_key(t,digits=8):
    return tuple(sorted(tuple(round(v,digits) or 0. for v in p) for p in t))

def fingerprint(tris):
    h=hashlib.sha256()
    for tri in sorted(triangle_key(t) for t in tris):
        h.update((" ".join(num(v) for p in tri for v in p)+"\n").encode('ascii'))
    return h.hexdigest()

def compare_geometry(expected,actual):
    if len(expected)!=len(actual):raise ValueError(f"回读三角形数量不一致。原网 {len(expected)} 片，回读 {len(actual)} 片。")
    def order(tris):
        return sorted(tuple(sorted(tuple(p) for p in t)) for t in tris)
    error=max((abs(a-b) for t,q in zip(order(expected),order(actual),strict=True)
                   for p,r in zip(t,q,strict=True) for a,b in zip(p,r,strict=True)),default=0.)
    if error>1e-8:
        raise ValueError(f"三角关系或三维坐标与原网不符，最大坐标差 {error:.10g} m。")
    return dict(verified=True,verified_triangles=len(actual),max_coordinate_error_m=error)

def summary(tris):
    surface=sf.Surface(tris)
    region=surface.footprint
    x,y=region.centroid.coords[0]
    if not region.covers(region.centroid):
        mark=list(region.representative_point().coords[0])
    else:mark=[x,y]
    return dict(**tr.summary(tris),vertices=len({tuple(p[:2]) for t in tris for p in t}),
                bounds=list(region.bounds),area_centroid=[x,y],label_center=mark,
                geometry_sha256=fingerprint(tris))

def sjw_output(path,triangles):
    p=local(path,'.sjw',new=True)
    tr.validate(triangles)
    if len(triangles)>MAX_TRIANGLES:raise ValueError("导出超过 10 万片，请分区。")
    def point(q):
        if len(q)!=3 or any(not math.isfinite(x) or abs(x)>1e10 for x in q):raise ValueError("坐标无效。")
        return tuple(q)
    with tempfile.TemporaryDirectory(dir=str(p.parent),prefix=".cass-sjw-") as td:
        tmp=Path(td)/'check.sjw'
        with tmp.open("xb") as fh:
            for tri in triangles:
                fh.write("".join(num(v)+"\r\n" for pt in tri for v in pt).encode("ascii"))
            fh.write(b"nil\r\n")
        if tmp.stat().st_size>32*1024*1024:raise ValueError("网文件超过 32 MiB，请缩小范围。")
        parsed,digest=sf.read_sjw(str(tmp),point)
        verification=compare_geometry(triangles,parsed)
        publish(tmp,p)
    return dict(path=str(p),sha256=digest,**verification)

def read_checked(path,sha256,xyz):
    local(path,'.sjw')
    tris,digest=sf.read_sjw(path,xyz)
    if digest!=sha256:raise ValueError("请先按当前 SJW 调用 inspect_sjw，传入本次文件的 sha256。")
    if len(tris)>MAX_TRIANGLES:raise ValueError("三角网超过 10 万片，请分区。")
    return tris

def label_spec(text,height,stats):
    if not text:
        if height is not None:raise ValueError("传入 label_height 时请一并指定 label。")
        return None
    if (not re.fullmatch(r"[\w\u3400-\u9fff .·()（）+、#－-]{1,60}",text) or text!=text.strip()):
        raise ValueError("中心文字仅支持 1 至 60 个汉字、字母、数字、空格与常规地块符号，不接受控制字符。")
    if any(ord(c)>65535 for c in text):raise ValueError("标注不支持扩展表情字符。")
    lo,bo,hi,to=stats["bounds"]
    h=height if height is not None else max(.01,round(max(hi-lo,to-bo)/38.,3))
    if not .001<=h<=1e4:raise ValueError("文字高度范围 0.001 至 10000 米。")
    return dict(text=text,center=stats['label_center'],height=h,layer=LABEL_LAYER)

def padded(bounds):
    x,y,u,v=bounds
    pad=max(.01,max(u-x,v-y)*.095)
    return [x-pad,y-pad,u+pad,v+pad]

def unpack(vertices,closed,kind):
    points=[tuple(map(float,p)) for p in vertices]
    if len(points)==4 and (points[-1]==points[0] or (kind=='3DFACE' and points[-1]==points[2])):
        points.pop()
        closed=True
    if len(points)!=3 or not closed or any(len(p)!=3 for p in points):
        raise ValueError("不是三点闭合三维网片。")
    if not all(math.isfinite(v) and abs(v)<=1.e10 for p in points for v in p) or tr.area(points)<1.e-12:
        raise ValueError("网片退化或坐标无效。")
    return tuple(points)

def entry(h,tri,tag=''):
    return dict(handle=h.upper(),tri=tri,tag=tag if re.fullmatch('[a-f0-9]{16}',tag) else '')

def split_groups(rows):
    # Explicit import tag groups one file even if the mesh has islands. Untagged
    # CASS meshes are separated by connected components sharing an XYZ edge.
    parent=list(range(len(rows)))
    def root(i):
        while parent[i]!=i:
            parent[i]=parent[parent[i]]
            i=parent[i]
        return i
    matched={}
    for i,e in enumerate(rows):
        if e["tag"]:keys=[e["tag"]]
        else:
            a,b,c=triangle_key(e['tri'])
            keys=[(a,b),(a,c),(b,c)]
        for k in keys:
            j=matched.setdefault(k,i)
            if i!=j:parent[root(i)]=root(j)
    groups=defaultdict(list)
    for i,row in enumerate(rows):groups[root(i)].append(row)
    return list(groups.values())

def group_id(group):
    return hashlib.sha256((';'.join(sorted(r['handle'] for r in group))+':'+fingerprint([r['tri'] for r in group])).encode()).hexdigest()[:16]

def inventory(scan,include_handles=False,offset=0,limit=50):
    rows,invalid=scan["rows"],scan["invalid"]
    parts=split_groups(rows)
    groups=[]
    if offset<0 or not 1<=limit<=200:raise ValueError("offset 须为非负数，limit 为 1 至 200。")
    for part in parts[offset:offset+limit]:
        tris=[x['tri'] for x in part]
        item=dict(mesh_id=group_id(part),triangles=len(part),sample_handle=part[0]['handle'])
        try:
            tr.validate(tris)
            item.update(**summary(tris),valid=True)
        except (ValueError,ArithmeticError) as exc:item.update(valid=False,error=str(exc))
        if include_handles:
            item.update(handles=[r['handle'] for r in part[:10000]],handles_truncated=len(part)>10000)
        groups.append(item)
    return dict(layer="SJW",triangles=len(rows),mesh_count=len(parts),groups=groups,
                next_offset=offset+limit if offset+limit<len(parts) else None,
                invalid_count=len(invalid),invalid_sample=invalid[:10],model_entities=scan.get('model_entities'),
                layer_state=scan.get('layer_state'),ignored_objects=scan.get('ignored',0))

def choose(scan,mesh_id,handles):
    if mesh_id and handles is not None:raise ValueError("mesh_id 与 handles 只传一种。")
    rows,invalid=scan['rows'],scan['invalid']
    if handles is not None:
        if not handles or len(handles)>MAX_TRIANGLES or any(not re.fullmatch('[a-fA-F0-9]{1,16}',h) for h in handles):
            raise ValueError("需传入非空十六进制句柄列表。")
        ids=[format(int(h,16),'X') for h in handles]
        if len(set(ids))!=len(ids):raise ValueError("存在重复网片句柄。")
        by_id={r['handle']:r for r in rows}
        if any(h not in by_id for h in ids):raise ValueError("所选句柄有缺失、非模型空间或非 SJW 有效网片。")
        selected=[by_id[h] for h in ids]
    else:
        if not rows:raise ValueError(f"模型空间 SJW 层未找到有效网片。无法识别的图元数 {len(invalid)}。")
        groups=split_groups(rows)
        if mesh_id and mesh_id!="all":
            selected=next((g for g in groups if group_id(g)==mesh_id),None)
            if not selected:raise ValueError("指定网组不存在或已修改，请重新调用 inspect_drawing_tin。")
        else:
            if invalid:raise ValueError("SJW 层有不可识别的网片。请检查 inspect_drawing_tin，指定有效 mesh_id 或句柄。")
            if len(groups)>1 and mesh_id!="all":
                raise ValueError(f"图面上有 {len(groups)} 组网。请先 inspect_drawing_tin 后选 mesh_id 或句柄，明确合并不重叠的网可传 all。")
            selected=rows
    tris=[r["tri"] for r in selected]
    tr.validate(tris)
    return tris,group_id(selected)

def conflicts(scan,tris,label,allow_overlap=False):
    states=[scan.get('layer_state')]
    if label:states.append(scan.get('label_layer_state'))
    if any(state and (state.get('locked') or state.get('frozen') or not state.get('on',True)) for state in states):
        raise ValueError("SJW 或中心标注图层已锁定、冻结或关闭，请先检查图层。")
    if scan.get('invalid'):
        raise ValueError("SJW 层存在无法识别的网片，请先 inspect_drawing_tin 核查。")
    rows=scan['rows']
    if not rows:return
    existing={triangle_key(r['tri']) for r in rows}
    dup=sum(triangle_key(t) in existing for t in tris)
    if dup:raise ValueError(f"检测到 {dup} 个重复三角形，已停止整批写入，避免叠网。")
    if not allow_overlap:
        import shapely as sh
        other=sf.Surface([r['tri'] for r in rows])
        for t in tris:
            face=tr.geometry(t)
            indices=other.index.query(face,predicate='intersects')
            if len(indices) and sh.relate_pattern(face,other.polys[indices],"2********").any():
                raise ValueError("拟导入的网与图面已有网平面重叠。请核对目标图，确需叠加不同期次时指定 allow_overlap=true。")

