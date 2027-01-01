"""CASS survey and TIN domain operations, metre units. No extrapolation."""
from pathlib import Path
import hashlib
import math
import re
import numpy as np
import shapely as sh
import terrain as tr

def read_sjw(path,xyz):
    f=Path(path)
    if not f.is_absolute() or not re.fullmatch('[a-zA-Z]:',f.drive) or f.suffix.lower()!='.sjw' or not f.is_file():
        raise ValueError("请指定本机 .sjw 三角网文件绝对路径。")
    if f.stat().st_size>32*1024*1024:raise ValueError("SJW 文件超过 32 MiB，请按工程范围分区。")
    data=f.read_bytes()
    try:
        values=data.decode("utf-8-sig").split()
        if not values or values.pop().lower()!='nil' or len(values)%9 or not values:
            raise ValueError()
        coords=[float(x) for x in values]
        tris=[tuple(xyz(coords[j:j+3]) for j in range(i,i+9,3)) for i in range(0,len(coords),9)]
    except (UnicodeError,ValueError):
        raise ValueError("需要 CASS 文本 SJW，每个三角形九个数值，文件以 nil 结束。") from None
    tr.validate(tris)
    return tris,hashlib.sha256(data).hexdigest()

def region(boundary,holes):
    if boundary is None:
        if holes:raise ValueError("有扣除区时需指定外边界。")
        return None
    for r in [boundary]+list(holes or []):
        if len(r)<3 or not all(len(pt)==2 and all(math.isfinite(x) and abs(x)<=1e10 for x in pt) for pt in r):
            raise ValueError("边界须含至少三个 [东,北] 顶点。")
    shape=sh.Polygon(boundary,holes or [])
    if not shape.is_valid or shape.area<1e-10:raise ValueError("范围无效，检查自交、面积以及扣除区域是否在外环内部。")
    return shape

def parts(g):
    if g.is_empty:return
    if g.geom_type=='Polygon':
        if g.area>1e-13:yield g
    elif g.geom_type in ('MultiPolygon','GeometryCollection'):
        for sub in g.geoms:yield from parts(sub)

def pieces(poly,convex=False):
    """Triangles fully inside a clipped polygon, including islands."""
    if poly.area<1e-13:return
    if convex or (len(poly.exterior.coords)==4 and not poly.interiors):
        vs=list(poly.exterior.coords)[:-1]
        for k in range(1,len(vs)-1):
            t=(vs[0],vs[k],vs[k+1])
            if tr.area(t)>1.e-13:yield t
    else:
        for face in sh.get_parts(sh.constrained_delaunay_triangles(poly)):
            if face.area>1e-13:yield tuple(face.exterior.coords[:-1])

def value(t,p):
    a,b,c=t
    return a[2]+((b[2]-a[2])*tr.det(a,p,c)+(c[2]-a[2])*tr.det(a,b,p))/tr.det(a,b,c)

class Surface:
    def __init__(self,triangles,name="TIN"):
        if not triangles or any(tr.area(t)<=1e-13 for t in triangles):raise ValueError("空网或退化网。")
        self.triangles=triangles
        self.name=name
        self.array=np.asarray(triangles,dtype=float)
        self.polys=sh.polygons(self.array[:,:,:2])
        self.index=sh.STRtree(self.polys)
        self._shape=None
    @property
    def footprint(self):
        if self._shape is None:
            combined=sh.coverage_union_all(self.polys)
            target=math.fsum(sh.area(self.polys))
            if not combined.is_valid:combined=sh.union_all(self.polys)
            if not combined.is_valid or abs(combined.area-target)>max(1e-7,target*1e-9):
                raise ValueError("输入三角网有重叠或未闭合，无法可靠计算覆盖范围。")
            self._shape=combined
        return self._shape
    def sample(self,pts):
        if not len(pts):return np.array([])
        xy=np.asarray(pts,dtype=float)
        if xy.ndim!=2 or xy.shape[1]!=2 or not np.isfinite(xy).all():
            raise ValueError("采样位置必须为 [东,北]。")
        p=sh.points(xy)
        ix,faces=self.index.query(p,predicate='intersects')
        z=np.full(len(xy),np.nan)
        if len(ix):
            t=self.array[faces]
            a=t[:,0,:]
            b,c=t[:,1,:]-a,t[:,2,:]-a
            q=xy[ix]-a[:,:2]
            def cr(x,y):return x[:,0]*y[:,1]-x[:,1]*y[:,0]
            vals=a[:,2]+(b[:,2]*cr(q,c)+c[:,2]*cr(b,q))/cr(b,c)
            z[ix]=vals
            if np.any(np.abs(z[ix]-vals)>1e-6):raise ValueError("网格公共边上的高程不一致。")
        # Allow only sub-micrometre round-off at a calculated boundary point.
        for i in np.flatnonzero(np.isnan(z)):
            j=self.index.nearest(p[i])
            if self.polys[j].distance(p[i])>1.e-7:
                raise ValueError(f"点 ({xy[i,0]:.4f},{xy[i,1]:.4f}) 超出三角网，未外推。")
            z[i]=value(self.triangles[j],xy[i])
        if not np.isfinite(z).all():raise ValueError("无效的插值高程。")
        return z

def coverage(first,second=None,boundary=None,holes=None):
    a=first.footprint
    b=second.footprint if second is not None else a
    common=a.intersection(b) if second is not None else a
    if common.is_empty or common.area<1e-9:raise ValueError("两个地形没有可计量的共同覆盖面积。")
    requested=region(boundary,holes)
    work=common
    if requested is not None:
        missing=requested.difference(common).area
        if missing>max(1e-7,requested.area*1.e-9):
            raise ValueError(f"计算边界没有被地形完整覆盖，缺少 {missing:.6f} m²，不作外推。")
        work=common.intersection(requested)
    work=sh.union_all(list(parts(work)))
    if work.is_empty or not work.is_valid:raise ValueError("无有效的核算范围。")
    info=dict(scope="specified" if requested is not None else "overlap" if second is not None else "entire_tin",
              area_m2=work.area,first_area_m2=a.area)
    if second is not None:
        info.update(second_area_m2=b.area,overlap_m2=common.area,
                    first_only_m2=max(0.,a.area-common.area),second_only_m2=max(0.,b.area-common.area))
    return work,info

def plane(design_height,slope_e,slope_n,origin):
    if design_height is None or ((slope_e or slope_n) and origin is None):
        raise ValueError("平面设计需要设计标高，斜面还需要基点 [东,北]。")
    o=[0.,0.] if origin is None else origin
    if len(o)!=2 or not all(math.isfinite(x) for x in [design_height,*o,slope_e,slope_n]):
        raise ValueError("设计标高、坡度或基点无效。")
    def evaluate(pts):
        data=np.asarray(pts,dtype=float)
        out=design_height+(data[:,0]-o[0])*slope_e+(data[:,1]-o[1])*slope_n
        if not np.isfinite(out).all():raise ValueError("设计高程超出数值范围。")
        return out
    return evaluate

