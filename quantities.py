"""Volume integration over cross-period overlays and surveyed square grids."""
from collections import defaultdict
import math
import numpy as np
import shapely as sh
from shapely.affinity import affine_transform
from shapely.geometry.polygon import orient
import terrain as tr
from surfaces import parts,pieces,value,coverage,plane

def cross(u,v):
    # Match the point from either direction of a shared edge.
    if u[2]>v[2]:u,v=v,u
    t=-u[2]/(v[2]-u[2])
    return u[0]+t*(v[0]-u[0]),u[1]+t*(v[1]-u[1]),0.

def split(delta,sign):
    out=[]
    for u,v in zip(delta,delta[1:]+delta[:1]):
        if sign*u[2]>=0:out.append(u)
        if u[2]*v[2]<0:out.append(cross(u,v))
    return tuple(out)

def total(poly):
    if len(poly)<3:return 0.,0.
    a=v=0.
    for j in range(2,len(poly)):
        t=(poly[0],poly[j-1],poly[j])
        ar=tr.area(t)
        a+=ar
        v+=ar*(poly[0][2]+poly[j-1][2]+poly[j][2])/3
    return a,abs(v)

def _shape(poly):return tuple((v[0],v[1]) for v in poly)

class Accum:
    def __init__(self,maps):
        self.rows=[]
        self.patches=[] if maps else None
        self.edges=defaultdict(int) if maps else None
        self.max_cut=0.
        self.max_fill=0.
    def measure(self,t):
        # t contains E,N,first elevation,second or design elevation.
        delta=tuple((x,y,a-b if abs(a-b)>1e-9 else 0.) for x,y,a,b in t)
        hi=max(p[2] for p in delta)
        lo=min(p[2] for p in delta)
        self.max_cut=max(self.max_cut,hi)
        self.max_fill=max(self.max_fill,-lo)
        c=split(delta,1) if hi>0 else ()
        f=split(delta,-1) if lo<0 else ()
        ac,vc=total(c)
        af,vf=total(f)
        if self.patches is not None:
            for tag,pl in (("cut",c),("fill",f)):
                if len(pl)>2:self.patches.append((tag,_shape(pl)))
            if hi>=0>=lo and hi!=lo:
                zeros=[p for p in c or f if p[2]==0]
                if len(zeros)==2:
                    e=tuple(sorted((round(p[0],8),round(p[1],8)) for p in zeros))
                    if e[0]!=e[1]:self.edges[e]|=(1 if hi>0 else 0)|(2 if lo<0 else 0)
        row=(ac,af,vc,vf,tr.area(t),sum(p[2] for p in delta)*tr.area(t)/3)
        self.rows.append(row)
        return row
    def finish(self,scope):
        result=sums(self.rows)
        if abs(result['area_m2']-scope['area_m2'])>max(1e-6,scope["area_m2"]*1e-8):
            raise ArithmeticError("积分面积与实际覆盖范围不符，已停止。")
        result.update(max_cut_depth_m=self.max_cut,max_fill_depth_m=self.max_fill)
        lines=[]
        if self.edges:
            segs=[e for e,v in self.edges.items() if v==3]
            if segs:
                lines=[list(g.coords) for g in sh.get_parts(sh.line_merge(sh.MultiLineString(segs)))]
        return {**scope,**result},lines

def sums(rows):
    if not rows:raise ValueError("范围内没有可计量的面积。")
    ac,af,vc,vf,area,net=map(math.fsum,zip(*rows))
    if (abs(vc-vf-net)>max(1e-7,1e-8*(vc+vf)) or
            ac+af>area+max(1.e-7,area*1.e-8)):
        raise ArithmeticError("挖填分区与净体积校核失败。")
    return dict(area_m2=area,cut_area_m2=ac,fill_area_m2=af,level_area_m2=max(0.,area-ac-af),
                cut_m3=vc,fill_m3=vf,net_cut_minus_fill_m3=net)

def compare(first,second,boundary=None,holes=None,maps=False,details=False):
    """Intersect different triangulations before evaluating the linear difference."""
    mask,scope=coverage(first,second,boundary,holes)
    acc=Accum(maps)
    patches=[]
    intersections=0
    check=[]
    for n,poly in enumerate(first.polys):
        if boundary is not None and not mask.intersects(poly):continue
        t=first.triangles[n]
        for j in sorted(second.index.query(poly)):
            other=second.polys[j]
            if not poly.intersects(other):continue
            patch=poly.intersection(other)
            if patch.area<1.e-13:continue
            if boundary is not None:patch=patch.intersection(mask)
            r=second.triangles[j]
            for cell in parts(patch):
                intersections+=1
                mid=tuple(cell.centroid.coords[0])
                check.append(cell.area*(value(t,mid)-value(r,mid)))
                for base in pieces(cell,convex=boundary is None):
                    tri=tuple((p[0],p[1],value(t,p),value(r,p)) for p in base)
                    row=acc.measure(tri)
                    if details:
                        patches.append(dict(first_id=n+1,second_id=int(j)+1,vertices=tri,**sums([row])))
    totals,lines=acc.finish(scope)
    residual=math.fsum(check)-totals['net_cut_minus_fill_m3']
    if abs(residual)>max(1e-6,totals['area_m2']*2e-8,(totals["cut_m3"]+totals["fill_m3"])*1e-8):
        raise ArithmeticError("叠加网分片重心校核未通过。")
    totals.update(method="tin_overlay",first=first.name,second=second.name,overlay_pieces=intersections,
                  subtriangles=len(acc.rows),net_check_error_m3=residual,sign="一期减二期，正挖负填")
    return dict(summary=totals,details=patches,mask=mask,patches=acc.patches,zero_lines=lines)

def _bounds(mask,cell,grid_origin,angle):
    if grid_origin is None:grid_origin=list(mask.bounds[:2])
    if (len(grid_origin)!=2 or not all(math.isfinite(x) for x in [*grid_origin,angle,cell])
            or cell<1e-4 or cell>1.e8):
        raise ValueError("方格边长、格网原点或角度无效。")
    x0,y0=grid_origin
    a=math.radians(angle%360)
    c,s=math.cos(a),math.sin(a)
    if abs(c)<1e-14:c=0.
    if abs(s)<1e-14:s=0.
    matrix=[c,-s,s,c,x0,y0]
    def forward(x,y):return x0+c*x-s*y,y0+s*x+c*y
    local=affine_transform(mask,[c,s,-s,c,-x0*c-y0*s,x0*s-y0*c])
    xmin,ymin,xmax,ymax=local.bounds
    first_x=math.floor(xmin/cell+1e-10)
    first_y=math.floor(ymin/cell+1e-10)
    nx=math.ceil(xmax/cell-1e-10)-first_x
    ny=math.ceil(ymax/cell-1e-10)-first_y
    if nx*ny>100000 or nx<1 or ny<1:
        raise ValueError("格网尺寸无效或超过 10 万格，请调整格长或分区。")
    sh.prepare(local)
    return local,forward,first_x,first_y,nx,ny,grid_origin

def grid(first,cell_size,design_height=None,slope_e=0.,slope_n=0.,origin=None,second=None,
         boundary=None,holes=None,grid_origin=None,angle_deg=0.,maps=False):
    if second is not None and (design_height is not None or slope_e or slope_n or origin is not None):
        raise ValueError("设计三角网与设计平面不可同时指定。")
    design=second.sample if second is not None else plane(design_height,slope_e,slope_n,origin)
    mask,scope=coverage(first,second,boundary,holes)
    local,transform,ix,iy,nx,ny,go=_bounds(mask,cell_size,grid_origin,angle_deg)
    nodes={}
    cells=[]
    def put(pt):
        key=tuple(pt)
        if key not in nodes:nodes[key]=len(nodes)
        return nodes[key]
    for j in range(iy,iy+ny):
        for i in range(ix,ix+nx):
            x1,y1,x2,y2=(i*cell_size,j*cell_size,(i+1)*cell_size,(j+1)*cell_size)
            box=sh.box(x1,y1,x2,y2)
            if not local.intersects(box):continue
            inside=local.covers(box)
            g=box if inside else local.intersection(box)
            if g.area<=max(1e-13,cell_size**2*1e-13):continue
            full=inside or (abs(g.area-cell_size**2)<=cell_size**2*1e-12 and not box.difference(g).area)
            if full:
                corners=[put(k) for k in [(x1,y1),(x2,y1),(x2,y2),(x1,y2)]]
                faces=None
                centre=transform((x1+x2)/2,(y1+y2)/2)
            else:
                faces=[]
                for piece in parts(g):
                    for tri in pieces(piece.simplify(0,preserve_topology=True)):
                        faces.append(tuple(put(k) for k in tri))
                if not faces:continue
                corners=list(dict.fromkeys(k for tri in faces for k in tri))
                pos=g.representative_point()
                centre=transform(pos.x,pos.y)
            cells.append(dict(row=j-iy+1,col=i-ix+1,center=centre,full=full,nodes=corners,faces=faces))
    if not nodes:raise ValueError("无可计算网格。")
    coords=[transform(*p) for p in nodes]
    heights=first.sample(coords)
    targets=design(coords)
    pts=[(x,y,float(z),float(h)) for (x,y),z,h in zip(coords,heights,targets)]
    acc=Accum(maps)
    row_sums=defaultdict(list)
    col_sums=defaultdict(list)
    check=[]
    for cell in cells:
        vertices=[pts[k] for k in cell['nodes']]
        faces=cell.pop('faces')
        if cell['full']:
            middle=tuple(math.fsum(col)/4. for col in zip(*vertices))
            work=[acc.measure((u,v,middle)) for u,v in zip(vertices,vertices[1:]+vertices[:1])]
            check.append((middle[2]-middle[3])*cell_size**2)
        else:
            work=[acc.measure(tuple(pts[k] for k in tri)) for tri in faces]
            check.append(math.fsum(r[5] for r in work))
        cell.update(sums(work))
        row_sums[cell["row"]].extend(work)
        col_sums[cell["col"]].extend(work)
        cell["nodes"]=[k+1 for k in cell["nodes"]]
    stats,lines=acc.finish(scope)
    residual=math.fsum(check)-stats["net_cut_minus_fill_m3"]
    tol=max(1.e-6,stats['area_m2']*2e-8,(stats['cut_m3']+stats['fill_m3'])*1.e-8)
    if abs(residual)>tol:raise ArithmeticError("格网四角平均值校核失败。")
    stats.update(method='square_grid',first=first.name,second=second.name if second else 'design_plane',
                 sign='现状减设计，正挖负填',cell_size_m=cell_size,grid_origin=go,angle_deg=angle_deg,
                 design_height=design_height,design_origin=origin,slope_e=slope_e,slope_n=slope_n,
                 cells=len(cells),full_cells=sum(c["full"] for c in cells),
                 clipped_cells=sum(not c["full"] for c in cells),rows=ny,columns=nx,nodes=len(pts),
                 net_check_error_m3=residual,min_height=float(min(heights)),max_height=float(max(heights)))
    gridlines=[]
    if maps:
        for i in range(ix,ix+nx+1):
            gridlines.append(sh.LineString([transform(i*cell_size,j*cell_size) for j in (iy,iy+ny)]))
        for j in range(iy,iy+ny+1):
            gridlines.append(sh.LineString([transform(i*cell_size,j*cell_size) for i in (ix,ix+nx)]))
        # The outline is drawn separately; only interior grid lines are needed.
        gridlines=[list(k.coords) for g in gridlines for k in sh.get_parts(g.intersection(mask).difference(mask.boundary))
                   if k.geom_type=='LineString' and k.length>1.e-7]
    return dict(summary=stats,mask=mask,cells=cells,nodes=pts,zero_lines=lines,grid_lines=gridlines,patches=acc.patches,
                row_totals=[dict(row=k,**sums(v)) for k,v in sorted(row_sums.items())],
                column_totals=[dict(col=k,**sums(v)) for k,v in sorted(col_sums.items())])

