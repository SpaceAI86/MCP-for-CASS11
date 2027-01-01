"""DWG snapshot workflow using the local, licensed AutoCAD 2021 Core Console.

All CAD commands are constant. User files are never executed, opened for editing,
or submitted to AutoCAD as scripts. Only a temporary DWG copy is touched.
"""
import hashlib
import math
import os
import re
from pathlib import Path
import shutil
import subprocess
import tempfile
from contextlib import contextmanager
import winreg
import tin_io as io

def engine():
    paths=[]
    env=os.environ.get('CASS11_CORE_CONSOLE')
    if env:paths.append(Path(env))
    try:
        with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE,r"SOFTWARE\Autodesk\AutoCAD\R24.0",0,
                            winreg.KEY_READ|winreg.KEY_WOW64_64KEY) as key:
            for i in range(winreg.QueryInfoKey(key)[0]):
                try:
                    with winreg.OpenKey(key,winreg.EnumKey(key,i)) as k:
                        paths.append(Path(winreg.QueryValueEx(k,"AcadLocation")[0])/'accoreconsole.exe')
                except OSError:pass
    except OSError:pass
    paths.extend([Path(r'E:\CAD2021\AutoCAD 2021\accoreconsole.exe'),
                  Path(os.environ.get("ProgramFiles","C:/Program Files"))/'Autodesk/AutoCAD 2021/accoreconsole.exe'])
    return next((p for p in paths if p.is_absolute() and p.name.casefold()=='accoreconsole.exe' and p.is_file()),None)

def file_hash(p):
    with p.open("rb") as f:return hashlib.file_digest(f,"sha256").hexdigest()

@contextmanager
def snapshot(path,digest=""):
    p=io.local(path,'.dwg')
    if p.stat().st_size>1024*1024*1024:raise ValueError("工作副本支持 1 GiB 以内的本机 DWG。")
    with tempfile.TemporaryDirectory(prefix='cass11-tin-') as name:
        td=Path(name)
        dwg=td/'site.dwg'
        before=p.stat()
        try:
            with p.open("rb") as src,dwg.open("xb") as dst:
                if not re.fullmatch(b"AC10[0-9]{2}",src.read(6)):raise ValueError("文件头不是有效 DWG。")
                src.seek(0)
                shutil.copyfileobj(src,dst,1024*1024)
        except PermissionError as exc:raise ValueError("源图当前不可读。请先另存一份可读的 DWG。") from exc
        sha=file_hash(dwg)
        after=p.stat()
        if (before.st_size!=after.st_size or before.st_mtime_ns!=after.st_mtime_ns or
              sha!=file_hash(p) or (digest and sha!=digest)):
            raise ValueError("源图在检查后有变化，请重新 inspect_drawing_tin。")
        yield td,dict(drawing_path=str(p),drawing_sha256=sha,
                source_is_open=any(p.with_suffix(ext).exists() for ext in ('.dwl','.dwl2')),
                scope="DWG 磁盘快照，不含尚未保存的编辑。")

_START=r'''(setq base (getvar "DWGPREFIX"))
(defun ts (code data) (cdr (assoc code data)))
(defun ts-real (v / radix hi remn out part iter)
 (setq radix 67108864.0 hi (fix (/ v radix)) remn (- v (* hi radix)))
 (setq part (fix remn) out (strcat "B" (itoa hi) "~" (itoa part)) remn (- remn part) iter 0)
 (while (and (/= remn 0.0) (< iter 42))
  (setq remn (* remn radix) part (fix remn) remn (- remn part))
  (setq out (strcat out "~" (itoa part)) iter (1+ iter)))
 (if (/= remn 0.0) (exit))
 out)
(defun ts-xy (pt) (strcat (ts-real (car pt)) " " (ts-real (cadr pt)) " " (ts-real (if (caddr pt) (caddr pt) 0.0))))
(defun ts-name (key / r) (if (setq r (tblsearch "LAYER" key)) (strcat (itoa (ts 70 r)) " " (itoa (ts 62 r))) "ABSENT"))
(defun ts-tag (r / app) (if (setq app (cadr (assoc -3 r))) (if (ts 1000 (cdr app)) (ts 1000 (cdr app)) "-") "-"))
(defun ts-count (/ sel) (if (setq sel (ssget "_X" '((410 . "Model")))) (sslength sel) 0))
'''
_SCAN=r'''(defun ts-one (en out / r ty h flag next vr points closed val line tag)
 (setq r (entget en '("MCP_SJW")) ty (ts 0 r) h (ts 5 r) tag (ts-tag r))
 (cond
  ((= ty "POLYLINE")
   (setq flag (ts 70 r))
   (if (= (logand flag 126) 8)
    (progn
     (setq next (entnext en) points nil)
     (while (and next (setq vr (entget next)) (= (ts 0 vr) "VERTEX") (< (length points) 5))
      (setq points (cons (ts 10 vr) points) next (entnext next)))
     (setq points (reverse points) closed (logand flag 1)))
    (setq ty "INVALID")))
  ((= ty "3DFACE") (setq points (list (ts 10 r) (ts 11 r) (ts 12 r) (ts 13 r)) closed 1))
  ((= ty "LWPOLYLINE") (setq ty "INVALID"))
  (T (setq ty "OTHER")))
 (if points
  (progn
   (setq line (strcat ty " " h " " (itoa closed) " " tag))
   (foreach pt points (setq line (strcat line " " (ts-xy pt))))
   (write-line line out))
  (write-line (strcat ty " " h) out)))
(defun ts-scan (/ out sel idx r k)
 (setq out (open (strcat base "scan.txt") "w"))
 (write-line (strcat "COUNT " (itoa (ts-count))) out)
 (write-line (strcat "LAYER " (ts-name "SJW")) out)
 (write-line (strcat "ANNOTATION " (ts-name "MCP_SJW_LABEL")) out)
 (write-line (strcat "VIEW " (ts-xy (getvar "VIEWCTR")) " " (ts-real (getvar "VIEWSIZE")) " " (itoa (getvar "TILEMODE"))) out)
 (setq sel (ssget "_X" '((8 . "SJW") (410 . "Model"))) idx 0)
 (if sel (repeat (sslength sel) (ts-one (ssname sel (float idx)) out) (setq idx (1+ idx))))
 (setq sel (ssget "_X" '((0 . "TEXT") (8 . "MCP_SJW_LABEL") (410 . "Model"))) idx 0)
 (if sel
  (repeat (sslength sel)
   (setq r (entget (ssname sel (float idx)) '("MCP_SJW")) idx (1+ idx))
   (write-line (strcat "LABEL " (ts 5 r) " " (ts-tag r) " " (ts-xy (ts 11 r)) " " (ts-real (ts 40 r)) " " (ts 1 r)) out)))
 (write-line "DONE" out)
 (close out))
(ts-scan)
'''
_END="_.QUIT\n_Y\n"
def run(td,body,*,write=False):
    exe=engine()
    if not exe:raise RuntimeError("未找到 2021 版 accoreconsole.exe，无法进行 DWG 副本处理。可在 CASS11 打开副本使用 target。")
    scr=td/'fixed.scr'
    program=_START+body+_END
    if max(map(len,program.splitlines()))>248:raise ValueError("内部 CAD 脚本行过长。")
    scr.write_text(program,encoding='ascii')
    options=[str(exe),'/i',str(td/'site.dwg'),'/s',str(scr),'/l','zh-CN',
             '/isolate','CASS11-'+td.name[-8:],str(td/'prefs')]
    if not write:options.append('/readonly')
    try:
        proc=subprocess.run(options,cwd=td,stdin=subprocess.DEVNULL,stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                            timeout=220,creationflags=subprocess.CREATE_NO_WINDOW)
    except subprocess.TimeoutExpired as exc:
        raise RuntimeError("AutoCAD 核心控制台超时。没有改动源图，请确认本机授权或改用在线模式。") from exc
    log=proc.stdout.decode('utf-16-le',errors='replace').replace('\x00','')
    if proc.returncode or '错误:' in log or '错误：' in log or '; error:' in log.lower():
        errors=[line.strip()[:160] for line in log.splitlines() if any(k in line.casefold() for k in ('错误','error:','fatal'))]
        raise RuntimeError(f"AutoCAD 核心控制台执行失败，退出码 {proc.returncode}。"+' '.join(errors[-2:]))
    return log

def state(data):
    if data==['ABSENT']:return None
    flags,color=map(int,data)
    return dict(on=color>0,frozen=bool(flags&1),locked=bool(flags&4),color=abs(color))

def _real(txt):
    # RTOS on a fractional part can introduce one or two ULPs near zero.
    # Each signed base-2**26 limb fits an AutoLISP integer. Power-of-two
    # shifts are exact for the original binary64 value, with no rounding
    # to a surveying precision or dependency on LUPREC/DIMZIN.
    if txt.startswith("B"):
        limbs=[int(x) for x in txt[1:].split("~")]
        if not 2<=len(limbs)<=44 or any(abs(v)>=67108864 for v in limbs):
            raise ValueError("图面坐标数据不完整。")
        rem=0.0
        for part in reversed(limbs[1:]):
            rem=part+rem/67108864.
        return limbs[0]*67108864.+rem
    a,sep,b=txt.partition('~')
    return float(a)+float(b) if sep else float(a)

def scan(td):
    out=td/'scan.txt'
    if out.exists():out.unlink()
    log=run(td,_SCAN)
    if not out.is_file():
        raise RuntimeError("未能完成 DWG 扫描。请确认图形可以在 AutoCAD 2021 打开。")
    b=out.read_bytes()
    try:s=b.decode("utf-8-sig")
    except UnicodeError:s=b.decode("gb18030",errors='replace')
    result=dict(rows=[],invalid=[],ignored=0,labels=[])
    lines=[l for l in s.splitlines() if l]
    if not lines or lines[-1]!="DONE":raise RuntimeError("CAD 图面记录不完整，未使用部分结果。")
    for line in lines:
        k,*items=line.split()
        if k=="COUNT":result["model_entities"]=int(items[0])
        elif k=="LAYER":result['layer_state']=state(items)
        elif k=="ANNOTATION":result["label_layer_state"]=state(items)
        elif k=="VIEW":result['view']=dict(center=list(map(_real,items[:2])),height=_real(items[3]),model=int(items[4])==1)
        elif k=="OTHER":result["ignored"]+=1
        elif k=="INVALID":result["invalid"].append(items[0])
        elif k=="LABEL":
            text=re.sub(r'\\U\+([0-9A-Fa-f]{4})',lambda m:chr(int(m[1],16)),line.split(" ",7)[-1])
            result['labels'].append(dict(handle=items[0],tag=items[1],center=list(map(_real,items[2:4])),
                                         height=_real(items[5]),text=text))
        elif k in ('POLYLINE','3DFACE'):
            h,closed,tag,*numbers=items
            try:
                coords=list(map(_real,numbers))
                tri=io.unpack([coords[i:i+3] for i in range(0,len(coords),3)],int(closed),k)
                result['rows'].append(io.entry(h,tri,tag))
            except ValueError:result['invalid'].append(h)
        elif k!='DONE':raise RuntimeError("图面诊断返回了未识别的记录。")
    result['rows'].sort(key=lambda e:int(e['handle'],16))
    if 'model_entities' not in result:raise RuntimeError("模型空间计数不完整。")
    return result


_WRITE=r'''(defun ts-layer (name colour)
 (if (not (tblsearch "LAYER" name))
  (if (not (entmake (list '(0 . "LAYER") '(100 . "AcDbSymbolTableRecord") '(100 . "AcDbLayerTableRecord")
    (cons 2 name) '(70 . 0) (cons 62 colour) '(6 . "Continuous")))) (exit))))
(defun ts-point (f) (list (atof (read-line f)) (atof (read-line f)) (atof (read-line f))))
(defun ts-font (/ st found)
 (setq st (tblnext "STYLE" T))
 (while (and st (not found))
  (if (and (= (logand (ts 70 st) 17) 0) (ts 3 st) (= (strcase (ts 3 st)) "SIMHEI.TTF") (> (strlen (ts 2 st)) 0))
   (setq found (ts 2 st)))
  (setq st (tblnext "STYLE")))
 (if (and (not found) (findfile "simhei.ttf"))
  (progn
   (if (not (tblsearch "STYLE" "MCP_SJW_CN"))
    (entmake '((0 . "STYLE") (100 . "AcDbSymbolTableRecord") (100 . "AcDbTextStyleTableRecord") (2 . "MCP_SJW_CN") (70 . 0) (40 . 0.0) (41 . 1.0) (50 . 0.0) (71 . 0) (42 . 1.0) (3 . "simhei.ttf") (4 . ""))))
   (if (tblsearch "STYLE" "MCP_SJW_CN") (setq found "MCP_SJW_CN"))))
 (cond (found found) ((tblsearch "STYLE" "HZ") "HZ") ((tblsearch "STYLE" "STANDARD") "STANDARD") (T (getvar "TEXTSTYLE"))))
(defun ts-mark (f tag / h txt pt font)
 (ts-layer "MCP_SJW_LABEL" 7)
 (setq h (atof (read-line f)) txt (read-line f) pt (ts-point f))
 (setq font (ts-font))
 (if (not (entmake (list '(0 . "TEXT") '(8 . "MCP_SJW_LABEL") '(62 . 7) (cons 7 font)
   (cons 10 pt) (cons 11 pt) (cons 1 txt) (cons 40 h) '(50 . 0.0) '(72 . 4) '(73 . 0) tag))) (exit)))
(defun ts-tri (f tag)
 (if (not (entmake (list '(0 . "POLYLINE") '(8 . "SJW") '(66 . 1) '(10 0.0 0.0 0.0) '(70 . 9) tag))) (exit))
 (repeat 3
  (if (not (entmake (list '(0 . "VERTEX") '(8 . "SJW") (cons 10 (ts-point f)) '(70 . 32)))) (exit)))
 (if (not (entmake '((0 . "SEQEND") (8 . "SJW")))) (exit)))
(defun ts-put (/ f tag total zoom pmin pmax record)
 (setq f (open (strcat base "input.txt") "r") total (atoi (read-line f)))
 (regapp "MCP_SJW")
 (setq tag (list -3 (list "MCP_SJW" (cons 1000 (read-line f)))))
 (ts-layer "SJW" 1)
 (repeat total (ts-tri f tag))
 (if (= (read-line f) "1") (ts-mark f tag))
 (setq zoom (read-line f))
 (if (= zoom "1")
  (progn
   (setq pmin (ts-point f) pmax (ts-point f))
   (if (= (getvar "TILEMODE") 0) (setvar "TILEMODE" 1))
   (if (= (getvar "WORLDUCS") 0) (command "_.UCS" "_World"))
   (if (or (not (equal (getvar "VIEWDIR") '(0.0 0.0 1.0) 0.0000001)) (> (abs (getvar "VIEWTWIST")) 0.0000001)) (command "_.PLAN" "_World"))
   (command "_.ZOOM" "_Window" "_non" pmin "_non" pmax)))
 (if (/= "DONE" (read-line f)) (exit))
 (close f)
 (setq record (open (strcat base "complete.txt") "w"))
 (write-line (itoa (ts-count)) record)
 (close record))
(ts-put)
_.QSAVE
'''

def apply(td,tris,stats,label,zoom):
    tag=stats["geometry_sha256"][:16]
    with (td/'input.txt').open("w",encoding="ascii") as f:
        f.write(f"{len(tris)}\n{tag}\n")
        for tri in tris:
            for pt in tri:
                f.write(''.join(io.num(n)+'\n' for n in pt))
        if label:
            text=''.join(c if ord(c)<128 else '\\U+%04X'%ord(c) for c in label["text"])
            f.write("1\n"+io.num(label['height'])+"\n"+text+"\n")
            f.write(''.join(io.num(n)+'\n' for n in label["center"])+'0\n')
        else:f.write("0\n")
        if zoom:
            x,y,u,v=io.padded(stats['bounds'])
            f.write("1\n"+''.join(io.num(n)+'\n' for n in [x,y,0.,u,v,0.]))
        else:f.write('0\n')
        f.write('DONE\n')
    log=run(td,_WRITE,write=True)
    done=td/'complete.txt'
    if not done.is_file():raise RuntimeError("CAD 未完整绘制三角网，未发布副本。")
    return int(done.read_text(encoding="ascii").strip())


def inspect(path,digest=''):
    with snapshot(path,digest) as (td,meta):
        data=scan(td)
        return data,dict(**meta,view=data["view"],mode="dwg_snapshot")

def put(path,digest,output,tris,stats,label,zoom,preview,allow_overlap):
    dst=io.local(output,'.dwg',new=True) if output or not preview else None
    if not preview and not digest:
        raise ValueError("写图副本前先用 inspect_drawing_tin 核对 DWG，传入 drawing_sha256。")
    with snapshot(path,digest) as (td,meta):
        before=scan(td)
        io.conflicts(before,tris,label,allow_overlap)
        bound=before['model_entities']
        answer=dict(**meta,mode="dwg_copy",model_before=bound,output_dwg=None,source_changed=False,
                    saved=False,drawn=0,preview=preview,zoomed=False)
        if preview:return answer
        count=apply(td,tris,stats,label,zoom)
        expected=bound+len(tris)+int(label is not None)
        if count!=expected:raise RuntimeError("绘图后数量不一致，未发布 DWG。")
        after=scan(td)
        if after['model_entities']!=expected:
            raise RuntimeError("重开图纸后数量不一致，未发布 DWG。")
        old={x['handle']:x['tri'] for x in before['rows']}
        existing={r['handle']:r['tri'] for r in after['rows'] if r['handle'] in old}
        if existing!=old or after['invalid']!=before['invalid']:
            raise RuntimeError("既有网片发生变化，未发布 DWG。")
        added=[r for r in after['rows'] if r['handle'] not in old]
        tag=stats['geometry_sha256'][:16]
        if any(r['tag']!=tag for r in added):
            raise RuntimeError("网片标识未通过回读，未发布 DWG。")
        check=io.compare_geometry(tris,[x['tri'] for x in added])
        if label:
            old_labels={ob['handle'] for ob in before['labels']}
            labels=[ob for ob in after['labels'] if ob['handle'] not in old_labels and ob['tag']==tag]
            if (len(labels)!=1 or labels[0]['text']!=label['text'] or math.dist(labels[0]["center"],label["center"])>1e-7
                or abs(labels[0]["height"]-label["height"])>1e-7):
                raise RuntimeError("中心标注校核失败，未发布 DWG。")
            answer['label_handle']=labels[0]['handle']
        if zoom:
            view=after['view']
            x,y,u,v=stats['bounds']
            mid=((x+u)/2,(y+v)/2)
            if (not view['model'] or math.dist(view['center'],mid)>max(.001,max(u-x,v-y)*1.e-5)
                    or view['height']+1e-6 < v-y):
                raise RuntimeError("视图未完整定位网区，未发布 DWG。可指定 zoom=false 保持原视图。")
            answer['zoomed']=True
        if file_hash(Path(path))!=meta['drawing_sha256']:
            raise RuntimeError("处理期间原图有更新，请重新检查并重试。")
        tmp=td/'site.dwg'
        result_hash=file_hash(tmp)
        result=dict(**check,model_after=expected,drawn=len(added),mesh_id=io.group_id(added),
                    output_dwg=str(dst),output_sha256=result_hash,saved=True,view=after["view"],
                    handles_sample=[r["handle"] for r in added[:8]],existing_triangles=len(old))
        with tempfile.TemporaryDirectory(dir=str(dst.parent),prefix='.cass-dwg-') as tmpdir:
            candidate=Path(tmpdir)/'verified.dwg'
            shutil.copyfile(tmp,candidate)
            if file_hash(candidate)!=result_hash:raise RuntimeError("副本校验不一致。")
            io.publish(candidate,dst)
        answer.update(result)
        return answer

