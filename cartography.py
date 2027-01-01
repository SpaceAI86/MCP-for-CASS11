"""Contour fitting and annotation layout. All distances are drawing metres."""
from collections import Counter,defaultdict
import math
import numpy as np
from scipy.interpolate import BSpline
import shapely as sh
from shapely.affinity import rotate

def curve(points,closed):
    p=list(points)
    return sh.LineString(p+[p[0]] if closed else p)

def samples(controls,closed,segs=8):
    """Actual AutoCAD cubic-fit POLYLINE spans, with open clamped or cyclic knots."""
    a=np.asarray(controls,dtype=float)
    n=len(a)
    if n<4 or not 1<=segs<=32767: raise ValueError("三次样条需要至少四个控制点，分段数须为正。")
    spans=n if closed else n-3
    if spans*segs>300000:raise ValueError("单条平滑线的拟合点过多，请分段处理。")
    if closed:
        b=BSpline(np.arange(-3,n+4),np.vstack((a,a[:3])),3)
    else:
        b=BSpline(np.r_[[0]*3,np.arange(spans+1),[spans]*3],a,3)
    result=b(np.linspace(0.,spans,spans*segs+1))
    if closed:result[-1]=result[0]
    else:result[0],result[-1]=a[0],a[-1]
    return sh.LineString(result)

def as_line(xy,height,closed,index,**extra):
    pts=[tuple(p) for p in xy]
    orig=curve(pts,closed)
    return dict(xy=pts,height=height,closed=closed,index=index,length=orig.length,**extra)

def shape(line):
    if line.get('fit')=='bspline':return samples(line["xy"],line['closed'],line.get("segs",8))
    return curve(line["xy"],line['closed'])

def refine(pts,closed,reach):
    """Add controls near bends without moving the original endpoints."""
    controls=[pts[0]]
    for a,b in zip(pts,pts[1:]+([pts[0]] if closed else [])):
        length=math.dist(a,b)
        if length<=1e-11:continue
        q=min(.34,reach/length)
        for f in (q,1-q):
            controls.append((a[0]+f*(b[0]-a[0]),a[1]+f*(b[1]-a[1])))
        controls.append(b)
    if closed:controls.pop()
    return controls

def _conflict(a,b):
    if not a.intersects(b):return False
    # At a pass, open isolines may end at the same vertex.
    return not a.touches(b) or not a.intersection(b).difference(a.boundary.intersection(b.boundary)).is_empty

def fit(lines,tolerance,segs=8,mask=None,protect=None):
    if not math.isfinite(tolerance) or tolerance<=0:raise ValueError("平滑容差须为正，单位为米。")
    if not 1<=segs<=1024:raise ValueError("当前 SPLINESEGS 超出支持范围 1 至 1024。")
    originals=[shape(r) for r in lines]
    protected=list(protect or [])
    fixed=originals+protected
    tree=sh.STRtree(fixed)
    allowed=None if mask is None else mask.buffer(2e-8)
    if allowed is not None:sh.prepare(allowed)
    new=[]
    working=[]
    reasons={}
    for i,(row,line) in enumerate(zip(lines,originals)):
        if row.get("fit")=="bspline":
            raise ValueError("选中的等高线已经是三次样条，请用原始折线重新拟合。")
        p=list(sh.remove_repeated_points(line,tolerance=1e-10).coords)
        if row["closed"]:p=p[:-1]
        mode='geometry'
        chosen=None
        if len(p)<3 or line.length<1e-7 or not line.is_simple:mode="short_or_non_simple"
        else:
            for reach in (None,2.0*tolerance,.65*tolerance,.18*tolerance,.04*tolerance):
                controls=p if reach is None else refine(p,row["closed"],reach)
                if len(controls)<4:continue
                c=samples(controls,row['closed'],segs)
                if not c.is_simple or not c.length or (row["closed"] and not c.is_ring):continue
                if allowed is not None and not allowed.covers(c):
                    mode='boundary'
                    continue
                # Both directions, including added samples between vertices.
                dist=float(sh.hausdorff_distance(c,line,densify=.5))
                if not math.isfinite(dist) or dist>tolerance+1e-9:
                    mode='tolerance'
                    continue
                if any(j!=i and _conflict(c,fixed[j]) for j in tree.query(c,predicate="intersects")):
                    mode="neighbour"
                    continue
                chosen=dict(row,xy=controls,length=c.length,fit="bspline",segs=segs,deviation=dist)
                working.append(c)
                break
        if chosen is None:
            reasons[i]=mode
            chosen=dict(row,fit="linear",deviation=0.)
            working.append(line)
        new.append(chosen)
    # Two independently fitted curves can meet between the originals. Both
    # revert on contact, since every retained candidate was checked against all originals.
    clashes=set()
    if working:
        fitted=sh.STRtree(working)
        for i,g in enumerate(working):
            if i in reasons:continue
            for j in fitted.query(g,predicate="intersects"):
                if j>i and j not in reasons and _conflict(g,working[j]):
                    clashes.update((i,int(j)))
    for i in clashes:
        reasons[i]="pair_crossing"
        new[i]=dict(lines[i],fit="linear",deviation=0.)
    return new,dict(fitted=len(lines)-len(reasons),linear_fallbacks=len(reasons),
                    reasons=dict(Counter(reasons.values())),max_sampled_deviation_m=max((x['deviation'] for x in new),default=0.),
                    tolerance_m=tolerance,splinesegs=segs)

def _at(line,s,closed):
    return line.interpolate(s%line.length if closed else min(line.length,max(0,s)))

def _angle(line,along,width,closed):
    p=_at(line,along-width*.5,closed)
    r=_at(line,along+width*.5,closed)
    return math.atan2(r.y-p.y,r.x-p.x),p.distance(r)/width

def _angle_diff(a,b):
    return abs(math.atan2(math.sin(a-b),math.cos(a-b)))

def _readable(theta):
    return (theta+math.pi/2)%math.pi-math.pi/2 if abs(math.cos(theta))>1.e-10 else math.pi/2

def _orient(theta,at,h,idx,shapes,rows,radius):
    # The left normal of text should point uphill. Evaluate independent
    # neighbours locally, preferring the nearest reliable cross-slope projection.
    nx,ny=-math.sin(theta),math.cos(theta)
    score=math.inf
    chosen=None
    for ix in idx.query(at,predicate="dwithin",distance=radius):
        dz=rows[ix]['height']-h
        if abs(dz)<1e-9:continue
        path=shapes[ix]
        pt=path.interpolate(path.project(at))
        dx,dy=pt.x-at.x,pt.y-at.y
        r=math.hypot(dx,dy)
        proj=nx*dx+ny*dy
        if r<1e-7 or abs(proj)<r*.5:continue
        weight=r*r/abs(proj)
        if weight<score:
            score=weight
            chosen=theta+(math.pi if proj*dz<0 else 0.)
    return chosen if chosen is not None else _readable(theta),chosen is not None

def _places(length,spacing,closed):
    n=1 if spacing<=0 else max(1,int(length/spacing))
    if n>2000:raise ValueError("单线注记过多，请增大注记间距。")
    for k in range(n):
        yield (k+.5)*length/n,length/n

class _Obstacles:
    def __init__(self,shapes,scale):
        self.tree=sh.STRtree(shapes)
        self.dynamic=defaultdict(list)
        self.scale=scale
    def keys(self,box):
        a,b,c,d=[math.floor(x/self.scale) for x in box.bounds]
        for x in range(a,c+1):
            for y in range(b,d+1):yield x,y
    def add(self,box):
        for key in self.keys(box):self.dynamic[key].append(box)
    def blocked(self,box):
        return bool(len(self.tree.query(box,predicate='intersects'))) or any(
            box.intersects(prev) for key in self.keys(box) for prev in self.dynamic.get(key,[]))

def layout(rows,heights=1.,spacing=0.,decimals=1,index_only=False,orientation="uphill",offset=0.,
           obstacles=(),padding=.18,mask=None,extra_lines=()):
    if not 0<heights<=10000 or not 0<=spacing<=1e10 or not 0<=decimals<=6 or not 0<=padding<=5:
        raise ValueError("字高、间距、小数位或留白无效。")
    if not math.isfinite(offset) or abs(offset)>heights*10 or orientation not in ("uphill","readable"):
        raise ValueError("注记偏移不能超过十倍字高，方向只支持 uphill 或 readable。")
    paths=[shape(r) for r in rows]
    near=sh.STRtree(paths)
    others=sh.STRtree(extra_lines)
    used=_Obstacles(list(obstacles),heights*8)
    labels=[]
    skipped=Counter()
    # Index contours take precedence when the drawing is dense.
    for i in sorted(range(len(rows)),key=lambda j:(not rows[j]["index"],-paths[j].length)):
        line=paths[i]
        row=rows[i]
        if index_only and not row["index"]:continue
        h=row["height"]
        if abs(h)<.5*(10.**-decimals):h=0.
        text=f"{h:.{decimals}f}"
        width=heights*max(1.6,sum(.44 if v=="." else .73 for v in text))
        span=width+2*heights*padding
        if line.length<1.15*span:
            skipped["too_short"]+=1
            continue
        for centre,slot in _places(line.length,spacing,row["closed"]):
            candidates=[]
            for delta in (0,-.12,.12,-.23,.23,-.34,.34,-.41,.41):
                along=centre+slot*delta
                if not row["closed"] and not span*.58<=along<=line.length-span*.58:continue
                theta,chord=_angle(line,along,span,row["closed"])
                if chord<.94:continue
                t1,_=_angle(line,along-.3*span,.4*span,row["closed"])
                t2,_=_angle(line,along+.3*span,.4*span,row["closed"])
                bend=_angle_diff(t1,t2)
                if bend>.62:continue
                candidates.append((bend+.13*abs(delta),along,theta))
            placed=False
            for _,along,theta in sorted(candidates):
                pt=_at(line,along,row["closed"])
                certain=False
                if orientation=="uphill":
                    theta,certain=_orient(theta,pt,row["height"],near,paths,rows,heights*80)
                else:theta=_readable(theta)
                cx=pt.x-math.sin(theta)*offset
                cy=pt.y+math.cos(theta)*offset
                r=heights*(.55+padding)
                footprint=rotate(sh.box(cx-span/2,cy-r,cx+span/2,cy+r),theta,origin=(cx,cy),use_radians=True)
                if mask is not None and not mask.covers(footprint):continue
                if used.blocked(footprint) or len(others.query(footprint,predicate="intersects")):continue
                if any(j!=i for j in near.query(footprint,predicate="intersects")):continue
                used.add(footprint)
                labels.append(dict(source_index=i,text=text,x=cx,y=cy,height=row["height"],angle=theta%(2*math.pi),
                                   text_height=heights,uphill_confirmed=certain,station=along))
                placed=True
                break
            if not placed:skipped["no_clear_position"]+=1
    return labels,dict(labels=len(labels),labelled_lines=len({l['source_index'] for l in labels}),
                       uphill_confirmed=sum(l['uphill_confirmed'] for l in labels),skipped=dict(skipped))

