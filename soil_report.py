"""Local, standalone engineering evidence. No outbound requests or file overwrites."""
from pathlib import Path
import csv
from datetime import datetime
import html
import json
import math
import os
import re
import tempfile
import plans

def directory(name):
    p=Path(name)
    if not p.is_absolute() or not re.fullmatch(r'[a-zA-Z]:',p.drive) or not p.parent.is_dir() or p.exists():
        raise ValueError("report_dir 须为本地已有父目录下尚不存在的新文件夹绝对路径，拒绝覆盖。")
    return p

def _csv(path,head,rows):
    with open(path,"x",encoding="utf-8-sig",newline="") as f:
        writer=csv.writer(f)
        writer.writerow(head)
        for row in rows:writer.writerow([f"{v:.10f}".rstrip('0').rstrip('.') if isinstance(v,float) else v for v in row])

def _f(x):return f"{x:,.2f}" if abs(x)>=.005 else "0.00"

def svg(result):
    meta=result['summary']
    xmin,ymin,xmax,ymax=result['mask'].bounds
    w=xmax-xmin
    h=ymax-ymin
    scale=min(900/w,500/h)
    x0=(1020-w*scale)/2
    y0=(610-h*scale)/2
    def pos(x,y):return (x0+(x-xmin)*scale,y0+(ymax-y)*scale)
    def path(coords):
        return "M"+"L".join("%.3f %.3f"%pos(*xy) for xy in coords)
    def tag(x,y,t,color,size=14):
        text=html.escape(t)
        return f'<text x="{x:.2f}" y="{y:.2f}" text-anchor="middle" dominant-baseline="central" font-size="{size}" fill="{color}">{text}</text>'
    chunks=['<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1020 610" role="img" aria-label="挖填方分区图" font-family="Segoe UI,Microsoft YaHei,sans-serif">']
    colors=dict(cut='#f5c0a3',fill='#94c9eb')
    for key,col in colors.items():
        paths=[path(v)+'Z' for k,v in result['patches'] if k==key]
        for offset in range(0,len(paths),1500):
            chunks.append('<path d="'+''.join(paths[offset:offset+1500])+'" fill="'+col+'" stroke="'+col+'" stroke-width=".4"/>')
    for seq in result.get('grid_lines',[]):
        chunks.append(f'<path d="{path(seq)}" stroke="#597586" stroke-opacity=".58" stroke-width="1" fill="none"/>')
    for seq in plans.outlines(result['mask']):
        chunks.append(f'<path d="{path(seq)}" stroke="#274454" stroke-width="1.75" fill="none"/>')
    for seq in result['zero_lines']:
        chunks.append(f'<path d="{path(seq)}" stroke="#147052" stroke-width="2.4" stroke-dasharray="8 3" fill="none"/>')
    if 'cells' in result:
        for c in result["cells"]:
            if c['area_m2']*scale**2<5300:continue
            x,y=pos(*c["center"])
            rows=[]
            if c['cut_m3']>.004:rows.append(("挖 "+_f(c['cut_m3']),'#7b3217'))
            if c['fill_m3']>.004:rows.append(("填 "+_f(c['fill_m3']),'#164b72'))
            for i,(t,col) in enumerate(rows):
                chunks.append(tag(x,y+(2*i+1-len(rows))*10,t,col,15))
    chunks.append('<path d="M978 49L985 77L978 72L971 77Z" fill="#203e4a"/>')
    chunks.append(tag(978,34,'N','#1a3844',15))
    length=10**math.floor(math.log10(150/scale))
    for multiple in (5,2):
        if length*multiple*scale<=150:
            length*=multiple
            break
    x=length*scale
    chunks.append(f'<path d="M42 573v7h{x:.3f}v-7" stroke="#274454" stroke-width="2" fill="none"/>')
    chunks.append(tag(42+x/2,562,f"{length:g} m",'#25414b',14))
    chunks.append(tag(886,580,"投影面积  "+_f(meta['area_m2'])+" m²","#44606b",14))
    return ''.join(chunks)+'</svg>'

CSS="""*{box-sizing:border-box}body{background:#f0f4f5;color:#193948;font-family:"Segoe UI","Microsoft YaHei",sans-serif;margin:0;line-height:1.65;font-variant-numeric:tabular-nums}main{max-width:1060px;margin:30px auto;background:white;padding:40px 50px;border-top:6px solid #123f4e}header,nav,.legend,.metrics{display:flex;gap:18px;align-items:center;flex-wrap:wrap}header{justify-content:space-between;color:#49707a;font-size:13px;letter-spacing:.03em}h1{font-size:30px;line-height:1.25;letter-spacing:.02em;margin:26px 0 6px}h2{font-size:19px;margin:30px 0 12px;border-bottom:1px solid #d2e0e4;padding-bottom:8px}p{margin:6px 0 14px;color:#4c6671}.metrics{padding:17px 0;border-bottom:1px solid #d2e0e4}.metrics div{flex:1;min-width:130px}b{display:block;font-size:28px;font-weight:600}small{font-size:13px}i{height:11px;width:11px;display:inline-block;margin-right:6px}svg{display:block;width:100%;margin:8px 0}a{color:#006956;text-decoration:underline;text-underline-offset:3px}nav{padding:10px 0;font-size:14px}table{border-collapse:collapse;width:100%;font-size:14px}td,th{padding:9px;text-align:right;white-space:nowrap;border-bottom:1px solid #deeaed}th{background:#eef4f5}td:first-child,th:first-child{text-align:left}.wide{overflow-x:auto}footer{font-size:12px;color:#4c6671;overflow-wrap:anywhere;margin-top:24px}figure{margin:12px 0;break-inside:avoid}tr{break-inside:avoid}.legend{font-size:14px}code{overflow-wrap:anywhere} @media(max-width:640px){main{margin:0;padding:18px}h1{font-size:24px}b{font-size:24px}}@media print{body{background:white}main{margin:0;padding:0;border:none}nav{display:none}svg{max-height:42vh}h2{break-after:avoid}.wide{overflow:visible}table{font-size:11px}td,th{padding:4px}}"""
def document(result,labels,links):
    m=result['summary']
    grid='cells' in result
    title="方格网土方计算" if grid else "两期地形土方对比"
    metrics=[("挖方","#a3431e",m['cut_m3'],"m³"),("填方","#115988",m['fill_m3'],"m³"),("净挖方","#123f4e",m['net_cut_minus_fill_m3'],"m³"),("计量面积","#123f4e",m['area_m2'],"m²")]
    boxes=''.join(f'<div><small>{k} · {u}</small><b style="color:{color}">{_f(v)}</b></div>' for k,color,v,u in metrics)
    links=''.join(f'<a href="{url}">{caption}</a>' for url,caption in links)
    legend='<div class="legend"><span><i style="background:#f5c0a3"></i>挖方</span><span><i style="background:#94c9eb"></i>填方</span><span><i style="background:#147052"></i>挖填分界</span><span>北向上 · 平面坐标单位为米</span></div>'
    detail=""
    if grid:
        intro=f"格宽 {m['cell_size_m']:g} m，格网逆时针旋转 {m['angle_deg']:g}°。共 {m['cells']} 格，其中完整 {m['full_cells']} 格，裁切 {m['clipped_cells']} 格。"
        design=(f"基准高程 {m['design_height']:g} m，东向坡度 {m['slope_e']:.3%}，北向坡度 {m['slope_n']:.3%}。"
                if m['design_height'] is not None else "第二张三角网为设计面。")
        origin=("基点 "+str(m["design_origin"])+"。" if m["design_origin"] is not None else "")
        intro+=design+origin+"格网原点 "+str(m["grid_origin"])+"。"
        method="完整方格用四角高差平均值核对净方。以四角均值为中心分片，沿零高差线分出挖方和填方。残格按实际裁切多边形顶点插值、分三角形积分。图中小格的数值请查阅明细。"
        rows=''.join(f"<tr><td>{c['row']} / {c['col']}</td>"+"".join(f"<td>{_f(c[k])}</td>" for k in ('area_m2','cut_m3','fill_m3','net_cut_minus_fill_m3'))+"</tr>" for c in result["cells"][:60])
        detail=f'<h2>逐格明细{"（前 60 格）" if m["cells"]>60 else ""}</h2><div class="wide"><table><tr><th>行 / 列</th><th>面积 m²</th><th>挖 m³</th><th>填 m³</th><th>净挖 m³</th></tr>{rows}</table></div>'
    else:
        intro="一期高程减去二期高程。地面降低记为挖方，升高记为填方。"
        method=f"两期三角网求交，共得到 {m['overlay_pieces']} 个交叠区域，分成 {m['subtriangles']} 个三角形。线性插值高差后分别积分，并用各区域重心的高差核对净体积。"
    domains=""
    if "overlap_m2" in m:
        domains=f"<p>两地形共同覆盖 {_f(m['overlap_m2'])} m²。仅首期或现状覆盖 {_f(m['first_only_m2'])} m²，仅次期或设计覆盖 {_f(m['second_only_m2'])} m²。单侧范围均未参与外推。</p>"
    src=''.join(f'<p>{html.escape(str(key))}　{html.escape(str(value))}</p>' for key,value in labels.items())
    return f"""<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">
<title>{title} | CASS11 MCP</title><style>{CSS}</style><main>
<header><strong>CASS11 MCP　/　土方计算书</strong><time>{datetime.now().astimezone():%Y-%m-%d %H:%M %z}</time></header>
<h1>{title}</h1><p>{intro}</p><div class="metrics">{boxes}</div>
<figure>{svg(result)}{legend}</figure><p>净挖方为挖方减填方，负值表示净填方。数值按原始精度汇总后显示到小数点后两位。</p>
<nav>{links}</nav>{domains}<h2>计算范围与校核</h2>
<p>挖方面积 {_f(m['cut_area_m2'])} m²，填方面积 {_f(m['fill_area_m2'])} m²，零高差面积 {_f(m['level_area_m2'])} m²。</p>
<p>{method} 净体积复核差 {abs(m['net_check_error_m3']):.3g} m³。</p>
{detail}<footer>{src}<p>计算依据给定的米制坐标和高程，未附加压实、松胀、表土或放坡调整。使用前请核对测量基准、设计面及边界。图面仅用于核对，精确数据见同目录明细。</p></footer></main></html>"""

def export(folder,result,labels):
    dest=directory(folder)
    temp=Path(tempfile.mkdtemp(prefix=".cass11-",dir=dest.parent))
    links=[]
    try:
        totals=['area_m2','cut_m3','fill_m3','net_cut_minus_fill_m3','cut_area_m2','fill_area_m2','level_area_m2']
        heading=['面积(m²)','挖方(m³)','填方(m³)','净挖方(m³)','挖方面积(m²)','填方面积(m²)','零高差面积(m²)']
        if "cells" in result:
            _csv(temp/"cells.csv",['行','列','完整格','标注东','标注北',*heading,'节点序号'],
                 ([r['row'],r['col'],int(r['full']),*r['center'],*(r[k] for k in totals),' '.join(map(str,r['nodes']))] for r in result['cells']))
            _csv(temp/"nodes.csv",['序号','东(m)','北(m)','原高程(m)','设计(m)','原减设计(m)'],
                 ([i,*v,v[2]-v[3]] for i,v in enumerate(result['nodes'],1)))
            _csv(temp/"totals.csv",['类型','编号',*heading],
                 ([name,r[k],*(r[x] for x in totals)] for name,k,label in (('行','row','row_totals'),('列','col','column_totals')) for r in result[label]))
            links.extend([('cells.csv','各格明细'),('nodes.csv','节点高程'),('totals.csv','行列统计')])
        else:
            _csv(temp/"overlay.csv",['一期片号','二期片号',*(f"{k}{n}(m)" for n in (1,2,3) for k in ('东','北','一期高程','二期高程')),*heading],
                 ([r['first_id'],r['second_id'],*(v for p in r['vertices'] for v in p),*(r[k] for k in totals)] for r in result['details']))
            links.append(('overlay.csv','叠加分片明细'))
        _csv(temp/"zero.csv",['线号','点序','东(m)','北(m)'],([k,i,*p] for k,line in enumerate(result['zero_lines'],1) for i,p in enumerate(line,1)))
        meta=dict(summary=result["summary"],sources=labels,boundary=result['mask'].__geo_interface__)
        (temp/"summary.json").write_text(json.dumps(meta,ensure_ascii=False,indent=2,allow_nan=False),encoding='utf-8')
        links.extend([('zero.csv','挖填分界坐标'),('summary.json','计算参数')])
        (temp/"index.html").write_text(document(result,labels,links),encoding='utf-8')
        temp.rename(dest)
    except Exception:
        for f in temp.iterdir():
            if f.is_file():f.unlink()
        temp.rmdir()
        raise
    return str(dest/"index.html")

