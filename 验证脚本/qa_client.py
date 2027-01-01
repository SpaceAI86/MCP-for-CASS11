import json,queue,shutil,time,subprocess,itertools,threading,atexit,os
from pathlib import Path
base=Path(__file__).parent
log=[]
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
    deadline=time.monotonic()+940
    while time.monotonic()<deadline:
        response=stream.get(timeout=940)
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

def finish():
    if proc.poll() is None:
        proc.stdin.close()
        try:proc.wait(timeout=8)
        except subprocess.TimeoutExpired:proc.terminate()
atexit.register(finish)
ask("initialize",dict(clientInfo=dict(name="cass11_tin_acceptance",version="3.0"),capabilities={"experimentalApi":True}))
ask("initialized",{},True)
tid=ask("thread/start",dict(cwd=str(base),ephemeral=True))["thread"]["id"]
for _ in range(48):
    data=ask("mcpServerStatus/list",dict(threadId=tid,serverName="cass11"))["data"]
    if data and data[0].get("tools"):break
    time.sleep(.4)
if not data or len(data[0].get("tools",{}))!=26 or data[0].get("runtimeStatus")!="connected":
    raise RuntimeError('未连到 26 个工具的新服务。')
tools=sorted(data[0]['tools'])
print("Connected 26 tools",flush=True)
def write_log(f,**extra):
    Path(f).write_text(json.dumps(dict(tools=tools,events=log,**extra),ensure_ascii=False,indent=2),encoding='utf-8')
