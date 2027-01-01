"""Drive the installed Codex MCP client, not direct in-process tool calls.
Run on a known blank, unsaved CASS11 session only. All work uses newly created documents.
"""
import math,os,sys,json,subprocess,threading,queue,shutil,itertools,time,csv,collections
from pathlib import Path
import win32process
import win32com.client as com
base=Path(__file__).resolve().parent.parent
sys.path.insert(0,str(base))
import server as cad
from cad_terrain import get_xdata
from surfaces import read_sjw
from datetime import datetime

output=Path(sys.argv[1]).resolve()
pid=int(sys.argv[2])
which=sys.argv[3:]
samples=output/'样例数据'
evidence=output/'验证记录'
sheets=output/'图纸'
reports=output/'计算书'
template=cad.BASE/'ACADISO.dwt'
assert __debug__ and template.is_file() and all(f.is_dir() for f in (samples,evidence,sheets,reports))
proc=subprocess.Popen([shutil.which('codex.exe'),'app-server'],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
stream=queue.Queue()
def read_server():
    for line in proc.stdout:
        try:stream.put(json.loads(line))
        except ValueError:pass
    stream.put(None)
threading.Thread(target=read_server,daemon=True).start()
seq=itertools.count(1)
def ask(method,params,notify=False):
    msg=dict(method=method,params=params)
    if not notify:msg["id"]=next(seq)
    proc.stdin.write((json.dumps(msg,ensure_ascii=False)+"\n").encode())
    proc.stdin.flush()
    if notify:return
    deadline=time.monotonic()+340
    while time.monotonic()<deadline:
        response=stream.get(timeout=340)
        if response is None:raise RuntimeError("app-server exited")
        if response.get("id")==msg["id"]:
            if 'error' in response:raise RuntimeError(str(response["error"])[:350])
            return response["result"]
    raise TimeoutError(method)

def call(name,fail='',**kw):
    start=time.perf_counter()
    r=ask('mcpServer/tool/call',dict(threadId=tid,server='cass11',tool=name,arguments=kw))
    if bool(r.get('isError'))!=bool(fail):raise RuntimeError(name+' '+str(r)[:600])
    if fail:
        assert fail in str(r['content']),str(r)[:360]
        result={'expected_refusal':fail}
    else:
        result=r.get('structuredContent') or json.loads(r['content'][0]['text'])
    elapsed=time.perf_counter()-start
    info=dict(tool=name,elapsed_s=round(elapsed,4),passed=not bool(fail))
    if fail:info["expected_refusal"]=fail
    log.append(info)
    print(' ',name,('refused as expected' if fail else 'OK'),round(elapsed,3),flush=True)
    return result

def status():
    r=call("status")
    assert r['target']==t and r['cass_loaded']
    return r
def source(name):
    path=str(samples/name)
    v=call("inspect_sjw" if name.endswith("sjw") else "inspect_dat",path=path)
    return dict(path=path,sha256=v["sha256"])
def entity(handles):
    return call('entities',target=t,handles=handles)['items']
def near(x,y):assert math.isclose(x,y,abs_tol=1e-6),(x,y)
def volumes(r,cut,fill,area):
    near(r['cut_m3'],cut)
    near(r['fill_m3'],fill)
    near(r['net_cut_minus_fill_m3'],cut-fill)
    near(r['area_m2'],area)
def view():
    return str(win32process.GetWindowThreadProcessId(a.HWND)[1])+"/"+str(a.ActiveDocument.HWND)+"/"+a.ActiveDocument.Name

def verify_saved(path,orig_count):
    db=a.GetInterfaceObject("ObjectDBX.AxDbDocument.24")
    db.Open(str(path))
    assert db.ModelSpace.Count==orig_count
    rows=collections.Counter((o.Layer,o.ObjectName) for o in db.ModelSpace)
    result=dict(entities=orig_count,file=path.name,counts={k[0]+"/"+k[1]:n for k,n in sorted(rows.items())})
    print(' reopened',path.name,orig_count,flush=True)
    return result

def basic():
    assert call("layers",target=t,contains="DGX")['layers']
    assert call("lookup_code",keyword='3270')['Feature.txt']
    c=call("survey_coordinate",target=t,point=[456.125,123.25,8.5])
    assert "X=123.250" in c['cass_output'] and "Y=456.125" in c['cass_output']
    v=call("distance_azimuth",target=t,first=[100,100,0],second=[103,104,0])
    assert '5.000' in v["cass_output"]
    dat=source('example.dat')
    wrong=call("draw_polyline",fail="不匹配",target=t+"-wrong",vertices=[[100,100],[110,110]])
    assert status()['entities']==0
    pts=call("plot_dat",target=t,label_height=.16,**dat)
    items=entity(pts['point_handles'])
    assert [item['Coordinates'][2] for item in items]==[12.345,13.25,15.125]
    outline=call("draw_polyline",target=t,vertices=[[100,100],[103,100],[103,104]],closed=True)
    near(outline['length'],12)
    near(outline["area"],6)
    assert status()['entities']==7
    return dict(points=pts['points'],length=outline['length'],area=outline['area'],survey=c,distance=v),7

def chain():
    src=source('slope.dat')
    points=call("plot_cass_heights",target=t,**src)
    assert points['points']==5
    tin=call('build_tin',target=t,handles=points['handles'])
    assert tin['triangles']==4 and tin['area_m2']==100.
    mesh=dict(target=t,handles=tin['handles'])
    linear=call('generate_contours',interval=1,**mesh)
    assert linear['lines']==10 and linear['index_lines']==2
    v=call("earthwork",design_height=15,**mesh)
    volumes(v,125,125,100)
    p=str(samples/'export-test.sjw')
    saved=call('export_sjw',output_path=p,**mesh)
    check=call('inspect_sjw',path=p)
    assert check['sha256']==saved['sha256'] and check['triangles']==4
    call("export_sjw",fail="覆盖",output_path=p,**mesh)
    spots=call("spot_heights",**mesh,positions=[[101.125,102],[107.25,108]],draw=True,decimals=2)
    r=entity(spots['handles'])
    assert r[0]['Name'].upper()=="GC200" and r[1]['attributes']['height']=='17.25'
    near(r[0]['InsertionPoint'][2],11.125)
    call('spot_heights',fail="超出",**mesh,positions=[[99,104]],draw=True)
    bn=call("draw_polyline",target=t,vertices=[[101,101],[109,101],[109,109],[101,109]],closed=True,layer='MCP_MASK')
    ho=call("draw_polyline",target=t,vertices=[[104,104],[106,104],[106,106],[104,106]],closed=True,layer='MCP_MASK')
    mask=dict(boundary=bn['handle'],holes=[ho['handle']])
    masked_grid=call("grid_earthwork",**mesh,cell_size=3,design_height=15,**mask)
    volumes(masked_grid,63,63,60)
    second=source("epoch2.sjw")
    second_on_map=call("build_tin",target=t,**second)
    comp=call("compare_epochs",target=t,first_handles=tin['handles'],second_handles=second_on_map['handles'])
    volumes(comp,245,45,100)
    call("compare_epochs",fail="完整覆盖",target=t,first_handles=tin['handles'],second_handles=second_on_map['handles'],boundary=[[99,100],[105,100],[105,106]])
    return dict(ordinary=linear,earthwork=v,spot_heights=spots,clipped_grid=masked_grid,epoch_summary=comp),29

def labels():
    items=[]
    for x,z in [(150.,10.),(160.,11.),(170.,12.)]:
        obj=call('draw_polyline',target=t,vertices=[[x,0.,z],[x,50.,z]],layer='DGX')
        items.append(obj['handle'])
    preview=call('label_contours',target=t,handles=items,preview=True)
    assert preview['labels']==3 and status()['entities']==3
    result=call('label_contours',target=t,handles=items)
    read=entity(result["label_handles"])
    ref=json.loads((base/'native-label.json').read_text(encoding='utf8'))
    one=read[0]
    assert one["TextString"]==ref["text"] and one['StyleName']==ref['style']
    assert one['TextAlignmentPoint']==ref['center'] and one['Alignment']==ref['alignment']
    assert [v[1] for v in one['south_xdata']]==ref['xdata'][1]
    near(one['Rotation'],ref['rotation'])
    near(one['Height'],ref['height'])
    return dict(annotations=read,comparison="CASS GCZJ"),6

def smoothing():
    src=source("hills.dat")
    lines=call("generate_contours",target=t,interval=1,**src)
    ids=lines["handles"]
    args=dict(target=t,handles=ids,tolerance=.4)
    pre=call('smooth_contours',**args,preview=True)
    assert status()['entities']==len(ids)
    fitted=call('smooth_contours',**args)
    assert fitted['fitted']==pre['fitted'] and fitted['fitted']>=10
    read=entity(fitted['handles'])
    assert all(o['FitType']==3 and o['kind']=='AcDb2dPolyline' and o["layer"]=="MCP_DGX_FIT" for o in read)
    labels=call("label_contours",target=t,handles=fitted['handles'])
    print(' existing labels',labels["labels"],labels["skipped"],flush=True)
    assert labels['labels']==labels['linked_origins']==fitted['fitted'] and not labels['skipped']
    return dict(fitted=fitted,labels=labels),len(ids)+len(read)+labels['labels']

def hill():
    src=source("hills.dat")
    co=dict(target=t,interval=.5,base=0.,index_every=5,smooth=True,tolerance=.4,auto_label=True,
            text_height=1.2,spacing=60.,label_offset=1.1,**src)
    pre=call("generate_contours",**co,preview=True)
    assert pre['lines']>=25 and not pre["handles"] and status()['entities']==0
    res=call("generate_contours",**co)
    print(' hill',res['lines'],res['smoothing'],res['annotation'],flush=True)
    assert pre['smoothing']==res['smoothing'] and pre['annotation']==res['annotation']
    assert len(res["label_handles"])>=40 and res['smoothing']['fitted']>20
    curves=entity(res["handles"])
    txt=entity(res["label_handles"])
    assert all(v['kind']=='AcDb2dPolyline' and v['FitType']==3 and v['south_xdata'][1][1] in ('201101','201102') for v in curves)
    assert all(v['kind']=='AcDbText' and v['south_xdata'][1][1]=='201200' and abs(float(v["TextString"])-v['TextAlignmentPoint'][2])<2e-6 for v in txt)
    assert len([r for r in curves if r['Closed']])==res['closed_lines']
    return dict(curves=res),len(curves)+len(txt)

def grid():
    src=source('slope.sjw')
    ref=json.loads((base/'fgwtf.json').read_text(encoding='utf8'))
    dest=reports/"方格网法"
    g=call('grid_earthwork',target=t,**src,design_height=15,grid_origin=ref['grid_origin'],cell_size=5,draw=True,report_dir=str(dest))
    assert g["drawn"]>20 and g["cells"]==9 and Path(g["report"]).is_file()
    volumes(g,125,125,100)
    with (dest/'cells.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    amounts=[f"{tag}={float(c[key]):.2f}" for c in rows for tag,key in (("T","填方(m³)"),("W","挖方(m³)")) if float(c[key])>.00001]
    assert amounts==ref['cells']
    call('grid_earthwork',fail='覆盖',target=t,**src,design_height=15,cell_size=5,draw=True,report_dir=str(dest))
    assert g["drawn"]==status()['entities']
    return dict(summary=g,matched=amounts),g['drawn']

def epochs():
    first,second=source('slope.sjw'),source('epoch2.sjw')
    args=dict(target=t,first_path=first["path"],first_sha256=first["sha256"],second_path=second["path"],second_sha256=second["sha256"])
    dest=reports/"两期土方"
    e=call('compare_epochs',**args,draw=True,report_dir=str(dest))
    volumes(e,245,45,100)
    assert Path(e["report"]).is_file()
    with (dest/'overlay.csv').open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    near(sum(float(r['挖方(m³)']) for r in rows),245.)
    near(sum(float(r['填方(m³)']) for r in rows),45.)
    g=call('grid_earthwork',target=t,**first,design_path=second["path"],design_sha256=second["sha256"],cell_size=3.,angle_deg=27.)
    volumes(g,245,45,100)
    return dict(summary=e,rotated_grid=g),e['drawn']

def field():
    first,second=source('before.dat'),source('after.dat')
    args=dict(target=t,first_path=first["path"],first_sha256=first["sha256"],second_path=second["path"],second_sha256=second["sha256"])
    e=call('compare_epochs',**args,draw=True,report_dir=str(reports/"起伏地形两期对比"))
    volumes(e,3477.22211408,8736.65131092,9600)
    assert e["drawn"]>1000
    return dict(summary=e),e['drawn']

def fieldgrid():
    first=source("before.dat")
    g=call('grid_earthwork',target=t,**first,design_height=20.,cell_size=10.,draw=True,report_dir=str(reports/"起伏地形方格网"))
    volumes(g,5392.26434956,5314.64801622,9600)
    assert g["cells"]==96
    return dict(summary=g),g['drawn']

cases={"basic":(basic,None),"chain":(chain,None),"labels":(labels,None),"smoothing":(smoothing,None),"hill":(hill,'02-样条等高线与注记.dwg'),
       "grid":(grid,'03-方格网法.dwg'),"epochs":(epochs,'04-两期土方对比.dwg'),
       "fieldgrid":(fieldgrid,'05-起伏地形方格网.dwg'),"field":(field,'06-起伏地形两期对比.dwg')}

try:
    ask("initialize",dict(clientInfo=dict(name="cass11_qa",version="2.0"),capabilities={"experimentalApi":True}))
    ask("initialized",{},True)
    tid=ask("thread/start",dict(cwd=str(base),ephemeral=True))["thread"]["id"]
    for _ in range(40):
        data=ask('mcpServerStatus/list',dict(threadId=tid,serverName='cass11'))['data']
        if data and data[0].get("tools"):break
        time.sleep(.4)
    assert data and len(data[0]['tools'])==26 and data[0]['runtimeStatus']=='connected'
    tools=sorted(data[0]["tools"])
    print("Codex",data[0]['runtimeStatus'],len(tools),"tools",flush=True)
    a=com.GetActiveObject('AutoCAD.Application.24')
    assert win32process.GetWindowThreadProcessId(a.HWND)[1]==pid
    start=a.ActiveDocument
    assert not start.FullName and not start.GetVariable("DBMOD") and start.ModelSpace.Count==0
    for tag in which:
        assert a.GetAcadState().IsQuiescent and a.ActiveDocument.HWND==start.HWND and not start.GetVariable('DBMOD')
        test,file=cases[tag]
        if file:assert not (sheets/file).exists()
        log=[]
        d=a.Documents.Add(str(template))
        time.sleep(.65)
        t=cad.key(a,d)
        print('BEGIN',tag,t,flush=True)
        assert view()==t and d.ModelSpace.Count==0 and not d.FullName
        assert status()['entities']==0
        result,expected_count=test()
        assert status()['entities']==expected_count and view()==t and d.ModelSpace.Count==expected_count
        # Only our new test tab is saved as a unique artifact or discarded.
        if file:
            f=sheets/file
            assert not f.exists()
            d.Regen(0)
            lo=d.GetVariable("EXTMIN")
            hi=d.GetVariable("EXTMAX")
            if hi[0]>lo[0] and hi[1]>lo[1]:
                vp=d.ActiveViewport
                aspect=vp.Width/vp.Height
                nheight=max(hi[1]-lo[1],(hi[0]-lo[0])/aspect)*1.13
                vp.Center=cad.vec([(x+y)*.5 for x,y in zip(lo[:2],hi[:2])])
                vp.Height=nheight
                vp.Width=nheight*aspect
                d.ActiveViewport=vp
            time.sleep(.45)
            assert a.GetAcadState().IsQuiescent and view()==t, (view(),t)
            d.SaveAs(str(f))
            assert d.FullName.lower()==str(f).lower()
        assert a.ActiveDocument.HWND==d.HWND and d.ModelSpace.Count==expected_count
        d.Close(False)
        time.sleep(.7)
        if file:result['readback']=verify_saved(f,expected_count)
        assert a.ActiveDocument.HWND==start.HWND and start.ModelSpace.Count==0
        entry=dict(time=datetime.now().astimezone().isoformat(),connection="codex.exe app-server / mcpServer/tool/call",test=tag,tools=tools,
                   events=log,model_entities=expected_count,results=result)
        (evidence/(tag+'.json')).write_text(json.dumps(entry,ensure_ascii=False,indent=2),encoding='utf-8')
        print('PASS',tag,flush=True)
finally:
    proc.stdin.close()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.terminate()

