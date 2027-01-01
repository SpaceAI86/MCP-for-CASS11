"""Verify the configured server via the installed Codex app-server. No model call."""
import sys, json, queue, threading, subprocess, shutil, itertools, time
from pathlib import Path
base=Path(__file__).resolve().parent
proc=subprocess.Popen([shutil.which("codex.exe"),"app-server"],stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
q=queue.Queue()
def consume():
    for line in proc.stdout:
        try:q.put(json.loads(line))
        except ValueError:pass
    q.put(None)
threading.Thread(target=consume,daemon=True).start()
seq=itertools.count(1)
def ask(method,params,notify=False):
    msg=dict(method=method,params=params)
    if not notify: msg["id"]=next(seq)
    proc.stdin.write((json.dumps(msg,ensure_ascii=False)+"\n").encode())
    proc.stdin.flush()
    if notify:return
    while True:
        r=q.get(timeout=40)
        if r is None:raise RuntimeError("Codex exited")
        if "method" in r and "id" in r:print("unexpected request",r["method"])
        if r.get("id")==msg['id']:
            if 'error' in r:raise RuntimeError(str(r['error'])[:500])
            return r['result']

def call(name,expect_error=False,**kw):
    print("testing",name,flush=True)
    r=ask('mcpServer/tool/call',dict(threadId=tid,server='cass11',tool=name,arguments=kw))
    if bool(r.get("isError")) != expect_error:raise RuntimeError(str(r)[:650])
    if expect_error:
        print(name,'expected refusal',str(r['content'])[:160])
        return r['content']
    v=r.get("structuredContent") or json.loads(r["content"][0]["text"])
    print(name,str(v)[:450])
    return v

try:
    ask("initialize",dict(clientInfo=dict(name="cass11_check",version="1.0"),capabilities={"experimentalApi":True}))
    ask("initialized",{},True)
    tid=ask("thread/start",dict(cwd=str(base),ephemeral=True))["thread"]["id"]
    for i in range(25):
        data=ask("mcpServerStatus/list",dict(serverName="cass11",threadId=tid))['data']
        if data and data[0].get('tools'):break
        time.sleep(.5)
    print("Codex MCP",[(it['name'],it.get('runtimeStatus'),list(it['tools']),it.get('toolsError')) for it in data])
    assert data and len(data[0]['tools'])>=9
    s=call("status")
    t=s["target"]
    assert len(sys.argv)==2 and t==sys.argv[1] and s['entities']==0 and not s['dbmod'] and s['cass_loaded']
    ref=json.loads((base/'native-reference.json').read_text(encoding='utf8'))
    f=str(base/'slope.dat')
    dat=call("inspect_dat",path=f)
    src=dict(path=f,sha256=dat['sha256'])
    assert "sha256" in str(call('plot_cass_heights',True,target=t,path=f,sha256='bad'))
    pre=call('build_tin',target=t,preview=True,**src)
    assert pre['triangles']==4 and pre['area_m2']==100 and not pre['handles']
    assert call('status')['entities']==0
    blocks=call('plot_cass_heights',target=t,**src)
    b=call('entities',target=t,handles=blocks['handles'])['items']
    assert len(b)==5
    for ob,orig in zip(b,[r for r in ref if r['layer']=='GCD'],strict=True):
        assert ob['Name'].lower()==orig['name'].lower() and ob['layer']=='GCD'
        assert ob['InsertionPoint']==orig['xyz'] and ob['attributes']['height']==f"{orig['xyz'][2]:.2f}"
        assert ob['south_xdata']==list(map(list,zip(*orig['data']))) and ob['scale']==0.5
    mesh=call('build_tin',target=t,handles=blocks['handles'])
    faces=call('entities',target=t,handles=mesh['handles'])['items']
    def face(cs):
        return tuple(sorted(tuple(cs[i:i+3]) for i in (0,3,6)))
    assert all(ob['kind']=='AcDb3dPolyline' and ob['Closed'] and ob['layer']=='SJW' for ob in faces)
    assert sorted(face(ob['Coordinates']) for ob in faces)==sorted(face(o['xyz']) for o in ref if o['layer']=='SJW')
    live_source=dict(target=t,handles=mesh['handles'])
    result=call('generate_contours',interval=1,**live_source)
    lines=call('entities',target=t,handles=result['handles'])['items']
    assert result['lines']==10 and result['index_lines']==2 and result['length_m']==100
    for ob,orig in zip(lines,[r for r in ref if r['layer']=='DGX'],strict=True):
        assert ob['Elevation']==orig['z'] and ob['layer']=='DGX' and ob['Closed']==orig['closed']
        assert ob['south_xdata']==list(map(list,zip(*orig['data'])))
        xy=ob['Coordinates']
        assert xy==orig['xyz'] or list(zip(xy[::2],xy[1::2]))==list(zip(orig['xyz'][::2],orig['xyz'][1::2]))[::-1]
    v=call('earthwork',design_height=15,**live_source)
    assert v['area_m2']==100 and v['cut_m3']==v['fill_m3']==125
    h=call('earthwork',design_height=15,boundary=[[101,101],[109,101],[109,109],[101,109]],holes=[[[104,104],[106,104],[106,106],[104,106]]],**live_source)
    assert h['area_m2']==60 and h['cut_m3']==h['fill_m3']==63
    plane=call('earthwork',design_height=10,slope_e=1,origin=[100,100],**src)
    assert plane['cut_m3']==plane['fill_m3']==0 and plane['level_area_m2']==100
    assert '完整覆盖' in str(call('earthwork',True,design_height=15,boundary=[[99,100],[105,100],[105,105]],**live_source))
    assert call('status')['entities']==19
    report=dict(tools=sorted(data[0]['tools']),native_reference='native-reference.json',match='5 GCD + 4 SJW + 10 DGX',blocks=b,tin=faces,contours=lines,earthwork=v,clipped=h,plane=plane)
    (base/"terrain-result.json").write_text(json.dumps(report,ensure_ascii=False,indent=2),encoding='utf8')
    print("TERRAIN PASS")

finally:
    proc.stdin.close()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.terminate()

