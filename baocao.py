"""
Báo cáo trực quan:
  - baocao.html : 1 file duy nhất (ảnh nhúng sẵn), có lọc/sắp xếp, bản đồ, biểu đồ, yêu thích — gửi Zalo/mail xem được ngay
  - baocao.pdf  : trang tổng quan + biểu đồ + Top gợi ý + bảng tổng hợp + chi tiết; mọi link bấm được
"""
import base64
import html
import io
import os
import json
import statistics
from datetime import datetime
from pathlib import Path

import fblink


def fmt(v):
    return f"{int(v):,}".replace(",", ".")


# ---------------------------------------------------------------- ẢNH THU NHỎ
def thumb_bytes(path, px=360, q=66):
    try:
        from PIL import Image
        im = Image.open(path).convert("RGB")
        im.thumbnail((px, px))
        buf = io.BytesIO()
        im.save(buf, "JPEG", quality=q, optimize=True)
        return buf.getvalue(), im.size
    except Exception:
        return None, None


def thumb_uris(r, run_dir, n=3):
    out = []
    for rel in r.get("anh", [])[:n]:
        b, _ = thumb_bytes(Path(run_dir) / rel)
        if b:
            out.append("data:image/jpeg;base64," + base64.b64encode(b).decode())
    return out


def meta_lines(meta):
    lines = [f"Xuất lúc {datetime.now().strftime('%d/%m/%Y %H:%M')}"]
    if meta.get("areas"):
        lines.append("Khu vực: " + ", ".join(meta["areas"]))
    if meta.get("pmin") is not None and meta.get("pmax") is not None:
        lines.append(f"Khoảng giá lọc: {fmt(meta['pmin'])} – {fmt(meta['pmax'])} đ")
    if meta.get("keywords"):
        lines.append("Từ khóa: " + ", ".join(meta["keywords"]))
    if meta.get("sources"):
        lines.append("Nguồn: " + meta["sources"])
    if meta.get("max_bai"):
        tot = meta.get("tong_tim_duoc")
        lines.append(f"Báo cáo hiển thị tối đa {meta['max_bai']} tin (đã lọc trùng, xếp theo điểm gợi ý)"
                     + (f"; tìm được {tot} tin duy nhất" if tot else ""))
    if meta.get("ghi_chu"):
        lines.append(str(meta["ghi_chu"]))
    return lines


# ---------------------------------------------------------------- HTML 1 FILE
HTML = r"""<!doctype html>
<html lang="vi"><head><meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Báo cáo tìm nhà trọ</title>
<link rel="stylesheet" href="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.css">
<style>
:root{--bg:#f4f5f7;--card:#fff;--ink:#1c1e21;--mut:#65676b;--pri:#1f6feb;--ok:#188038;--bad:#d93025;--warn:#b45f06;--line:#e4e6eb}
@media (prefers-color-scheme:dark){:root{--bg:#18191a;--card:#242526;--ink:#e4e6eb;--mut:#b0b3b8;--line:#3a3b3c}}
*{box-sizing:border-box}body{margin:0;font-family:Segoe UI,Arial,sans-serif;background:var(--bg);color:var(--ink)}
header{background:linear-gradient(135deg,#1f6feb,#5b8def);color:#fff;padding:20px 24px}
header h1{margin:0 0 6px;font-size:23px}header .m{font-size:13px;opacity:.95;line-height:1.6}
.wrap{max-width:1500px;margin:0 auto;padding:16px 20px}
.tiles{display:grid;grid-template-columns:repeat(auto-fit,minmax(130px,1fr));gap:10px;margin-bottom:14px}
.tile{background:var(--card);border-radius:10px;padding:12px 14px;box-shadow:0 1px 3px rgba(0,0,0,.1)}
.tile b{display:block;font-size:20px;color:var(--pri)}.tile span{font-size:12px;color:var(--mut)}
.charts{display:grid;grid-template-columns:repeat(auto-fit,minmax(300px,1fr));gap:12px;margin-bottom:14px}
.ch{background:var(--card);border-radius:10px;padding:12px 14px;box-shadow:0 1px 3px rgba(0,0,0,.1)}
.ch h3{margin:0 0 8px;font-size:14px}.ch svg{width:100%;height:auto;display:block}
.bar{display:flex;align-items:center;gap:8px;margin:3px 0;font-size:12px}
.bar .l{width:38%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bar .t{flex:1;background:var(--line);border-radius:4px;height:14px;overflow:hidden}
.bar .t i{display:block;height:100%;background:var(--pri)}.bar .v{width:28px;text-align:right;color:var(--mut)}
.tb{background:var(--card);border-radius:10px;padding:10px 12px;margin-bottom:12px;box-shadow:0 1px 3px rgba(0,0,0,.1);display:flex;flex-wrap:wrap;gap:8px;align-items:center}
.tb input[type=text],.tb input[type=number],.tb select{padding:7px 9px;border:1px solid var(--line);border-radius:6px;font-size:13px;background:var(--card);color:var(--ink)}
.tb input[type=number]{width:96px}.tb label{font-size:13px;display:flex;gap:4px;align-items:center}
.tb button{padding:7px 12px;border:0;border-radius:6px;background:var(--pri);color:#fff;cursor:pointer;font-size:13px}
.tb .cnt{margin-left:auto;color:var(--mut);font-size:13px}
.main{display:grid;grid-template-columns:minmax(0,1fr) 420px;gap:14px;align-items:start}
.main.nomap{grid-template-columns:1fr}.main.nomap #mapw{display:none}
#mapw{position:sticky;top:10px;height:calc(100vh - 20px);background:var(--card);border-radius:10px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.1)}
#map{height:100%}.mapnote{padding:18px;font-size:13px;color:var(--mut)}
.leg{position:absolute;z-index:500;left:8px;bottom:8px;background:rgba(255,255,255,.92);color:#222;padding:5px 9px;border-radius:6px;font-size:11px}
.leg i{display:inline-block;width:70px;height:8px;border-radius:4px;background:linear-gradient(90deg,#188038,#f9ab00,#d93025);vertical-align:middle;margin:0 4px}
.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(310px,1fr));gap:12px}
.card{background:var(--card);border-radius:10px;overflow:hidden;box-shadow:0 1px 3px rgba(0,0,0,.1);display:flex;flex-direction:column;border:2px solid transparent}
.card.sel{border-color:var(--pri)}
.th{display:grid;grid-template-columns:repeat(auto-fit,minmax(80px,1fr));gap:2px;background:#eee}
.th img{width:100%;height:105px;object-fit:cover;cursor:zoom-in;display:block}.th.one img{height:200px}
.noimg{height:44px;display:flex;align-items:center;justify-content:center;background:var(--line);color:var(--mut);font-size:12px}
.body{padding:11px 13px;display:flex;flex-direction:column;gap:6px;flex:1}
.top{display:flex;align-items:center;gap:8px}.price{font-size:19px;font-weight:700;color:var(--bad)}
.score{margin-left:auto;font-weight:700;font-size:13px;padding:2px 8px;border-radius:12px;color:#fff;background:#8a8d91}
.score.hi{background:var(--ok)}.score.mid{background:#f29900}
.star{border:0;background:none;font-size:20px;cursor:pointer;color:#f29900;padding:0 2px}
.chips,.tags{display:flex;flex-wrap:wrap;gap:4px}
.chip{font-size:11px;padding:2px 8px;border-radius:10px;background:var(--line);color:var(--ink)}
.chip.src{background:#e7f0ff;color:#1f6feb}.chip.km{background:#e6f4ea;color:var(--ok)}.chip.new{background:#fff3e0;color:var(--warn)}
.tag{font-size:11px;padding:1px 7px;border-radius:9px;border:1px solid var(--ok);color:var(--ok)}
.area{font-size:12px;color:var(--ok);font-weight:600}.addr{font-size:14px;font-weight:600}
.util{font-size:12px;color:var(--mut)}.warn{font-size:12px;color:var(--warn);background:#fff3e0;border-radius:6px;padding:4px 7px}
.txt{font-size:13px;line-height:1.45;max-height:5.8em;overflow:hidden;cursor:pointer}.txt.open{max-height:none}
.phone a{color:var(--ok);font-weight:600;text-decoration:none}
.links{margin-top:auto;font-size:13px;display:flex;flex-wrap:wrap;gap:10px}.links a,.links button{color:var(--pri);background:none;border:0;padding:0;cursor:pointer;font-size:13px;text-decoration:none}
.other{font-size:12px;color:var(--mut)}.other a{color:var(--mut)}
table{width:100%;border-collapse:collapse;background:var(--card);border-radius:10px;overflow:hidden;font-size:13px}
th,td{padding:7px 9px;border-bottom:1px solid var(--line);text-align:left;vertical-align:top}th{background:var(--line);position:sticky;top:0}
tr.sel td{background:rgba(31,111,235,.12)}
#lb{display:none;position:fixed;inset:0;background:rgba(0,0,0,.88);z-index:9999;align-items:center;justify-content:center;cursor:zoom-out}#lb img{max-width:94vw;max-height:94vh}
@media (max-width:980px){.main{grid-template-columns:1fr}#mapw{position:relative;height:320px;top:0;order:-1}}
@media print{.tb,#mapw,.star,.charts{display:none!important}.main{display:block}.card{break-inside:avoid}.grid{display:block}.card{margin-bottom:8px}}
</style></head><body>
<header><h1>Báo cáo tìm nhà trọ</h1><div class="m" id="meta"></div></header>
<div class="wrap">
<div class="tiles" id="tiles"></div>
<div class="charts"><div class="ch"><h3>Phân bố giá</h3><div id="c1"></div></div>
<div class="ch"><h3>Số tin theo đường / khu vực</h3><div id="c2"></div></div>
<div class="ch"><h3>Nguồn &amp; loại phòng</h3><div id="c3"></div></div></div>
<div class="tb">
 <input type="text" id="q" placeholder="Tìm địa chỉ, đường, SĐT, nội dung...">
 <select id="khu"></select><select id="nguon"></select><select id="loai"></select>
 <input type="number" id="pmin" placeholder="Giá từ" step="100000"><input type="number" id="pmax" placeholder="Giá đến" step="100000">
 <select id="sort"><option value="diem">Điểm gợi ý</option><option value="asc">Giá tăng dần</option><option value="desc">Giá giảm dần</option><option value="km">Gần nhất</option><option value="moi">Mới nhất</option></select>
 <label><input type="checkbox" id="oi"> Có ảnh</label><label><input type="checkbox" id="op"> Có SĐT</label>
 <label><input type="checkbox" id="ok"> Khép kín</label><label><input type="checkbox" id="od"> Điều hòa</label>
 <label><input type="checkbox" id="hw"> Ẩn tin có cảnh báo</label><label><input type="checkbox" id="of"> ★ Yêu thích</label>
 <select id="view"><option value="cards">Dạng thẻ</option><option value="table">Dạng bảng</option></select>
 <button id="copyfav">Sao chép danh sách ★</button><span class="cnt" id="cnt"></span>
</div>
<div class="main" id="main"><div id="list"></div>
<div id="mapw"><div id="map"></div><div class="leg">rẻ<i></i>đắt</div></div></div>
</div><div id="lb"><img alt=""></div>
<script src="https://cdnjs.cloudflare.com/ajax/libs/leaflet/1.9.4/leaflet.js"></script>
<script>
const DATA=__DATA__;
const D=DATA.items,ST=DATA.stats,META=DATA.meta;
const $=id=>document.getElementById(id);
const fmt=n=>String(Math.round(n)).replace(/\B(?=(\d{3})+(?!\d))/g,'.');
const esc=s=>String(s==null?'':s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl=u=>{const s=String(u||'').trim();try{const x=new URL(s);return(x.protocol==='http:'||x.protocol==='https:')?x.href:''}catch(e){return ''}};
const safeImg=u=>{const s=String(u||'').trim();return /^data:image\/(jpeg|png|webp);base64,[A-Za-z0-9+/=]+$/.test(s)?s:safeUrl(s)};
let fav={};try{fav=JSON.parse(localStorage.getItem('timtro_fav')||'{}')}catch(e){}
const saveFav=()=>{try{localStorage.setItem('timtro_fav',JSON.stringify(fav))}catch(e){}};
const key=d=>d.link||('id'+d.id);
const LBL={post:'Mở bài gốc',comment:'Mở đúng bình luận',post_of_comment:'Mở bài chứa bình luận',photo:'Mở ảnh của bài',web:'Mở tin gốc'};
const lkLabel=d=>LBL[d.link_kind]||'Mở tin gốc';
$('meta').innerHTML=META.lines.map(esc).join('<br>');
// ---- tiles
const tiles=[[ST.n,'Tin sau khi gộp trùng'],[ST.n_trung,'Tin trùng đã gộp'],[ST.co_sdt,'Có SĐT'],[ST.co_anh,'Có ảnh']];
if(ST.med)tiles.push([fmt(ST.min),'Giá thấp nhất'],[fmt(ST.med),'Giá trung vị'],[fmt(ST.max),'Giá cao nhất']);
$('tiles').innerHTML=tiles.map(t=>`<div class="tile"><b>${t[0]}</b><span>${t[1]}</span></div>`).join('');
// ---- charts
function bars(rows,color){const mx=Math.max(1,...rows.map(r=>r[1]));return rows.map(r=>`<div class="bar"><span class="l" title="${esc(r[0])}">${esc(r[0])}</span><span class="t"><i style="width:${r[1]/mx*100}%;${color?'background:'+color:''}"></i></span><span class="v">${r[1]}</span></div>`).join('')}
$('c1').innerHTML=bars((ST.hist||[]).map(h=>[(h[0]/1e6).toFixed(1).replace('.',',')+'–'+(h[1]/1e6).toFixed(1).replace('.',',')+' tr',h[2]]),'#d93025');
$('c2').innerHTML=bars(ST.khu||[],'#188038');
$('c3').innerHTML=bars(ST.nguon||[])+'<hr style="border:0;border-top:1px solid var(--line)">'+bars(ST.loai||[],'#f29900');
// ---- filters
function opts(id,first,vals){$(id).innerHTML=`<option value="">${first}</option>`+vals.map(v=>`<option>${esc(v)}</option>`).join('')}
opts('khu','Mọi đường/khu vực',[...new Set(D.map(d=>d.noi||'Chưa rõ'))]);
opts('nguon','Mọi nguồn',[...new Set(D.map(d=>d.nguon))]);
opts('loai','Mọi loại phòng',[...new Set(D.map(d=>d.loai_phong))]);
const hasTag=(d,t)=>(d.tien_ich||[]).indexOf(t)>=0;
function visible(){
  const q=$('q').value.trim().toLowerCase(),kh=$('khu').value,ng=$('nguon').value,lo=$('loai').value;
  const a=+$('pmin').value||0,b=+$('pmax').value||1e12;
  let r=D.filter(d=>(!q||d.search.indexOf(q)>=0)&&(!kh||((d.noi||'Chưa rõ')===kh))&&(!ng||d.nguon===ng)&&(!lo||d.loai_phong===lo)
   &&d.gia_so>=a&&d.gia_so<=b&&(!$('oi').checked||d.imgs.length)&&(!$('op').checked||d.sdt)&&(!$('ok').checked||hasTag(d,'Khép kín'))
   &&(!$('od').checked||hasTag(d,'Điều hòa'))&&(!$('hw').checked||!d.canh_bao.length)&&(!$('of').checked||fav[key(d)]));
  const s=$('sort').value;
  r.sort((x,y)=>s==='asc'?x.gia_so-y.gia_so:s==='desc'?y.gia_so-x.gia_so:s==='km'?((x.km==null?99:x.km)-(y.km==null?99:y.km)):s==='moi'?((x.age==null?999:x.age)-(y.age==null?999:y.age)):y.diem-x.diem);
  return r;
}
function card(d){
  const imgs=(d.imgs||[]).map(safeImg).filter(Boolean);
  const th=imgs.length?`<div class="th${imgs.length==1?' one':''}">${imgs.map(u=>`<img loading="lazy" src="${esc(u)}" alt="">`).join('')}</div>`:'<div class="noimg">Không có ảnh</div>';
  const sc=d.diem>=75?'hi':d.diem>=55?'mid':'';
  const chips=[`<span class="chip src">${esc(d.nguon_hien)}</span>`,`<span class="chip">${esc(d.loai_phong)}</span>`];
  if(d.m2)chips.push(`<span class="chip">${esc(d.m2)} m²</span>`);
  if(d.gia_m2)chips.push(`<span class="chip">${esc(fmt(d.gia_m2))} đ/m²</span>`);
  if(d.so_sanh_trung_vi){const sv=d.so_sanh_trung_vi;chips.push(`<span class="chip">${sv.chenh_pct>0?'+':''}${esc(sv.chenh_pct)}% so trung vị ${esc(sv.scope)} (${esc(sv.n_mau)} mẫu)</span>`)}
  if(d.km!=null)chips.push(`<span class="chip km">~${esc(d.km)} km đường chim bay</span>`);
  if(d.tuoi)chips.push(`<span class="chip new">${esc(d.tuoi)}</span>`);
  if(d.so_nguon>1)chips.push(`<span class="chip">đăng ${esc(d.so_nguon)} nơi</span>`);
  const util=['dien','nuoc','net','dich_vu','coc'].filter(k=>d[k]).map(k=>({dien:'Điện',nuoc:'Nước',net:'Mạng',dich_vu:'DV',coc:''}[k]+(k==='coc'?'':' ')+d[k])).join(' · ');
  const est=d.chi_phi_uoc_tinh?`<div class="util">Tổng ước tính: <b>${esc(fmt(d.chi_phi_uoc_tinh.tong))} đ/tháng</b> (${esc(d.chi_phi_uoc_tinh.chi_tiet)})</div>`:'';
  const gt=d.giai_thich_diem||{},gtHtml=((gt.cao&&gt.cao.length)?`<div class="util" style="color:var(--ok)">↑ Vì sao cao: ${esc(gt.cao.join(' · '))}</div>`:'')+((gt.thap&&gt.thap.length)?`<div class="util" style="color:var(--mut)">↓ Vì sao thấp: ${esc(gt.thap.join(' · '))}</div>`:'');
  const ph=(d.sdt||'').split(',').filter(x=>x.trim()).map(p=>{const digits=p.replace(/[^\d+]/g,'');return digits?`<a href="tel:${esc(digits)}">${esc(p.trim())}</a>`:esc(p.trim())}).join(', ');
  const oth=(d.links_khac||[]).map(o=>{const u=safeUrl(o.link);return u?`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${esc(o.nguon||'link')}</a>`:''}).filter(Boolean).join(' · ');
  const mainLk=safeUrl(d.link);
  return '<div class="card" data-id="'+esc(d.id)+'">'+th+`<div class="body"><div class="top"><span class="price">${esc(d.gia)} đ</span><span class="score ${sc}" title="${esc(Object.entries(d.diem_ct||{}).map(e=>e[0]+': '+e[1]).join(' · '))}">${esc(d.diem)}</span><button class="star" data-k="${esc(key(d))}" title="Yêu thích">${fav[key(d)]?'★':'☆'}</button></div>`
   +`<div class="chips">${chips.join('')}</div><div class="area">${esc(d.noi||d.khu_vuc)}${d.gan&&d.gan!==d.noi?' · gần '+esc(d.gan):''}</div><div class="addr">${esc(d.dia_chi)||'(chưa rõ địa chỉ)'}</div>`
   +(d.tieu_de?`<div class="addr" style="font-weight:500">${esc(d.tieu_de)}</div>`:'')
   +(util?`<div class="util">${esc(util)}</div>`:'')+est+gtHtml+(d.tien_ich.length?`<div class="tags">${d.tien_ich.map(t=>`<span class="tag">${esc(t)}</span>`).join('')}</div>`:'')
   +(d.uu_diem.length?`<div class="util" style="color:var(--ok)">＋ ${esc(d.uu_diem.join(' · '))}</div>`:'')
   +(d.nhuoc_diem.length?`<div class="util" style="color:var(--warn)">− ${esc(d.nhuoc_diem.join(' · '))}</div>`:'')
   +d.canh_bao.map(w=>`<div class="warn">⚠ ${esc(w)}</div>`).join('')+`<div class="txt">${esc(d.noi_dung)}</div>`+(ph?`<div class="phone">☎ ${ph}</div>`:'')
   +`<div class="links">${mainLk?`<a href="${esc(mainLk)}" target="_blank" rel="noopener noreferrer">▶ ${lkLabel(d)} ↗</a>`:'<span class="other">Chưa lấy được link chính xác'+(d.nhom?' · nhóm: '+esc(d.nhom):'')+'</span>'}${d.lat!=null?'<button class="loc" data-id="'+esc(d.id)+'">📍 Bản đồ</button>':''}</div>`
   +(oth?`<div class="other">Cũng đăng ở: ${oth}</div>`:'')+`</div></div>`;
}
function row(d){const u=safeUrl(d.link);return `<tr data-id="${esc(d.id)}"><td>${esc(d.diem)}</td><td><b>${esc(d.gia)}</b></td><td>${esc(d.m2||'')}</td><td>${esc(d.noi||d.khu_vuc)}${d.km!=null?'<br><small>~'+esc(d.km)+' km</small>':''}</td><td>${esc(d.dia_chi)}</td><td>${esc(d.sdt)}</td><td>${esc(d.nguon_hien)}</td><td>${esc(d.tuoi)}</td><td>${u?`<a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${d.link_kind==='comment'?'Bình luận':'Mở'} ↗</a>`:''}</td></tr>`}
let map=null,layer=null,markers={};
function colorFor(p){const lo=ST.min||0,hi=ST.max||1,t=hi>lo?(p-lo)/(hi-lo):0;const c=t<.5?[24+(249-24)*t*2,128+(171-128)*t*2,56+(0-56)*t*2]:[249+(217-249)*(t-.5)*2,171+(48-171)*(t-.5)*2,0+(37-0)*(t-.5)*2];return 'rgb('+c.map(Math.round).join(',')+')'}
function initMap(){
  const withPos=D.filter(d=>d.lat!=null);
  if(typeof L==='undefined'||(!META.center&&!withPos.length)){$('main').classList.add('nomap');return}
  const c=META.center||[withPos[0].lat,withPos[0].lon];
  map=L.map('map').setView(c,14);
  // OSM chặn yêu cầu không có Referer (vd mở báo cáo từ file://) -> ưu tiên nguồn không cần Referer, tự chuyển nguồn khi lỗi
  const chain=(META.tiles||[]).slice();if(location.protocol==='file:')chain.reverse();
  let ti=0,loaded=0,errs=0,cur=null;
  const useTiles=()=>{if(cur)map.removeLayer(cur);const t=chain[ti];if(!t)return;
    cur=L.tileLayer(t.url,{maxZoom:19,attribution:t.attribution,subdomains:t.subdomains||'abc'}).addTo(map);
    cur.on('tileload',()=>{loaded++});cur.on('tileerror',()=>{errs++;if(!loaded&&errs>=4&&ti<chain.length-1){ti++;errs=0;useTiles()}})};
  useTiles();
  if(META.center){L.marker(META.center).addTo(map).bindPopup('<b>'+esc(META.center_name||'Tâm khu vực')+'</b>');if(META.radius)L.circle(META.center,{radius:META.radius*1000,color:'#1f6feb',fillOpacity:.05}).addTo(map)}
  layer=L.layerGroup().addTo(map);
  if(!withPos.length){const mn=document.createElement('div');mn.className='mapnote';mn.style.cssText='position:absolute;top:40px';mn.textContent='Chưa có tin nào nhận ra được đường/khu cụ thể để vẽ lên bản đồ.';$('mapw').appendChild(mn)}
}
function drawMap(list){
  if(!map)return;layer.clearLayers();markers={};const pts=[];
  list.filter(d=>d.lat!=null).forEach((d,i)=>{
    const j=((d.id*37)%100)/100-.5,k=((d.id*53)%100)/100-.5;const ll=[d.lat+j*0.0016,d.lon+k*0.0016];pts.push(ll);
    const m=L.circleMarker(ll,{radius:9,color:'#fff',weight:2,fillColor:colorFor(d.gia_so),fillOpacity:.95}).addTo(layer);
    const u=safeUrl(d.link);
    m.bindPopup(`<b>${esc(d.gia)} đ</b> · điểm ${esc(d.diem)}<br>${esc(d.dia_chi||d.vi_tri||'')}${u?`<br><a href="${esc(u)}" target="_blank" rel="noopener noreferrer">${lkLabel(d)} ↗</a>`:''}`);
    m.on('click',()=>focusCard(d.id));markers[d.id]=m;
  });
}
function focusCard(id){document.querySelectorAll('.card.sel,tr.sel').forEach(e=>e.classList.remove('sel'));
  const e=document.querySelector(`[data-id="${id}"]`);if(e){e.classList.add('sel');e.scrollIntoView({behavior:'smooth',block:'center'})}}
function render(){
  const r=visible();$('cnt').textContent=r.length+' / '+D.length+' tin';
  $('list').innerHTML=$('view').value==='table'?'<table><thead><tr><th>Điểm</th><th>Giá</th><th>m²</th><th>Khu vực</th><th>Địa chỉ</th><th>SĐT</th><th>Nguồn</th><th>Đăng</th><th>Link</th></tr></thead><tbody>'+r.map(row).join('')+'</tbody></table>':'<div class="grid">'+r.map(card).join('')+'</div>';
  drawMap(r);
}
$('list').addEventListener('click',e=>{
  const t=e.target;
  if(t.matches('.th img')){$('lb').firstElementChild.src=t.src;$('lb').style.display='flex'}
  else if(t.classList.contains('star')){const k=t.dataset.k;if(fav[k])delete fav[k];else fav[k]=1;saveFav();t.textContent=fav[k]?'★':'☆';if($('of').checked)render()}
  else if(t.classList.contains('txt')){t.classList.toggle('open')}
  else if(t.classList.contains('loc')){const d=D.find(x=>x.id==t.dataset.id);if(map&&d&&markers[d.id]){map.setView(markers[d.id].getLatLng(),17);markers[d.id].openPopup()}}
  else{const c=t.closest('.card,tr[data-id]');if(c){document.querySelectorAll('.card.sel,tr.sel').forEach(x=>x.classList.remove('sel'));c.classList.add('sel')}}
});
$('lb').addEventListener('click',()=>{$('lb').style.display='none'});
['q','khu','nguon','loai','pmin','pmax','sort','oi','op','ok','od','hw','of','view'].forEach(id=>$(id).addEventListener('input',render));
$('copyfav').addEventListener('click',()=>{
  const f=D.filter(d=>fav[key(d)]);if(!f.length){alert('Chưa chọn ★ tin nào');return}
  const txt=f.map(d=>`• ${d.gia} đ — ${d.dia_chi||d.khu_vuc}${d.sdt?' — '+d.sdt:''}\n  ${d.link}`).join('\n');
  try{navigator.clipboard.writeText(txt).then(()=>alert('Đã sao chép '+f.length+' tin'))}catch(e){prompt('Sao chép:',txt)}
});
initMap();render();
</script></body></html>
"""


def listing_json(r, run_dir):
    km = r.get("km")
    search = " ".join(str(x) for x in [r.get("dia_chi", ""), r.get("khu_vuc", ""), r.get("gan", ""), r.get("tieu_de", ""),
                                       r.get("sdt", ""), r.get("noi_dung", ""), r.get("gia", ""), r.get("nhom", "")]).lower()
    nguon = r.get("nguon", "Facebook")
    link, link_kind = fblink.resolve(r)
    import netsec
    link = netsec.safe_href(link)
    others = []
    for o in r.get("links_khac", []):
        u = o.get("link", "")
        u = fblink.clean_link(u) if "facebook.com" in u else u
        u = netsec.safe_href(u)
        if u:
            others.append({"nguon": o.get("nguon"), "link": u})
    return {
        "id": r["id"], "nguon": nguon, "nguon_hien": (r.get("nhom") or "Facebook") if nguon == "Facebook" else nguon,
        "loai_phong": r.get("loai_phong", "Phòng trọ"), "gia": r.get("gia", ""), "gia_so": r.get("gia_so", 0),
        "khu_vuc": r.get("khu_vuc", ""), "noi": r.get("noi", ""), "gan": r.get("gan", ""), "km": km, "dia_chi": r.get("dia_chi", ""),
        "tieu_de": r.get("tieu_de", ""), "m2": r.get("m2"), "sdt": r.get("sdt", ""), "link": link, "link_kind": link_kind,
        "links_khac": others, "so_nguon": r.get("so_nguon", 1), "tuoi": r.get("tuoi", ""),
        "age": r.get("age_days"), "tien_ich": r.get("tien_ich", []), "tien_ich_tt": r.get("tien_ich_tt", {}),
        "dien": r.get("dien", ""), "nuoc": r.get("nuoc", ""), "dich_vu": r.get("dich_vu", ""),
        "net": r.get("net", ""), "coc": r.get("coc", ""), "gia_m2": r.get("gia_m2"),
        "so_sanh_trung_vi": r.get("so_sanh_trung_vi"), "chi_phi_uoc_tinh": r.get("chi_phi_uoc_tinh"),
        "giai_thich_diem": r.get("giai_thich_diem"), "canh_bao": r.get("canh_bao", []), "diem": r.get("diem", 0),
        "noi_dung": r.get("noi_dung", ""), "imgs": thumb_uris(r, run_dir), "diem_ct": r.get("diem_ct", {}),
        "tin_cay": r.get("tin_cay"), "uu_diem": r.get("uu_diem", []), "nhuoc_diem": r.get("nhuoc_diem", []), "lat": r.get("lat"), "lon": r.get("lon"),
        "vi_tri": r.get("vi_tri_ten", ""), "search": search,
    }


def export_html(rows, stats, meta, run_dir, path):
    st = dict(stats)
    st["hist"] = [list(b) for b in st.get("hist", [])]
    st["khu"] = [list(x) for x in st.get("khu", [])]
    st["nguon"] = [list(x) for x in st.get("nguon", [])]
    st["loai"] = [list(x) for x in st.get("loai", [])]
    m = {"lines": meta_lines(meta), "center": meta.get("center"), "radius": meta.get("radius"),
         "center_name": meta.get("center_name"), "tiles": meta.get("tiles") or [
             {"url": "https://tile.openstreetmap.org/{z}/{x}/{y}.png", "attribution": "© OpenStreetMap", "subdomains": "abc"},
             {"url": "https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png", "attribution": "© OpenStreetMap © CARTO", "subdomains": "abcd"}]}
    data = {"items": [listing_json(r, run_dir) for r in rows], "stats": st, "meta": m}
    blob = json.dumps(data, ensure_ascii=False).replace("</", "<\\/")
    Path(path).write_text(HTML.replace("__DATA__", blob), encoding="utf-8")
    return path


# ---------------------------------------------------------------- PDF
def export_pdf_reportlab(rows, stats, meta, run_dir, path, max_cards=60):
    from reportlab.graphics.shapes import Drawing, Rect, String
    from reportlab.lib import colors
    from reportlab.lib.enums import TA_LEFT
    from reportlab.lib.pagesizes import A4
    from reportlab.lib.styles import ParagraphStyle
    from reportlab.lib.units import cm
    from reportlab.pdfgen import canvas as rl_canvas
    from reportlab.platypus import (Image, KeepTogether, PageBreak, Paragraph, SimpleDocTemplate, Spacer, Table,
                                    TableStyle)
    from nhatro_scraper import _register_fonts

    _register_fonts()
    esc = lambda s: html.escape(str(s if s is not None else ""))  # noqa
    st = lambda n, **k: ParagraphStyle(n, fontName=k.pop("fontName", "VN"), alignment=TA_LEFT, **k)  # noqa
    s_title = st("t", fontName="VN-B", fontSize=21, leading=25, textColor=colors.HexColor("#1f6feb"))
    s_meta = st("m", fontSize=9.5, leading=14, textColor=colors.HexColor("#444444"))
    s_h = st("h", fontName="VN-B", fontSize=13, leading=17, spaceBefore=10, spaceAfter=5, textColor=colors.HexColor("#188038"))
    s_h2 = st("h2", fontName="VN-B", fontSize=11, leading=14, spaceBefore=6, spaceAfter=3, textColor=colors.HexColor("#1c1e21"))
    s_b = st("b", fontSize=9, leading=12.3)
    s_bb = st("bb", fontName="VN-B", fontSize=9.3, leading=12.5)
    s_g = st("g", fontSize=7.8, leading=10.5, textColor=colors.HexColor("#65676b"))
    s_w = st("w", fontSize=8, leading=10.8, textColor=colors.HexColor("#b45f06"))
    s_price = st("p", fontName="VN-B", fontSize=13, leading=16, textColor=colors.HexColor("#d93025"))
    s_l = st("l", fontName="VN-B", fontSize=9.3, leading=12.5, textColor=colors.HexColor("#1f6feb"))
    s_cell = st("c", fontSize=7.9, leading=10.2)
    s_cellb = st("cb", fontName="VN-B", fontSize=8.3, leading=10.4)

    class Numbered(rl_canvas.Canvas):
        def __init__(self, *a, **k):
            super().__init__(*a, **k)
            self._saved = []

        def showPage(self):
            self._saved.append(dict(self.__dict__))
            self._startPage()

        def save(self):
            n = len(self._saved)
            for state in self._saved:
                self.__dict__.update(state)
                self.setFont("VN", 8)
                self.setFillColor(colors.HexColor("#888888"))
                self.drawRightString(A4[0] - 1.5 * cm, 1 * cm, f"Trang {self._pageNumber}/{n}")
                self.drawString(1.5 * cm, 1 * cm, "Báo cáo tìm nhà trọ")
                super().showPage()
            super().save()

    doc = SimpleDocTemplate(str(path), pagesize=A4, leftMargin=1.5 * cm, rightMargin=1.5 * cm, topMargin=1.4 * cm,
                            bottomMargin=1.7 * cm, title="Báo cáo tìm nhà trọ", author="Tool lọc nhà trọ")
    W = A4[0] - 3 * cm

    def hbars(data, w, color, title, maxrows=8):
        data = data[:maxrows]
        rowh, h = 14, 22 + 14 * max(len(data), 1)
        d = Drawing(w, h)
        d.add(String(0, h - 12, title, fontName="VN-B", fontSize=9.5, fillColor=colors.HexColor("#1c1e21")))
        mx = max([v for _, v in data] + [1])
        lw = w * 0.42
        for i, (lab, v) in enumerate(data):
            y = h - 30 - i * rowh
            d.add(String(0, y + 2, (lab[:26] + "…") if len(lab) > 27 else lab, fontName="VN", fontSize=7.8))
            d.add(Rect(lw, y, (w - lw - 26) * v / mx, 9, fillColor=colors.HexColor(color), strokeColor=None))
            d.add(String(lw + (w - lw - 26) * v / mx + 3, y + 1, str(v), fontName="VN", fontSize=7.8, fillColor=colors.HexColor("#444444")))
        return d

    story = [Paragraph("Báo cáo tìm nhà trọ", s_title), Spacer(1, 4),
             Paragraph("<br/>".join(esc(l) for l in meta_lines(meta)), s_meta), Spacer(1, 8)]

    tiles = [("Tin (đã gộp trùng)", stats["n"]), ("Có SĐT", stats["co_sdt"]), ("Có ảnh", stats["co_anh"])]
    if stats.get("med"):
        tiles += [("Giá thấp nhất", fmt(stats["min"])), ("Trung vị", fmt(stats["med"])), ("Giá cao nhất", fmt(stats["max"]))]
    t = Table([[Paragraph(f'<font name="VN-B" size="12">{esc(v)}</font><br/><font size="7.5" color="#65676b">{esc(l)}</font>', s_b)
                for l, v in tiles]], colWidths=[W / len(tiles)] * len(tiles))
    t.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.5, colors.HexColor("#ccd0d5")),
                           ("INNERGRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#e4e6eb")),
                           ("BACKGROUND", (0, 0), (-1, -1), colors.HexColor("#f4f5f7")),
                           ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
    story.append(t)
    if stats.get("n_trung"):
        story.append(Paragraph(f"Đã gộp {stats['n_trung']} tin trùng (cùng phòng đăng ở nhiều bài/group/web).", s_g))

    story.append(Spacer(1, 8))
    hist = [((f"{a / 1e6:.1f}–{b / 1e6:.1f} tr").replace(".", ","), c) for a, b, c in stats.get("hist", [])]
    row1 = Table([[hbars(hist, W / 2 - 8, "#d93025", "Phân bố giá (số tin)", 12),
                   hbars(stats.get("khu", []), W / 2 - 8, "#188038", "Số tin theo khu vực")]], colWidths=[W / 2, W / 2])
    row2 = Table([[hbars(stats.get("nguon", []), W / 2 - 8, "#1f6feb", "Theo nguồn", 6),
                   hbars(stats.get("loai", []), W / 2 - 8, "#f29900", "Theo loại phòng", 6)]], colWidths=[W / 2, W / 2])
    for tb in (row1, row2):
        tb.setStyle(TableStyle([("VALIGN", (0, 0), (-1, -1), "TOP"), ("LEFTPADDING", (0, 0), (-1, -1), 0)]))
        story += [tb, Spacer(1, 4)]

    def short_area(r):
        a = r.get("noi") or r.get("khu_vuc", "").split(",")[0].strip()
        rest = [x.strip() for x in r.get("gan", "").split(",")[1:] if x.strip()]
        return esc(a) + (f"<br/><font size='7' color='#65676b'>cũng gần {esc(', '.join(rest[:2]))}</font>" if rest else "")

    def link_cell(r):
        if not r.get("link"):
            return ""
        lab = "Mở FB ↗" if r.get("nguon", "Facebook") == "Facebook" else "Mở tin ↗"
        return Paragraph(f'<a href="{esc(r["link"])}" color="#1f6feb">{lab}</a>', s_cell)

    def score_color(d):
        return "#188038" if d >= 75 else "#f29900" if d >= 55 else "#8a8d91"

    def table(rs, with_chips):
        head = ["#", "Điểm", "Giá (đ)", "m²", "Khu vực / gần", "Km", "SĐT", "Nguồn", "Link"]
        data = [[Paragraph(h, s_cellb) for h in head]]
        for r in rs:
            data.append([
                Paragraph(str(r["id"]), s_cell),
                Paragraph(f'<font name="VN-B" color="{score_color(r["diem"])}">{r["diem"]}</font>', s_cell),
                Paragraph(f'<font name="VN-B" color="#d93025">{esc(r["gia"])}</font>', s_cell),
                Paragraph(esc(f"{r['m2']:g}") if r.get("m2") else "", s_cell),
                Paragraph(short_area(r), s_cell),
                Paragraph(esc(r["km"]) if r.get("km") is not None else "", s_cell),
                Paragraph(esc(r.get("sdt", "")), s_cell),
                Paragraph(esc((r.get("nhom") if r.get("nguon", "Facebook") == "Facebook" else r.get("nguon")) or "")[:22], s_cell),
                link_cell(r)])
        tb = Table(data, colWidths=[0.7 * cm, 1.2 * cm, 2.4 * cm, 0.9 * cm, 4.0 * cm, 0.9 * cm, 2.6 * cm, 3.3 * cm, 1.9 * cm], repeatRows=1)
        tb.setStyle(TableStyle([("BACKGROUND", (0, 0), (-1, 0), colors.HexColor("#e7f0ff")),
                                ("GRID", (0, 0), (-1, -1), 0.25, colors.HexColor("#d0d4da")),
                                ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("ROWBACKGROUNDS", (0, 1), (-1, -1), [colors.white, colors.HexColor("#f8f9fb")]),
                                ("TOPPADDING", (0, 0), (-1, -1), 3), ("BOTTOMPADDING", (0, 0), (-1, -1), 3),
                                ("LEFTPADDING", (0, 0), (-1, -1), 3), ("RIGHTPADDING", (0, 0), (-1, -1), 3)]))
        return tb

    if rows:
        story.append(Paragraph("Top gợi ý (theo điểm)", s_h))
        story.append(Paragraph("Điểm 0–100 = độ phù hợp (giá, gần tâm, độ mới, chất lượng phòng, tiện ích bạn chọn) điều chỉnh theo độ tin cậy của thông tin, "
                               "trừ điểm nếu có dấu hiệu xấu. Tiện ích không được nhắc tới = chưa rõ, không tính là có. "
                               "Chỉ là gợi ý dựa trên chữ trong tin — hãy xem phòng trực tiếp trước khi đặt cọc.", s_g))
        story += [Spacer(1, 3), table(rows[:10], True)]

    def card(r):
        imgs = []
        for rel in r.get("anh", [])[:3]:
            b, size = thumb_bytes(Path(run_dir) / rel, 520, 72)
            if b:
                bx = 2.2 * cm
                sc = min(bx / size[0], bx / size[1])
                imgs.append(Image(io.BytesIO(b), width=size[0] * sc, height=size[1] * sc))
        left = [imgs] if imgs else [[Paragraph("Không có ảnh", s_g)]]
        lt = Table(left, colWidths=[2.3 * cm] * len(left[0]))
        lt.setStyle(TableStyle([("LEFTPADDING", (0, 0), (-1, -1), 0), ("RIGHTPADDING", (0, 0), (-1, -1), 2), ("VALIGN", (0, 0), (-1, -1), "TOP")]))
        tag = {"Caption": "Bài viết FB", "Comment": "Comment FB"}.get(r["loai"], r["loai"])
        head = (f'{esc(r["gia"])} đ <font name="VN" size="8" color="#b45f06">[{esc(tag)}]</font>'
                f' <font name="VN-B" size="9" color="{score_color(r["diem"])}">● {r["diem"]} điểm</font>')
        body = [Paragraph(head, s_price)]
        chips = [r.get("loai_phong", "")] + ([f"{r['m2']:g} m²"] if r.get("m2") else []) + ([f"~{r['km']} km tới tâm"] if r.get("km") is not None else []) \
            + ([r["tuoi"]] if r.get("tuoi") else []) + ([f"đăng {r['so_nguon']} nơi"] if r.get("so_nguon", 1) > 1 else [])
        body.append(Paragraph(" · ".join(esc(c) for c in chips if c), s_g))
        if r.get("tieu_de"):
            body.append(Paragraph(esc(r["tieu_de"])[:110], s_bb))
        if r.get("khu_vuc"):
            body.append(Paragraph("Khu vực: " + esc(r["khu_vuc"]) + (f" · gần {esc(r['gan'])}" if r.get("gan") else ""), s_bb))
        body.append(Paragraph("Địa chỉ: " + (esc(r["dia_chi"]) or "(chưa rõ)"), s_b))
        if r.get("sdt"):
            body.append(Paragraph("SĐT: " + esc(r["sdt"]), s_bb))
        ut = [f"Điện {r['dien']}" if r.get("dien") else "", f"Nước {r['nuoc']}" if r.get("nuoc") else "",
              f"Mạng {r['net']}" if r.get("net") else "", r.get("coc", "")]
        ut = " · ".join(x for x in ut if x)
        if ut:
            body.append(Paragraph(esc(ut), s_g))
        if r.get("tien_ich"):
            body.append(Paragraph("✔ " + " · ".join(esc(x) for x in r["tien_ich"]), s_g))
        if r.get("uu_diem"):
            body.append(Paragraph("＋ " + " · ".join(esc(x) for x in r["uu_diem"]), s_g))
        if r.get("nhuoc_diem"):
            body.append(Paragraph("− " + " · ".join(esc(x) for x in r["nhuoc_diem"]), s_w))
        if r.get("diem_ct"):
            body.append(Paragraph("Điểm thành phần: " + " · ".join(f"{k} {v}" for k, v in r["diem_ct"].items()), s_g))
        for w in r.get("canh_bao", []):
            body.append(Paragraph("⚠ " + esc(w), s_w))
        body.append(Paragraph(esc(r.get("noi_dung", ""))[:300] + ("…" if len(r.get("noi_dung", "")) > 300 else ""), s_b))
        if r.get("link"):
            lab = "Mở bài viết/comment gốc trên Facebook" if r.get("nguon", "Facebook") == "Facebook" else "Mở tin gốc trên " + esc(r["nguon"])
            body.append(Paragraph(f'<a href="{esc(r["link"])}" color="#1f6feb">▶ {lab}</a>', s_l))
            body.append(Paragraph(f'<a href="{esc(r["link"])}" color="#65676b">{esc(r["link"])}</a>', s_g))
        for o in r.get("links_khac", [])[:3]:
            body.append(Paragraph(f'Cũng đăng ở: <a href="{esc(o["link"])}" color="#65676b">{esc(o.get("nguon") or "link")}</a>', s_g))
        ct = Table([[lt, body]], colWidths=[7.2 * cm, W - 7.2 * cm])
        ct.setStyle(TableStyle([("BOX", (0, 0), (-1, -1), 0.6, colors.HexColor("#ccd0d5")), ("VALIGN", (0, 0), (-1, -1), "TOP"),
                                ("LEFTPADDING", (0, 0), (-1, -1), 6), ("RIGHTPADDING", (0, 0), (-1, -1), 6),
                                ("TOPPADDING", (0, 0), (-1, -1), 6), ("BOTTOMPADDING", (0, 0), (-1, -1), 6)]))
        return ct

    if rows:
        story += [PageBreak(), Paragraph("Bảng tổng hợp tất cả tin", s_h), table(rows, False)]
        story += [PageBreak(), Paragraph(f"Chi tiết (top {min(len(rows), max_cards)} theo điểm)", s_h)]
        groups = {}
        for r in rows[:max_cards]:
            groups.setdefault(r.get("noi") or (r.get("khu_vuc") or "Chưa rõ khu vực").split(",")[0].strip(), []).append(r)
        for name in sorted(groups, key=lambda k: (k == "Chưa rõ khu vực", k)):
            story.append(Paragraph(f"{esc(name)} ({len(groups[name])} tin)", s_h2))
            for r in groups[name]:
                story.append(KeepTogether([card(r), Spacer(1, 6)]))
    else:
        story.append(Paragraph("Chưa tìm thấy tin phù hợp.", s_b))
    doc.build(story, canvasmaker=Numbered)
    return path


def export_pdf(rows, stats, meta, run_dir, path, max_cards=60):
    """PDF giống báo cáo HTML (in bằng Chromium); nếu máy không có Chromium thì dùng bản reportlab đơn giản hơn."""
    if os.environ.get("TIMTRO_PDF", "").strip().lower() == "reportlab":      # máy yếu (vd. Render free 512 MB): bỏ qua Chromium
        return export_pdf_reportlab(rows, stats, meta, run_dir, path, max_cards)
    try:
        import baocao_pdf
        return baocao_pdf.export_pdf(rows, stats, meta, run_dir, path, max_cards)
    except Exception as e:  # noqa
        print("[PDF] Chromium không in được, dùng reportlab:", str(e)[:200])
        return export_pdf_reportlab(rows, stats, meta, run_dir, path, max_cards)
