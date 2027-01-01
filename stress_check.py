"""Reproducible CPU-only stress cases with an independent analytic plane."""
import time, math,json
import numpy as np
from pathlib import Path
import terrain as tr, quantities as q, surfaces as sf, cartography as cg

def run():
    x=463728.728
    y=3181378.109
    rng=np.random.default_rng(311)
    def cloud(n,slope,flat=False):
        coords=[(0.,0.),(1000.,0.),(1000.,1000.),(0.,1000.)]+list(map(tuple,rng.random((n-4,2))*1000.))
        points=[(x+i,y+j,21. if flat else 11.+slope*i) for i,j in coords]
        return sf.Surface(tr.triangulate(points))
    times={}
    start=time.perf_counter()
    a=cloud(10000,.02)
    b=cloud(3200,.0,True)
    times['mesh_s']=time.perf_counter()-start
    print("TIN",len(a.triangles),len(b.triangles),times,flush=True)
    start=time.perf_counter()
    g=q.grid(a,5.,21.)
    times['grid_s']=time.perf_counter()-start
    print("GRID",g['summary']["cells"],g['summary']['cut_m3'],g['summary']['fill_m3'],times,flush=True)
    start=time.perf_counter()
    v=q.compare(a,b)
    times['overlay_s']=time.perf_counter()-start
    print("OVERLAY",v['summary']['cut_m3'],v['summary']['fill_m3'],times,flush=True)
    for r in (g,v):
        for key,expected in (('area_m2',1e6),('cut_m3',2.5e6),('fill_m3',2.5e6),('net_cut_minus_fill_m3',0.)):
            assert math.isclose(r['summary'][key],expected,rel_tol=1e-9,abs_tol=1e-4),(key,r['summary'][key])
    return dict(first_points=10000,second_points=3200,first_triangles=len(a.triangles),second_triangles=len(b.triangles),
                grid=g['summary'],epochs=v['summary'],elapsed=times)
if __name__=='__main__':
    r=run()
    Path(__file__).with_name("stress.json").write_text(json.dumps(r,ensure_ascii=False,indent=2),encoding="utf8")
    print("STRESS PASS")

