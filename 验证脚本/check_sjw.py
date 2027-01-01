"""End-to-end offline acceptance. Uses only the included test drawing and a brand-new directory."""
import sys,hashlib,json
from pathlib import Path
from qa_client import call,write_log
if not __debug__:raise SystemExit("请不要以 -O 模式运行自检。")
base=Path(__file__).resolve().parent.parent
if len(sys.argv)!=2:raise SystemExit("用法：check_sjw.py 新的本机绝对路径")
output=Path(sys.argv[1])
if not output.is_absolute() or output.exists():raise SystemExit("请指定还不存在的本机绝对路径作为复测目录。")
output.mkdir()
orig=base/'gc200-seed.dwg'
src=base/'slope.sjw'
dst=output/'样例-读出文件.dwg'
net=output/'样例-写入文件.sjw'
def hashfile(p):return hashlib.sha256(p.read_bytes()).hexdigest()
before=hashfile(orig)
site=call("inspect_drawing_tin",drawing_path=str(orig))
info=call("inspect_sjw",path=str(src))
assert site["drawing_sha256"]==before and site["triangles"]==0
assert info["triangles"]==4 and info["vertices"]==5
params=dict(path=str(src),sha256=info["sha256"],drawing_path=str(orig),
            drawing_sha256=before,output_dwg=str(dst),label="1号地",label_height=.65)
pre=call("read_sjw",**params,preview=True)
assert pre["preview"] and not dst.exists()
actual=call("read_sjw",**params)
assert actual["verified"] and actual["drawn"]==4 and actual["saved"]
assert actual["label_handle"] and actual["model_after"]==site['model_entities']+5
assert not actual['source_changed'] and hashfile(orig)==before
call("read_sjw",**params,fail="覆盖")
copy=dict(drawing_path=str(dst),drawing_sha256=hashfile(dst))
opened=call('inspect_drawing_tin',**copy)
assert opened['triangles']==4 and opened['mesh_count']==1
mesh=opened["groups"][0]["mesh_id"]
comparison=call("verify_sjw",path=str(src),sha256=info["sha256"],**copy,mesh_id=mesh)
assert comparison["verified"] and comparison["max_coordinate_error_m"]==0
out=call('write_sjw',**copy,output_path=str(net),mesh_id=mesh)
assert out['verified'] and net.read_bytes()==src.read_bytes()
call('write_sjw',**copy,output_path=str(net),fail="覆盖")
merged=output/'合并.dwg'
call("read_sjw",**dict(params,**copy,output_dwg=str(merged)),fail="重复")
assert not merged.exists()
write_log(output/'复测记录.json',passed=True,triangles=4,vertices=5,model_before=site['model_entities'],
    model_after=actual['model_after'],geometric_error_m=comparison["max_coordinate_error_m"],
    source_preserved=hashfile(orig)==before,identical_bytes=src.read_bytes()==net.read_bytes())
print("三角网复测通过，原网 4 片，反读 4 片，网文件字节一致。")
print("复测目录",output)

