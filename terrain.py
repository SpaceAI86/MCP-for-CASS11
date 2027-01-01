"""Piecewise planar TIN, linear contouring, exact vertical cut and fill in metre units."""
import math
from collections import defaultdict
from itertools import pairwise
import numpy as np
import shapely as sh
from scipy.spatial import Delaunay,QhullError

def det(a,b,c):
    return (b[0]-a[0])*(c[1]-a[1])-(b[1]-a[1])*(c[0]-a[0])

def area(t):
    return abs(det(*t))*.5

def triangulate(points):
    pts={}
    for x,y,z in points:
        if (x,y) in pts:
            raise ValueError(f"平面点位重复 ({x},{y})，请先处理重合测点。")
        pts[x,y]=z
    if len(pts)<3: raise ValueError("建网至少需要三个不同且不共线的点。")
    data=list(points)
    xy=np.asarray(data,dtype=float)[:,:2]
    try: mesh=Delaunay(xy-xy.mean(0))
    except QhullError as exc: raise ValueError("平面点共线或退化，无法建网。") from exc
    if len(np.unique(mesh.simplices))!=len(points):
        raise ValueError("存在近重合点，建网会遗漏测点。")
    return [tuple(data[i] for i in tri) for tri in mesh.simplices]

def geometry(t):
    return sh.Polygon([p[:2] for p in t])

def validate(tris):
    if not tris or any(area(t)<1e-12 for t in tris):
        raise ValueError("三角网为空或含退化三角形。")
    values={}
    for tri in tris:
        for x,y,z in tri:
            if abs(values.setdefault((x,y),z)-z)>1e-8:
                raise ValueError("三角网的同一顶点有多个高程。")
    if len(tris)>1:
        polys=[geometry(t) for t in tris]
        index=sh.STRtree(polys)
        a,b=index.query(polys,predicate="intersects")
        use=a<b
        ps=np.asarray(polys)
        if np.any(sh.relate_pattern(ps[a[use]],ps[b[use]],"2********")):
            raise ValueError("存在重叠三角形，已拒绝重复计量。")

        # A T-junction may share an edge without using the same vertices. Check
        # each non-node contact on the opposite face before volume integration.
        # A normal conforming mesh has no such contacts.
        if not sh.coverage_is_valid(ps):
            points=np.array([(x,y,z) for (x,y),z in values.items()])
            idx,faces=index.query(sh.points(points[:,:2]),predicate="intersects")
            arr=np.asarray(tris,dtype=float)
            chunk=65536
            for k in range(0,len(idx),chunk):
                q=points[idx[k:k+chunk]]
                t=arr[faces[k:k+chunk]]
                interior=~np.any(np.all(t[:,:,:2]==q[:,None,:2],axis=2),axis=1)
                for pt,tri in zip(q[interior],t[interior]):
                    u,v,w=tri
                    z=u[2]+((v[2]-u[2])*det(u,pt,w)+(w[2]-u[2])*det(u,v,pt))/det(u,v,w)
                    if abs(z-pt[2])>1.e-6:
                        raise ValueError(f"三角网公共边高程冲突，位置 ({pt[0]:.4f},{pt[1]:.4f})，请核对三角网。")

def clipped(tris,boundary=None,holes=None):
    if not boundary:
        if holes:raise ValueError("排除区域必须同时提供外边界。")
        return tris
    for ring in [boundary]+list(holes or []):
        if len(ring)<3 or not all(len(p)==2 and all(math.isfinite(n) for n in p) for p in ring):
            raise ValueError("范围线至少含三个 [东,北] 顶点。")
    mask=sh.Polygon(boundary,holes or [])
    if not mask.is_valid or mask.area<=0:raise ValueError("边界或扣除区无效，请检查交叉、面积和包含关系。")
    sh.prepare(mask)
    out=[]
    for t in tris:
        poly=geometry(t)
        if mask.covers(poly):
            out.append(t)
            continue
        if not mask.intersects(poly):continue
        part=poly.intersection(mask)
        if not part.area:continue
        a,b,c=t
        den=det(a,b,c)
        def lift(p):
            for v in t:
                if p==tuple(v[:2]):return v
            z=a[2]+((b[2]-a[2])*det(a,p,c)+(c[2]-a[2])*det(a,b,p))/den
            return (*p,round(z,10))
        for piece in sh.get_parts(sh.constrained_delaunay_triangles(part)):
            tri=tuple(lift(pt) for pt in sh.orient_polygons(piece).exterior.coords[:-1])
            if area(tri)>1e-12:out.append(tri)
    covered=math.fsum(map(area,out))
    if not out or abs(covered-mask.area)>max(1e-7,1e-9*mask.area):
        raise ValueError(f"边界未被地形完整覆盖或有重叠，拒绝外推。范围 {mask.area:.6f} m²，覆盖 {covered:.6f} m²。")
    return out

def summary(tris):
    zs=[v[2] for t in tris for v in t]
    return dict(triangles=len(tris),area_m2=math.fsum(map(area,tris)),min_height=min(zs),max_height=max(zs))

def contours(tris,interval,base,index_every):
    if not (interval>0 and math.isfinite(interval) and math.isfinite(base) and index_every>=1):
        raise ValueError("等高距和计曲线倍数须为正数。")
    levels=defaultdict(set)
    steps=0
    for t in tris:
        z=[p[2] for p in t]
        lo,hi=[math.floor((v-base)/interval+1e-10) for v in (min(z),max(z))]
        steps+=hi-lo
        if steps>500000: raise ValueError("等高线段预计超过50万，请增大等高距或缩小范围。")
        for i in range(lo+1,hi+1):
            h=round(base+i*interval,10)
            hits=set()
            for u,v in pairwise((*t,t[0])):
                if u[2]>v[2]:u,v=v,u
                if u[2]<h<=v[2]:
                    f=(h-u[2])/(v[2]-u[2])
                    hits.add(tuple(round(u[k]+f*(v[k]-u[k]),9) for k in (0,1)))
            if len(hits)==2:levels[i].add(tuple(sorted(hits)))
    lines=[]
    for i,segs in sorted(levels.items()):
        merged=sh.line_merge(sh.MultiLineString(sorted(segs)))
        for line in sh.get_parts(merged):
            pts=list(line.coords)
            if len(pts)<2 or line.length==0:continue
            closed=pts[0]==pts[-1]
            lines.append(dict(height=round(base+i*interval,10),index=(i%index_every==0),
                              closed=closed,xy=pts[:-1] if closed else pts,length=line.length))
    return lines

def side(tri,sign):
    """Clip a linear height difference to positive halfspace, triangulate fan."""
    pts=[]
    for a,b in pairwise((*tri,tri[0])):
        if sign*a[2]>0:pts.append(a)
        if (a[2]>0)!=(b[2]>0) or (a[2]<0)!=(b[2]<0):
            f=a[2]/(a[2]-b[2])
            pts.append((a[0]+f*(b[0]-a[0]),a[1]+f*(b[1]-a[1]),0.0))
    total,vol=0.,0.
    for i in range(2,len(pts)):
        tri=(pts[0],pts[i-1],pts[i])
        s=area(tri)
        total+=s
        vol+=s*sign*sum(pt[2] for pt in tri)/3
    return total,vol

def volumes(tris,design,slope_e=0.,slope_n=0.,origin=None):
    if (slope_e or slope_n) and not origin:raise ValueError("斜面设计需提供基点 [东,北]。")
    origin=origin or [0.,0.]
    if len(origin)!=2 or not all(math.isfinite(v) for v in (design,slope_e,slope_n,*origin)):
        raise ValueError("设计参数无效。")
    def diff(x,y,z):
        h=z-(design+slope_e*(x-origin[0])+slope_n*(y-origin[1]))
        return (x,y,0. if abs(h)<1e-10 else h)
    values=[]
    for tri in tris:
        t=tuple(diff(*p) for p in tri)
        values.append((*side(t,1),*side(t,-1),area(t)*sum(p[2] for p in t)/3))
    ca,cut,fa,fill,net=map(math.fsum,zip(*values))
    stats=summary(tris)
    tol=1e-8*max(1.,cut+fill)
    if not math.isclose(cut-fill,net,abs_tol=tol):
        raise ArithmeticError("挖填积分未通过净方校验。")
    return dict(**stats,cut_m3=cut,fill_m3=fill,net_cut_minus_fill_m3=net,cut_area_m2=ca,fill_area_m2=fa,
                level_area_m2=max(0,stats["area_m2"]-ca-fa),design_height=design,slope_e=slope_e,slope_n=slope_n,origin=origin)

