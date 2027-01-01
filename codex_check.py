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
        if r.get("id")==msg['id']:
            if 'error' in r:raise RuntimeError(str(r['error'])[:500])
            return r['result']

def call(name,expect_error=False,**kw):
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
    assert s["cass_loaded"]
    if len(sys.argv)>1:
        assert t==sys.argv[1] and s["entities"]==0 and not s["dbmod"] and not s["read_only"]
    ls=call("layers",target=t,limit=4)
    assert ls["layers"]
    assert call("lookup_code",keyword="3270")["Feature.txt"]
    xy=call("survey_coordinate",target=t,point=[456.125,123.25,8.5])
    assert "123.250" in xy["cass_output"] and "456.125" in xy["cass_output"] and "8.500" in xy["cass_output"]
    da=call("distance_azimuth",target=t,first=[100,100,0],second=[103,104,0])
    assert "5.000" in da['cass_output']
    f=str(base/"example.dat")
    dat=call("inspect_dat",path=f)
    assert dat["count"]==3
    if len(sys.argv)>1:
        assert '不匹配' in str(call("draw_polyline",expect_error=True,target=t+"-invalid",vertices=[[0,0],[1,1]]))
        check=call("status")
        assert check['target']==t and check['entities']==0
        pts=call("plot_dat",target=t,path=f,sha256=dat["sha256"],label_height=.15)
        assert pts["points"]==3 and pts["labels"]==3
        poly=call("draw_polyline",target=t,vertices=[[100,100],[103,100],[103,104]],closed=True)
        assert abs(poly['length']-12)<1e-6 and abs(poly['area']-6)<1e-6
        objects=call("entities",target=t,handles=pts['point_handles']+[poly['handle']])["items"]
        assert [r['Coordinates'] for r in objects[:3]]==[x["enh"] for x in dat['sample']]
        assert objects[3]["Closed"] and objects[3]["layer"]=="MCP_LINE"
        items=call('entities',target=t)["items"]
        assert len(items)==7 and [i['TextString'] for i in items if 'TextString' in i]==["P1","P2","P3"]
        (base/"test-result.json").write_text(json.dumps(dict(target=t,tools=list(data[0]['tools']),coordinate=xy,distance=da,points=pts,polygon=poly,readback=items),ensure_ascii=False,indent=2),encoding="utf-8")
    print("PASS")
finally:
    proc.stdin.close()
    try:proc.wait(timeout=5)
    except subprocess.TimeoutExpired:proc.terminate()

