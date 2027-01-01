"""New synthetic CASS-scale precision & throughput check. Only touches a seed copy."""
from pathlib import Path
import time,hashlib,json,sys,math
from qa_client import call,write_log
here=Path(__file__).resolve().parent
src=here.parent
if len(sys.argv)!=2 or not __debug__:raise SystemExit("需要一个新的结果目录和非优化测试模式。")
output=Path(sys.argv[1])
if not output.is_absolute() or output.exists():raise SystemExit("结果目录须为新的本机绝对路径。")
output.mkdir()
seed=src/'gc200-seed.dwg'
path=output/'80×60格-负高程.SJW'
dwg=output/'展网 80×60.dwg'
export=output/'回读.sjw'
def file_hash(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def coord(i,j):
 return (521345.123+3.25*i,4100572.045+3.25*j,round(25*math.sin(i/18.0)*math.cos(j/11.0)-2.50,3))
def put(f,pts):f.write(''.join(f'{val:.3f}\r\n' for pt in pts for val in pt).encode('ascii'))
with path.open('xb') as f:
 for i in range(80):
  for j in range(60):
   a,b,c,d=coord(i,j),coord(i+1,j),coord(i+1,j+1),coord(i,j+1)
   if (i+j)%2:put(f,(a,b,c));put(f,(a,c,d))
   else:put(f,(a,b,d));put(f,(b,c,d))
 f.write(b'nil\r\n')
before=file_hash(seed)
ck=file_hash(path)
site=call('inspect_drawing_tin',drawing_path=str(seed))
assert site['drawing_sha256']==before
data=call('inspect_sjw',path=str(path))
assert data['sha256']==ck and data['triangles']==9600 and data['vertices']==4941
assert abs(data['area_m2']-50700)<1.e-6
pair=dict(path=str(path),sha256=ck)
done=call('read_sjw',**pair,drawing_path=str(seed),drawing_sha256=before,output_dwg=str(dwg),label='试验区 03',zoom=True)
assert done['drawn']==9600 and done['verified'] and done['max_coordinate_error_m']==0 and done['zoomed']
source=dict(drawing_path=str(dwg),drawing_sha256=done['output_sha256'])
inspect=call('inspect_drawing_tin',**source)
assert inspect['triangles']==9600 and inspect['mesh_count']==1 and inspect['groups'][0]['valid']
v=call('verify_sjw',**pair,**source)
assert v['verified'] and v['max_coordinate_error_m']==0
ex=call('write_sjw',output_path=str(export),**source)
assert ex['verified'] and ex['sha256']==ck==file_hash(path) and export.read_bytes()==path.read_bytes()
assert file_hash(seed)==before
write_log(output/'大网复测记录.json',passed=True,triangles=9600,vertices=4941,area_m2=data['area_m2'],min_z=data['min_height'],max_z=data['max_height'],byte_exact=True,max_coordinate_error_m=v['max_coordinate_error_m'],seed_unchanged=True)
print("大网复测通过，9,600 片，4,941 个顶点，网文件字节一致。",output,flush=True)

