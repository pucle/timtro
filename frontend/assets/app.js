(function () {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const CONF = window.TIMTRO_CONFIG || {};
const API = String(CONF.API_BASE || '').replace(/\/$/, '');
const BACKEND = String(CONF.BACKEND_URL || '').replace(/\/$/, '') || location.origin;   // nơi chứa báo cáo / tiện ích
let CFG = null, ME = null, map = null, marker = null, circle = null;
let place = null, units = [], allUnits = [], prefs = {}, jid = null, next = 0, pollTimer = null, resolveTimer = null, suggestTimer = null;

async function api(path, opts) {
  opts = opts || {};
  const init = { method: opts.method || 'GET', credentials: API ? 'include' : 'same-origin', headers: {} };
  if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  let r;
  try { r = await fetch(API + path, init); } catch (e) { throw new Error('Không kết nối được máy chủ. Hãy kiểm tra mạng hoặc thử lại sau ít phút.'); }
  let data = null;
  try { data = await r.json(); } catch (e) { data = null; }
  if (r.status === 401 && data && data.detail && data.detail.need_code) { $('unlock').hidden = false; throw new Error('Cần mã truy cập'); }
  if (!r.ok) {
    const d = data && data.detail;
    throw new Error(typeof d === 'string' ? d : (d && d.message) || ('Lỗi ' + r.status));
  }
  return data;
}
const fmtTime = s => Math.floor(s / 60) + ':' + String(s % 60).padStart(2, '0');

// ------------------------------------------------------------------ bản đồ
function initMap() {
  if (typeof L === 'undefined') {
    $('map').style.display = 'none';
    $('mapnote').textContent = 'Không tải được bản đồ — bạn vẫn có thể gõ tên địa điểm ở ô trên rồi chọn kết quả.';
    return;
  }
  map = L.map('map').setView([16.0, 106.0], 5);
  // Nếu một nguồn ảnh nền bị chặn (vd OSM từ chối yêu cầu thiếu Referer) thì tự chuyển sang nguồn dự phòng.
  const chain = (CFG.tiles && CFG.tiles.length) ? CFG.tiles : [{ url: CFG.map.tile_url, attribution: CFG.map.attribution, subdomains: 'abc' }];
  let ti = 0, loaded = 0, errs = 0, cur = null;
  const useTiles = () => {
    if (cur) map.removeLayer(cur);
    const t = chain[ti];
    cur = L.tileLayer(t.url, { maxZoom: 19, attribution: t.attribution, subdomains: t.subdomains || 'abc' }).addTo(map);
    cur.on('tileload', () => { loaded++; if (loaded === 1) $('mapnote').textContent = ''; });
    cur.on('tileerror', () => {
      errs++;
      if (loaded || errs < 4) return;
      if (ti < chain.length - 1) { ti++; errs = 0; $('mapnote').textContent = 'Nguồn ảnh nền bản đồ bị chặn — đang chuyển sang nguồn dự phòng…'; useTiles(); }
      else $('mapnote').textContent = 'Không tải được ảnh nền bản đồ (mạng hoặc tường lửa chặn). Bạn vẫn có thể gõ tên địa điểm ở ô trên — vị trí vẫn dùng để quét bình thường.';
    });
  };
  useTiles();
  map.on('click', e => setPlace(e.latlng.lat, e.latlng.lng, 'Vị trí đã chọn trên bản đồ', null));
}
function radius() { return parseFloat($('radius').value) || 2; }
function drawCircle() {
  if (!map || !place) return;
  if (!circle) circle = L.circle([place.lat, place.lon], { radius: radius() * 1000, color: '#1f6feb', fillOpacity: .08 }).addTo(map);
  else { circle.setLatLng([place.lat, place.lon]); circle.setRadius(radius() * 1000); }
}
function setPlace(lat, lon, name, zoom) {
  place = { lat: lat, lon: lon, name: name };
  $('pin').hidden = false; $('pinname').textContent = name; $('pinsub').textContent = lat.toFixed(4) + ', ' + lon.toFixed(4) + ' · kéo ghim để chỉnh vị trí'; updateSummary();
  if (map) {
    if (!marker) {
      marker = L.marker([lat, lon], { draggable: true }).addTo(map);
      marker.on('dragend', () => { const p = marker.getLatLng(); place.lat = p.lat; place.lon = p.lng; drawCircle(); scheduleResolve(); });
    } else marker.setLatLng([lat, lon]);
    drawCircle();
    if (zoom !== null) map.setView([lat, lon], zoom || 15);
  }
  $('placeinfo').textContent = 'Đã chọn: ' + name;
  scheduleResolve();
}
function scheduleResolve() { clearTimeout(resolveTimer); resolveTimer = setTimeout(resolveArea, 500); }
let adminOverride = null;
async function resolveArea() {
  if (!place) return;
  $('geoinfo').hidden = false;
  $('geoprov').textContent = 'Đang xác định khu vực…';
  $('wardchips').innerHTML = '';
  try {
    const body = { lat: place.lat, lon: place.lon, radius: radius(), name: place.name };
    if (adminOverride) body.admin = adminOverride;
    const d = await api('/api/geo/resolve', { method: 'POST', body: body });
    allUnits = d.wards.map(w => w.name); units = allUnits.slice();
    $('geoprov').textContent = d.province || 'Chưa xác định được tỉnh/thành';
    renderWards(d.wards);
    if (!adminOverride) {
      $('adm_prov').value = d.province || ''; $('adm_dist').value = (d.districts || []).join(', '); $('adm_ward').value = allUnits.join(', ');
    }
    $('geometa').textContent = d.streets + ' tên đường/khu dân cư để nhận diện tin' + (d.districts.length ? ' · ' + d.districts.join(', ') : '') +
      (d.source ? ' · nguồn dữ liệu: ' + d.source : '') + (d.warnings && d.warnings.length ? ' · ⚠ ' + d.warnings[0] : '');
    if (!d.province || !d.wards.length) $('admin').open = true;
  } catch (e) { $('geoprov').textContent = 'Không xác định được khu vực: ' + e.message; $('admin').open = true; }
}
$('adm_apply').addEventListener('click', () => {
  const split = v => v.split(',').map(x => x.trim()).filter(Boolean);
  adminOverride = { province: $('adm_prov').value.trim(), districts: split($('adm_dist').value), wards: split($('adm_ward').value) };
  resolveArea();
});
function renderWards(ws) {
  $('wardchips').innerHTML = ws.map(w => '<span class="chip on" data-n="' + esc(w.name) + '">' + esc(w.name) + ' · ' + w.km + ' km</span>').join('') ||
    '<span class="hint">Không tìm thấy phường/xã (vẫn quét Facebook theo tên trường và tên đường).</span>';
}
$('wardchips').addEventListener('click', e => {
  const c = e.target.closest('.chip[data-n]'); if (!c) return;
  c.classList.toggle('on');
  units = Array.from($('wardchips').querySelectorAll('.chip.on')).map(x => x.dataset.n);
});
$('radius').addEventListener('input', () => { $('radlabel').textContent = radius() + ' km'; drawCircle(); scheduleResolve(); });

// gợi ý địa điểm
$('q').addEventListener('input', () => {
  clearTimeout(suggestTimer);
  const q = $('q').value.trim();
  if (q.length < 3) { $('suggest').hidden = true; return; }
  suggestTimer = setTimeout(async () => {
    try {
      const d = await api('/api/geo/search?q=' + encodeURIComponent(q));
      const ul = $('suggest');
      ul.innerHTML = d.results.map((r, i) => '<li data-i="' + i + '">' + esc(r.name) + '<small>' + esc(r.display) + '</small></li>').join('') ||
        '<li style="cursor:default">Không thấy kết quả. Thử gõ thêm tên thành phố, hoặc bấm trực tiếp lên bản đồ.</li>';
      ul.hidden = false; ul._r = d.results;
    } catch (e) { $('suggest').innerHTML = '<li style="cursor:default">' + esc(e.message) + '</li>'; $('suggest').hidden = false; }
  }, 350);
});
$('suggest').addEventListener('click', e => {
  const li = e.target.closest('li[data-i]'); if (!li) return;
  const r = $('suggest')._r[+li.dataset.i];
  $('q').value = r.name; $('suggest').hidden = true;
  setPlace(r.lat, r.lon, r.name, 15);
});
document.addEventListener('click', e => { if (!e.target.closest('.searchbox')) $('suggest').hidden = true; });

// ------------------------------------------------------------------ form
const PREFS = [['khep_kin', 'Khép kín (WC riêng)'], ['dieu_hoa', 'Điều hòa'], ['nong_lanh', 'Nóng lạnh'], ['khong_chung_chu', 'Không chung chủ'],
  ['de_xe', 'Chỗ để xe'], ['gio_tu_do', 'Giờ giấc tự do'], ['may_giat', 'Máy giặt'], ['ban_cong', 'Ban công'], ['gac_xep', 'Gác xép'],
  ['bep', 'Bếp / nấu ăn'], ['thang_may', 'Thang máy'], ['noi_that', 'Đủ đồ nội thất']];
function renderPrefs(all) {
  $('prefs').innerHTML = PREFS.slice(0, all ? PREFS.length : 6).map(p => {
    const v = prefs[p[0]] || '';
    return '<div class="pref"><span>' + p[1] + '</span><span class="seg" data-k="' + p[0] + '">' +
      '<button type="button" data-v="" class="' + (v === '' ? 'on' : '') + '">Không</button>' +
      '<button type="button" data-v="uu_tien" class="' + (v === 'uu_tien' ? 'on' : '') + '">Ưu tiên</button>' +
      '<button type="button" data-v="bat_buoc" class="' + (v === 'bat_buoc' ? 'on req' : '') + '">Bắt buộc</button></span></div>';
  }).join('');
}
$('prefs').addEventListener('click', e => {
  const b = e.target.closest('button[data-v]'); if (!b) return;
  const k = b.parentNode.dataset.k; if (b.dataset.v) prefs[k] = b.dataset.v; else delete prefs[k];
  renderPrefs($('moreprefs').dataset.all === '1');
});
$('moreprefs').addEventListener('click', e => {
  e.preventDefault(); const all = $('moreprefs').dataset.all !== '1';
  $('moreprefs').dataset.all = all ? '1' : ''; $('moreprefs').textContent = all ? 'Thu gọn' : 'Xem thêm tiện ích…'; renderPrefs(all);
});
$('maxbai').addEventListener('change', () => { $('maxbai_c').style.display = $('maxbai').value === 'custom' ? '' : 'none'; });
$('pricechips').innerHTML = [[0.5, 2], [2, 3], [3, 4], [4, 6]].map(p => '<span class="chip" data-a="' + p[0] + '" data-b="' + p[1] + '">' + (p[0] === 0.5 ? 'Dưới ' + p[1] : p[0] + '–' + p[1]) + ' tr</span>').join('');
$('pricechips').addEventListener('click', e => {
  const c = e.target.closest('.chip'); if (!c) return;
  $('pmin').value = c.dataset.a === '0.5' ? 0.5 : c.dataset.a; $('pmax').value = c.dataset.b;
});
function renderSites() {
  $('sites').innerHTML = CFG.sites.map(s => '<label><span><input type="checkbox" data-s="' + esc(s.id) + '" ' + (s.verified ? 'checked' : '') + '> <b>' + esc(s.id) + '</b>' +
    (s.verified ? '' : ' <span class="tag-t">thử nghiệm</span>') + '</span><small>' + esc(s.note) + '</small></label>').join('');
}
function fbPill() {
  const fb = ME && ME.fb, p = $('fbstatus');
  if (!fb) { p.textContent = 'Chưa kết nối'; p.className = 'pill'; $('fbconnect').textContent = 'Kết nối Facebook'; return; }
  p.textContent = fb.ok === false ? 'Phiên có thể đã hết hạn' : 'Đã kết nối (' + fb.c_user + ')';
  p.className = 'pill ' + (fb.ok === false ? 'bad' : 'ok');
  $('fbconnect').textContent = 'Quản lý';
}
function collect() {
  const mb = $('maxbai').value === 'custom' ? parseInt($('maxbai_c').value, 10) : parseInt($('maxbai').value, 10);
  return {
    place: { lat: place && place.lat, lon: place && place.lon, radius: radius(), name: place && place.name, units: units.length === allUnits.length ? [] : units },
    admin: adminOverride,
    price: { min: parseFloat($('pmin').value), max: parseFloat($('pmax').value) }, max_bai: mb,
    che_do: (document.querySelector('input[name=mode]:checked') || {}).value || 'can_bang',
    web_sites: Array.from(document.querySelectorAll('#sites input:checked')).map(x => x.dataset.s),
    facebook: { on: $('fbon').checked, search: true, groups: true, joined: true }, prefs: prefs,
    keywords: $('kw').value, max_age_days: parseInt($('age').value, 10) || 0, max_phut: parseInt($('mins').value, 10) || 20,
    paste_text: $('pastetext').value,
    loai_hinh: Array.from(document.querySelectorAll('#loaihinh input:checked')).map(x => x.value),
    with_comments: $('cmt').checked, save_images: $('img').checked, bao_gom_nguoi_tim: $('seek').checked
  };
}
$('start').addEventListener('click', async () => {
  const err = $('formerr'); err.hidden = true;
  if (!place) { err.textContent = 'Hãy chọn vị trí trước: gõ tên trường rồi chọn kết quả, hoặc bấm lên bản đồ.'; err.hidden = false; return; }
  if ($('fbon').checked && !(ME && ME.fb)) { openFb(); err.textContent = 'Bạn bật Facebook nhưng chưa kết nối — hãy kết nối hoặc bỏ chọn Facebook.'; err.hidden = false; return; }
  $('start').disabled = true;
  try {
    const d = await api('/api/jobs', { method: 'POST', body: collect() });
    startRun(d.id);
  } catch (e) { err.textContent = e.message; err.hidden = false; }
  $('start').disabled = false;
});

function updateSummary() {
  const f = n => String(n).replace('.', ',');
  $('sumplace').textContent = place ? place.name + ' · ' + radius() + ' km' : 'Chưa chọn vị trí';
  $('sumprice').textContent = f($('pmin').value || '?') + '–' + f($('pmax').value || '?') + ' triệu';
  const src = Array.from(document.querySelectorAll('#sites input:checked')).map(x => x.dataset.s);
  if ($('fbon').checked) src.push('Facebook');
  if ($('pastetext').value.trim()) src.push('Dán tay');
  $('sumsrc').textContent = src.length ? src.join(', ') : 'chưa chọn';
}
['pmin', 'pmax', 'radius', 'fbon', 'pastetext'].forEach(id => $(id).addEventListener('input', updateSummary));
$('sites').addEventListener('change', updateSummary);
$('pricechips').addEventListener('click', () => setTimeout(updateSummary, 0));

document.querySelectorAll('#loaihinh .chip').forEach(l => l.addEventListener('click', e => { e.preventDefault(); const i = l.querySelector('input'); i.checked = !i.checked; l.classList.toggle('on', i.checked); }));

// ------------------------------------------------------------------ tiến độ & kết quả
function show(v) { ['form', 'run', 'done'].forEach(x => { $('view-' + x).hidden = x !== v; }); window.scrollTo(0, 0); if (v === 'form' && map) setTimeout(() => map.invalidateSize(), 60); }
function startRun(id) {
  jid = id; next = 0; $('live').innerHTML = ''; $('log').textContent = ''; show('run');
  $('runtitle').textContent = 'Đang quét…'; $('stop').disabled = false;
  clearTimeout(pollTimer); poll();
}
const srcName = k => k.replace('web:', '');
async function poll() {
  let st;
  try { st = await api('/api/jobs/' + jid + '?since=' + next); }
  catch (e) { $('phase').textContent = 'Mất kết nối, đang thử lại… (' + e.message + ')'; pollTimer = setTimeout(poll, 3000); return; }
  next = st.next;
  const p = st.progress, cap = p.stop_at || p.target || 0;
  $('cnt').textContent = p.unique; $('tgt').textContent = cap || '∞'; $('elapsed').textContent = fmtTime(st.elapsed);
  $('barfill').style.width = (cap ? Math.min(100, p.unique / cap * 100) : 5) + '%';
  $('srcs').innerHTML = Object.keys(p.per_source || {}).map(k => '<span class="chip src">' + esc(srcName(k)) + ': ' + p.per_source[k] + '</span>').join('');
  $('phase').textContent = (st.status === 'queued' ? 'Đang chờ tới lượt…' : p.phase) + (p.target && cap > p.target ? '  (báo cáo cuối giữ ' + p.target + ' tin tốt nhất trong ' + cap + ' tin quét được)' : '');
  const live = $('live');
  st.results.forEach(r => {
    const d = document.createElement('div'); d.className = 'item';
    d.innerHTML = '<b>' + esc(r.gia) + ' đ</b><span>' + (r.link ? '<a target="_blank" rel="noopener" href="' + esc(r.link) + '">' : '') + esc(r.noi || r.dia_chi || '') + (r.link ? '</a>' : '') + (r.m2 ? ' · ' + r.m2 + ' m²' : '') + ' <small>(' + esc(r.nguon === 'Facebook' ? (r.nhom || 'Facebook') : r.nguon) + ')</small></span><span class="sc">' + (r.diem == null ? '' : r.diem) + '</span>';
    live.insertBefore(d, live.firstChild);
    while (live.children.length > 12) live.removeChild(live.lastChild);
  });
  $('log').textContent = st.log.map(l => fmtTime(l.t) + '  ' + l.m).join('\n');
  if (['done', 'stopped', 'error'].indexOf(st.status) >= 0) { finish(st); return; }
  pollTimer = setTimeout(poll, 1500);
}
$('stop').addEventListener('click', async () => {
  $('stop').disabled = true; $('phase').textContent = 'Đang dừng và tạo báo cáo từ phần đã quét…';
  try { await api('/api/jobs/' + jid + '/stop', { method: 'POST', body: {} }); } catch (e) { /* bỏ qua */ }
});
function finish(st) {
  show('done');
  if (st.status === 'error') {
    $('donetitle').textContent = 'Có lỗi xảy ra'; $('donesum').textContent = st.error || ''; $('dl').innerHTML = ''; $('reportframe').hidden = true; return;
  }
  const s = st.summary || {}, target = (s.target || 0), got = s.unique || 0;
  $('donetitle').textContent = st.status === 'stopped' ? 'Đã dừng — báo cáo từ phần đã quét' : 'Báo cáo đã sẵn sàng';
  $('donesum').textContent = 'Quét ' + (s.reason_text || '') + '. Tìm được ' + got + ' tin duy nhất' + (target ? ', giữ ' + Math.min(target, got) + ' tin tốt nhất.' : '.') + (s.elapsed ? ' (' + fmtTime(s.elapsed) + ')' : '');
  const notes = [];
  if (target && got < target) notes.push('Chỉ có ' + got + ' tin phù hợp (ít hơn ' + target + ' bạn muốn). Thử tăng bán kính/ngân sách, bỏ bớt tiện ích “Bắt buộc”, hoặc bật thêm Facebook.');
  Object.keys(s.errors || {}).forEach(k => notes.push('Nguồn ' + srcName(k) + ': ' + s.errors[k]));
  Object.keys(s.notes || {}).forEach(k => notes.push('Nguồn ' + k + ': ' + s.notes[k]));
  ((st.geo && st.geo.warnings) || []).forEach(w => notes.push(w));
  $('notes').innerHTML = notes.map(n => '<div class="warn">' + esc(n) + '</div>').join('');
  const rep = st.report;
  const dbg = rep ? rep.files.filter(f => /^fb_debug_\d+\.jpg$/.test(f)) : [];
  if (dbg.length) {
    $('notes').innerHTML += '<div class="warn">Ảnh chụp màn hình Facebook lúc quét (để biết Facebook thực sự hiển thị gì): ' +
      dbg.map((f, i) => '<a target="_blank" rel="noopener" href="' + BACKEND + rep.base + '/' + f + '">ảnh ' + (i + 1) + '</a>').join(' · ') + '</div>';
  }
  if (rep) {
    const L = { 'baocao.html': 'Mở báo cáo (chia sẻ được)', 'baocao.pdf': 'Tải PDF', 'ketqua.csv': 'Tải CSV', 'baocao.zip': 'Tải ZIP kèm ảnh', 'bi_loai.csv': 'Tin đã loại' };
    $('dl').innerHTML = rep.files.filter(f => !/^fb_debug_/.test(f)).map(f => '<a class="btn small ghost" target="_blank" rel="noopener" href="' + BACKEND + rep.base + '/' + f + '">' + L[f] + '</a>').join(' ') +
      ' <button class="btn small ghost" id="copylink" type="button">Sao chép link chia sẻ</button>';
    $('copylink').addEventListener('click', () => {
      const url = BACKEND + rep.base + '/baocao.html';
      try { navigator.clipboard.writeText(url).then(() => { $('copylink').textContent = '✔ Đã sao chép'; }); } catch (e) { prompt('Link chia sẻ:', url); }
    });
    $('reportframe').hidden = false; $('reportframe').src = BACKEND + rep.base + '/baocao.html';
  }
}
$('again').addEventListener('click', () => { show('form'); });

// ------------------------------------------------------------------ Facebook
function guideHref() {
  const p = (navigator.platform || '') + ' ' + (navigator.userAgent || '');
  return '/huong-dan.html#' + (/Win/i.test(p) ? 'windows' : /Mac|iPhone|iPad/i.test(p) ? 'macos' : 'linux');
}
function openFb() {
  $('guidelink2').href = guideHref(); $('guidelink').href = guideHref();
  $('srvurl').textContent = BACKEND; $('extlink').href = BACKEND + '/extension.zip'; $('code').textContent = (ME && ME.code) || '…'; $('fbmodal').hidden = false; $('fbmsg').textContent = '';
}
$('fbconnect').addEventListener('click', openFb);
$('fbclose').addEventListener('click', () => { $('fbmodal').hidden = true; });
$('fbon').addEventListener('change', () => { if ($('fbon').checked && !(ME && ME.fb)) openFb(); });
document.querySelectorAll('.tab').forEach(t => t.addEventListener('click', () => {
  document.querySelectorAll('.tab').forEach(x => x.classList.toggle('on', x === t));
  $('tab-ext').hidden = t.dataset.t !== 'ext'; $('tab-paste').hidden = t.dataset.t !== 'paste';
}));
async function refreshMe() { ME = await api('/api/me'); fbPill(); return ME; }
$('cookiesave').addEventListener('click', async () => {
  try {
    const cookies = JSON.parse($('cookietext').value);
    await api('/api/fb/cookies', { method: 'POST', body: { cookies: cookies, ua: navigator.userAgent } });
    $('cookietext').value = ''; await refreshMe(); $('fbmsg').textContent = 'Đã lưu phiên Facebook (mã hóa). Bấm “Kiểm tra kết nối” để chắc chắn.';
  } catch (e) { $('fbmsg').textContent = 'Lỗi: ' + (e instanceof SyntaxError ? 'nội dung không phải JSON hợp lệ.' : e.message); }
});
$('fbcheck').addEventListener('click', async () => {
  $('fbmsg').textContent = 'Đang kiểm tra: mở Facebook bằng phiên đã lưu và thử tìm bài (có thể mất ~30 giây)…'; $('fbshot').hidden = true;
  try {
    const r = await api('/api/fb/check', { method: 'POST', body: {} });
    $('fbmsg').textContent = (r.ok ? '✔ ' : '⚠ ') + r.message + (r.detail ? '  (' + r.detail + ')' : '');
    if (r.screenshot) { $('fbshot').src = r.screenshot; $('fbshot').hidden = false; }
    await refreshMe();
  } catch (e) { $('fbmsg').textContent = 'Lỗi: ' + e.message; }
});
$('fbdel').addEventListener('click', async () => {
  try { await api('/api/fb', { method: 'DELETE' }); await refreshMe(); $('fbon').checked = false; $('fbmsg').textContent = 'Đã xóa phiên Facebook khỏi máy chủ.'; }
  catch (e) { $('fbmsg').textContent = 'Lỗi: ' + e.message; }
});
$('unlockbtn').addEventListener('click', async () => {
  try { await api('/api/unlock', { method: 'POST', body: { code: $('unlockcode').value } }); $('unlock').hidden = true; init(); }
  catch (e) { $('unlockerr').textContent = e.message; }
});

// ------------------------------------------------------------------ khởi động
async function health() {
  const el = $('srv'); let slow = setTimeout(() => { $('wake').hidden = false; }, 2500);
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(API + '/api/health', { cache: 'no-store' });
      if (r.ok) { clearTimeout(slow); $('wake').hidden = true; el.textContent = 'Máy chủ sẵn sàng'; el.className = 'srv up'; return true; }
    } catch (e) { /* máy chủ đang khởi động */ }
    el.textContent = 'Đang khởi động…'; el.className = 'srv';
    await new Promise(r => setTimeout(r, 3000));
  }
  clearTimeout(slow); el.textContent = 'Không kết nối được'; el.className = 'srv down'; return false;
}
async function init() {
  try {
    await health();
    CFG = await api('/api/config');
    if (CFG.need_code) { $('unlock').hidden = false; return; }
    renderSites(); renderPrefs(false); initMap(); $('guidelink').href = guideHref(); $('guidenav').href = guideHref(); updateSummary();
    await refreshMe();
    if (ME.active_job) startRun(ME.active_job);
  } catch (e) { $('mapnote').textContent = 'Lỗi tải ứng dụng: ' + e.message; }
}
window.__timtro = { setPlace: setPlace, get state() { return { place: place, units: units, jid: jid }; } };
init();
})();
