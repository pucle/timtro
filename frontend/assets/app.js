(function () {
'use strict';
const $ = id => document.getElementById(id);
const esc = s => String(s == null ? '' : s).replace(/[&<>"']/g, c => ({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const safeUrl = u => { const s = String(u || '').trim(); try { const x = new URL(s); return (x.protocol === 'http:' || x.protocol === 'https:') ? x.href : ''; } catch (e) { return ''; } };
const CONF = window.TIMTRO_CONFIG || {};
const API = String(CONF.API_BASE || '').replace(/\/$/, '');
const BACKEND = String(CONF.BACKEND_URL || '').replace(/\/$/, '') || location.origin;   // nơi chứa báo cáo / tiện ích
const NOT_LINKED = 'Giao diện chưa nối được tới backend (HTTP 404). Trên Vercel hãy đặt biến BACKEND_URL = địa chỉ Render rồi Redeploy (xem DEPLOY.md).';
let CFG = null, ME = null, map = null, marker = null, circle = null;
let place = null, units = [], allUnits = [], prefs = {}, jid = null, next = 0, pollTimer = null, resolveTimer = null, suggestTimer = null;

async function api(path, opts) {
  opts = opts || {};
  const init = { method: opts.method || 'GET', credentials: API ? 'include' : 'same-origin', headers: {} };
  if (opts.body !== undefined) { init.headers['Content-Type'] = 'application/json'; init.body = JSON.stringify(opts.body); }
  let r;
  try { r = await fetch(API + path, init); } catch (e) { throw new Error('Không kết nối được máy chủ. Hãy kiểm tra mạng hoặc thử lại sau ít phút.'); }
  if (r.status === 404 && path.indexOf('/api/') === 0 && !API) throw new Error(NOT_LINKED);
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
function setPlace(lat, lon, name, zoom, prov) {
  place = { lat: lat, lon: lon, name: name, prov: prov || '' };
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
    if (place.prov) body.hint_province = place.prov;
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

// ---- tìm địa điểm: cache phía client + Photon/backend; KHÔNG gọi Nominatim công cộng theo từng phím gõ (tuân thủ chính sách OSM).
const VN_BBOX = '102.1,8.1,109.6,23.5';
const GEO_CACHE = new Map();
function provFromDisplay(display) {
  const parts = String(display || '').split(',').map(x => x.trim()).filter(x => x && !/^\d+$/.test(x) && !/^Việt Nam$/i.test(x));
  return parts.length > 1 ? parts[parts.length - 1] : '';
}
async function fetchJson(url, ms) {
  const ac = new AbortController(), t = setTimeout(() => ac.abort(), ms || 9000);
  try { const r = await fetch(url, { signal: ac.signal }); if (!r.ok) throw new Error('HTTP ' + r.status); return await r.json(); } finally { clearTimeout(t); }
}
const demoteProvince = list => list.sort((x, y) => (x.rank <= 12 ? 1 : 0) - (y.rank <= 12 ? 1 : 0));
async function photonDirect(q) {
  const d = await fetchJson('https://photon.komoot.io/api/?limit=10&bbox=' + VN_BBOX + '&q=' + encodeURIComponent(q));
  const RK = { country: 4, state: 8, county: 12, city: 16, district: 18, locality: 20, street: 26, house: 30 };
  return demoteProvince((d.features || []).filter(f => f.geometry && (f.properties.countrycode || 'VN').toUpperCase() === 'VN').map(f => {
    const p = f.properties, seen = {}, parts = [];
    ['name', 'street', 'district', 'locality', 'city', 'county', 'state'].forEach(k => { const v = p[k]; if (v && !seen[v]) { seen[v] = 1; parts.push(v); } });
    return { name: p.name || p.street || q, display: parts.join(', '), lat: f.geometry.coordinates[1], lon: f.geometry.coordinates[0], rank: ['amenity', 'tourism', 'leisure', 'building', 'shop', 'office'].indexOf(p.osm_key) >= 0 ? 30 : (RK[p.type] || 22) };
  })).slice(0, 8);
}
async function searchPlaces(q, allowBackend) {
  const key = q.trim().toLowerCase();
  if (GEO_CACHE.has(key)) return GEO_CACHE.get(key);
  let res = null;
  if (allowBackend) {
    try { const d = await api('/api/geo/search?q=' + encodeURIComponent(q)); res = d.results || []; } catch (e) { res = null; }
  }
  if (!res || !res.length) {
    res = await photonDirect(q);
  }
  if (res && res.length) {
    if (GEO_CACHE.size > 60) GEO_CACHE.delete(GEO_CACHE.keys().next().value);
    GEO_CACHE.set(key, res);
  }
  return res || [];
}
let searchSeq = 0, activeIdx = -1;
function showSuggest(html, results) { const ul = $('suggest'); ul.innerHTML = html; ul._r = results || []; ul.hidden = false; activeIdx = -1; }
async function doSearch(explicit) {
  const q = $('q').value.trim(), seq = ++searchSeq;
  if (q.length < 3) { $('suggest').hidden = true; $('q').parentNode.classList.remove('loading'); return; }
  $('q').parentNode.classList.add('loading');
  try {
    // Gõ tự động chỉ dùng cache/Photon; chỉ khi người dùng nhấn Enter mới gọi backend (tránh autocomplete Nominatim).
    const res = await searchPlaces(q, !!explicit);
    if (seq !== searchSeq) return;
    showSuggest(res.map((r, i) => '<li data-i="' + i + '">' + esc(r.name) + '<small>' + esc(r.display) + '</small></li>').join('') ||
      '<li style="cursor:default">Không thấy kết quả. Thử nhấn Enter, gõ thêm tên thành phố, chọn trường ở "Chọn nhanh", hoặc bấm lên bản đồ.</li>', res);
  } catch (e) {
    if (seq !== searchSeq) return;
    showSuggest('<li style="cursor:default">Không tìm được lúc này (dịch vụ bản đồ bận). Bạn có thể <span class="retry" id="retrysearch">thử lại</span>, chọn trường ở "Chọn nhanh", hoặc bấm lên bản đồ.</li>', []);
  } finally { if (seq === searchSeq) $('q').parentNode.classList.remove('loading'); }
}
$('q').addEventListener('input', () => { clearTimeout(suggestTimer); suggestTimer = setTimeout(() => doSearch(false), 550); });
$('q').addEventListener('keydown', e => {
  const ul = $('suggest'), items = ul.querySelectorAll('li[data-i]');
  if (e.key === 'Enter' && (ul.hidden || !items.length)) { e.preventDefault(); clearTimeout(suggestTimer); doSearch(true); return; }
  if (!items.length || ul.hidden) return;
  if (e.key === 'ArrowDown' || e.key === 'ArrowUp') {
    e.preventDefault(); activeIdx = (activeIdx + (e.key === 'ArrowDown' ? 1 : -1) + items.length) % items.length;
    items.forEach((li, i) => li.classList.toggle('active', i === activeIdx));
  } else if (e.key === 'Enter') { e.preventDefault(); pickSuggest(items[activeIdx >= 0 ? activeIdx : 0]); } else if (e.key === 'Escape') ul.hidden = true;
});
function pickSuggest(li) {
  if (!li) return;
  const r = $('suggest')._r[+li.dataset.i]; if (!r) return;
  $('q').value = r.name; $('suggest').hidden = true;
  setPlace(r.lat, r.lon, r.name, 15, provFromDisplay(r.display));
}
$('suggest').addEventListener('click', e => {
  if (e.target.id === 'retrysearch') { doSearch(); return; }
  pickSuggest(e.target.closest('li[data-i]'));
});
document.addEventListener('click', e => { if (!e.target.closest('.searchbox')) $('suggest').hidden = true; });

// ---- chọn nhanh trường (không cần mạng bản đồ) + vị trí hiện tại
const PRESETS = [
  ['ĐH Bách khoa Hà Nội', 21.0054, 105.8431, 'Hà Nội'], ['ĐH Kinh tế Quốc dân', 21.0001, 105.8433, 'Hà Nội'], ['ĐH Khoa học Tự nhiên (ĐHQGHN)', 20.9958, 105.8044, 'Hà Nội'],
  ['ĐH Sư phạm Hà Nội', 21.0373, 105.7829, 'Hà Nội'], ['ĐH Thương mại', 21.0385, 105.7747, 'Hà Nội'], ['ĐH Y Hà Nội', 21.0033, 105.8305, 'Hà Nội'],
  ['ĐH Bách khoa TP.HCM', 10.7726, 106.6600, 'Thành phố Hồ Chí Minh'], ['ĐH Khoa học Tự nhiên TP.HCM', 10.7627, 106.6826, 'Thành phố Hồ Chí Minh'],
  ['ĐH Kinh tế TP.HCM (cơ sở A)', 10.7831, 106.6939, 'Thành phố Hồ Chí Minh'], ['ĐH Sư phạm TP.HCM', 10.7619, 106.6820, 'Thành phố Hồ Chí Minh'],
  ['ĐH Tôn Đức Thắng', 10.7326, 106.6996, 'Thành phố Hồ Chí Minh'], ['ĐHQG TP.HCM (Thủ Đức)', 10.8700, 106.8030, 'Thành phố Hồ Chí Minh'],
  ['ĐH Cần Thơ', 10.0296, 105.7705, 'Cần Thơ'], ['ĐH Bách khoa Đà Nẵng', 16.0738, 108.1498, 'Đà Nẵng'], ['ĐH Huế', 16.4637, 107.5909, 'Thừa Thiên Huế'],
  ['ĐH Vinh', 18.6580, 105.6921, 'Nghệ An'], ['ĐH Nha Trang', 12.2686, 109.2046, 'Khánh Hòa']];
function renderQuick() { $('quick').innerHTML = PRESETS.map((p, i) => '<span class="chip" data-i="' + i + '">' + esc(p[0]) + '</span>').join(''); }
$('quick').addEventListener('click', e => {
  const c = e.target.closest('.chip[data-i]'); if (!c) return;
  const p = PRESETS[+c.dataset.i]; $('q').value = p[0]; $('suggest').hidden = true; setPlace(p[1], p[2], p[0], 15, p[3]);
});
$('geoloc').addEventListener('click', () => {
  if (!navigator.geolocation) { $('placeinfo').textContent = 'Trình duyệt không hỗ trợ lấy vị trí.'; return; }
  $('placeinfo').textContent = 'Đang lấy vị trí của bạn…';
  navigator.geolocation.getCurrentPosition(pos => setPlace(pos.coords.latitude, pos.coords.longitude, 'Vị trí của tôi', 15),
    () => { $('placeinfo').textContent = 'Không lấy được vị trí (bạn có thể đã từ chối quyền). Hãy chọn trường hoặc bấm lên bản đồ.'; }, { enableHighAccuracy: false, timeout: 10000 });
});


// ---- "Lấy bài Facebook": chạy TRONG trình duyệt của bạn trên trang Facebook (dấu trang hoặc Console). Không gửi gì đi đâu: chỉ sao chép chữ + link vào clipboard.
function ttGrabFacebook() {
  var TIME = /^(\d+\s*(giây|phút|giờ|ngày|tuần|tháng|năm|min|mins|hrs|hr|days|day|wk|s|m|h|d|w|y)(?![\p{L}\d])|vừa xong|hôm qua|hôm nay|thứ\s|chủ nhật|just now|yesterday)/iu;
  var NOISE = /^(thích|bình luận|chia sẻ|gửi|phù hợp nhất|xem thêm|viết bình luận…?|trả lời|like|comment|share|reply|see more)$/i;
  var pageGid = ((location.pathname.match(/\/groups\/([^\/]+)/) || [])[1]) || '';
  function pathOf(href) { try { return new URL(href); } catch (e) { try { return new URL(href, 'https://www.facebook.com'); } catch (e2) { return null; } } }
  function isPost(href) {
    var u = pathOf(href); if (!u || !/(^|\.)facebook\.com$/.test(u.hostname)) return false;
    var p = u.pathname.replace(/\/{2,}/g, '/');
    if (/^\/(search|hashtag|watch|marketplace|events|help|policies|login|ads|reel)(\/|$)/i.test(p)) return false;
    if (/^\/groups\/[^\/]+\/(posts|permalink)\/[\w-]{6,}/i.test(p)) return true;
    if (/^\/(?!groups\/)[^\/]+\/posts\/[\w-]{6,}/i.test(p)) return true;
    if (/^\/share\/[pv]\//i.test(p)) return true;
    return /^\/(permalink|story)\.php$/.test(p) && !!u.searchParams.get('story_fbid');
  }
  function cleanPost(href) {
    var u = pathOf(href), m;
    if (!u) return '';
    var p = u.pathname.replace(/\/{2,}/g, '/');
    if ((m = p.match(/^(\/groups\/[^\/]+\/(?:posts|permalink)\/[\w-]{6,})/i)) || (m = p.match(/^(\/(?!groups\/)[^\/]+\/posts\/[\w-]{6,})/i)) || (m = p.match(/^(\/share\/[pv]\/[\w-]+)/i)))
      return 'https://www.facebook.com' + m[1] + '/';
    var sid = u.searchParams.get('story_fbid');
    return sid ? 'https://www.facebook.com' + p + '?story_fbid=' + sid + (u.searchParams.get('id') ? '&id=' + u.searchParams.get('id') : '') : '';
  }
  function photoLink(href, gid) {
    var u = pathOf(href); if (!u) return '';
    var set = u.searchParams.get('set') || '', fb = u.searchParams.get('fbid') || '', m = set.match(/^(?:gm|pcb)\.(\d{6,})/);
    if (m && gid) return 'https://www.facebook.com/groups/' + gid + '/posts/' + m[1] + '/';
    return /^\d+$/.test(fb) ? 'https://www.facebook.com/photo/?fbid=' + fb : '';
  }
  var all = Array.prototype.slice.call(document.querySelectorAll('div[role="article"]'));
  var arts = all.filter(function (a) { return !(a.parentElement && a.parentElement.closest('div[role="article"]')); });   // chỉ bài gốc, không lấy bình luận lồng
  var out = [], seen = {};
  arts.forEach(function (art) {
    var anchors = Array.prototype.slice.call(art.querySelectorAll('a[href]')).filter(function (a) { var r = a.closest('div[role="article"]'); return !r || r === art; });
    anchors.forEach(function (a) {      // Facebook chỉ gắn link thật vào mốc thời gian khi rê chuột
      var t = (a.innerText || a.getAttribute('aria-label') || '').trim();
      if (t && t.length <= 26 && TIME.test(t)) ['mouseover', 'mousemove', 'focus'].forEach(function (ev) { try { a.dispatchEvent(new MouseEvent(ev, { bubbles: true, cancelable: true, view: window })); } catch (e) { /* bỏ qua */ } });
    });
    var link = '';
    anchors.some(function (a) { if (isPost(a.href) && !/[?&](reply_)?comment_id=/.test(a.href)) { link = cleanPost(a.href); return !!link; } return false; });
    if (!link) {
      var gaa = anchors.filter(function (a) { return /\/groups\/[^\/?#]+/.test(a.href); })[0];
      var gid = ((gaa && gaa.href.match(/\/groups\/([^\/?#]+)/)) || [])[1] || pageGid;
      anchors.some(function (a) { if (a.querySelector('img') && /\/photo/.test(a.href)) { link = photoLink(a.href, gid); return !!link; } return false; });
    }
    var msg = art.querySelector('[data-ad-rendering-role="story_message"], [data-ad-comet-preview="message"], [data-ad-preview="message"]');
    var text = msg ? msg.innerText : '';
    if (!text) { var cl = art.cloneNode(true); Array.prototype.forEach.call(cl.querySelectorAll('div[role="article"]'), function (n) { n.remove(); }); text = cl.textContent || ''; }
    text = text.split(/\n+/).map(function (l) { return l.trim(); }).filter(function (l) { return l && !NOISE.test(l); }).join('\n').slice(0, 3000);
    var key = text.replace(/\s+/g, ' ').slice(0, 80);
    if (text.length < 20 || seen[key]) return;
    seen[key] = 1; out.push(text + (link ? '\n' + link : ''));
  });
  var res = out.join('\n---\n');
  window.__ttGrabbed = res;
  function toast(msg) {
    var d = document.createElement('div');
    d.textContent = msg; d.style.cssText = 'position:fixed;z-index:2147483647;top:16px;right:16px;max-width:340px;background:#14202f;color:#fff;padding:12px 16px;border-radius:12px;font:14px/1.4 system-ui,sans-serif;box-shadow:0 8px 30px rgba(0,0,0,.35)';
    document.body.appendChild(d); setTimeout(function () { d.remove(); }, 7000);
  }
  function fallbackCopy() {
    try { var ta = document.createElement('textarea'); ta.value = res; ta.style.cssText = 'position:fixed;opacity:0'; document.body.appendChild(ta); ta.select(); var ok = document.execCommand('copy'); ta.remove(); return ok; } catch (e) { return false; }
  }
  var done = function (ok) {
    toast(!out.length ? 'Không thấy bài nào trên trang này. Hãy cuộn để bài hiện ra rồi bấm lại.' :
      ok ? 'Đã sao chép ' + out.length + ' bài. Quay lại Tìm Trọ và dán vào ô "Dán bài Facebook".' : 'Tìm được ' + out.length + ' bài nhưng trình duyệt chặn sao chép. Mở Console (F12) và gõ copy(__ttGrabbed).');
  };
  if (!out.length) { done(false); return res; }
  if (navigator.clipboard && navigator.clipboard.writeText) navigator.clipboard.writeText(res).then(function () { done(true); }, function () { done(fallbackCopy()); }); else done(fallbackCopy());
  return res;
}
function grabSource() { return '(' + ttGrabFacebook.toString() + ')();'; }
$('grablink').href = 'javascript:' + encodeURIComponent(grabSource());
$('grablink').addEventListener('click', e => { e.preventDefault(); alert('Hãy KÉO nút này lên thanh dấu trang của trình duyệt, rồi bấm nó khi đang mở Facebook (không bấm tại trang này).'); });
$('grabcopy').addEventListener('click', async () => {
  try { await navigator.clipboard.writeText(grabSource()); $('grabmsg').textContent = ' Đã sao chép mã. Mở Facebook, nhấn F12 → Console, dán mã rồi Enter.'; }
  catch (e) { $('grabmsg').textContent = ' Trình duyệt chặn sao chép tự động.'; }
});

// ---- nhớ cài đặt (không lưu bài dán, không lưu Facebook): mở lại là có sẵn
const LS_KEY = 'timtro.form.v1', SAVE_IDS = ['pmin', 'pmax', 'maxbai', 'maxbai_c', 'kw', 'age', 'mins', 'radius'], SAVE_CHECKS = ['cmt', 'img', 'seek'];
let saveTimer = null;
function saveState() {
  clearTimeout(saveTimer);
  saveTimer = setTimeout(() => {
    try {
      const st = { ids: {}, checks: {}, prefs: prefs, place: place && { lat: place.lat, lon: place.lon, name: place.name, prov: place.prov },
        mode: (document.querySelector('input[name=mode]:checked') || {}).value, loai: Array.from(document.querySelectorAll('#loaihinh input')).map(x => [x.value, x.checked]),
        sites: Array.from(document.querySelectorAll('#sites input')).map(x => [x.dataset.s, x.checked]) };
      SAVE_IDS.forEach(id => { st.ids[id] = $(id).value; }); SAVE_CHECKS.forEach(id => { st.checks[id] = $(id).checked; });
      localStorage.setItem(LS_KEY, JSON.stringify(st));
    } catch (e) { /* bộ nhớ trình duyệt bị chặn: bỏ qua */ }
  }, 300);
}
function restoreState() {
  let st; try { st = JSON.parse(localStorage.getItem(LS_KEY) || 'null'); } catch (e) { st = null; }
  if (!st) return;
  try {
    Object.keys(st.ids || {}).forEach(id => { if ($(id)) $(id).value = st.ids[id]; });
    if ($('maxbai').value === 'custom') $('maxbai_c').style.display = '';
    Object.keys(st.checks || {}).forEach(id => { if ($(id)) $(id).checked = st.checks[id]; });
    $('radlabel').textContent = radius() + ' km';
    if (st.mode) { const m = document.querySelector('input[name=mode][value="' + st.mode + '"]'); if (m) m.checked = true; }
    (st.loai || []).forEach(([v, on]) => { const i = document.querySelector('#loaihinh input[value="' + v + '"]'); if (i) { i.checked = on; i.parentNode.classList.toggle('on', on); } });
    (st.sites || []).forEach(([s, on]) => { const i = document.querySelector('#sites input[data-s="' + s + '"]'); if (i) i.checked = on; });
    prefs = st.prefs || {}; renderPrefs(false);
    if (st.place && st.place.lat) { $('q').value = st.place.name; setPlace(st.place.lat, st.place.lon, st.place.name, 15, st.place.prov); }
  } catch (e) { /* dữ liệu cũ không hợp: bỏ qua */ }
}
$('view-form').addEventListener('input', saveState);
$('view-form').addEventListener('change', saveState);
$('view-form').addEventListener('click', saveState);

// ------------------------------------------------------------------ form
const PREFS = [['khep_kin', 'Khép kín (WC riêng)'], ['gac_xep', 'Gác xép'], ['dieu_hoa', 'Điều hòa'], ['nong_lanh', 'Nóng lạnh'],
  ['gio_tu_do', 'Giờ giấc tự do'], ['khong_chung_chu', 'Không chung chủ'], ['nuoi_thu', 'Nuôi thú cưng'], ['de_xe', 'Chỗ để xe'],
  ['may_giat', 'Máy giặt'], ['ban_cong', 'Ban công'], ['bep', 'Bếp / nấu ăn'], ['thang_may', 'Thang máy'], ['noi_that', 'Đủ đồ nội thất']];
function renderPrefs(all) {
  $('prefs').innerHTML = PREFS.slice(0, all ? PREFS.length : 8).map(p => {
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
  updateSummary();
});

function updateSummary() {
  const f = n => String(n).replace('.', ',');
  $('sumplace').textContent = place ? place.name + ' · ' + radius() + ' km' : 'Chưa chọn vị trí';
  $('start').disabled = !place; $('start').textContent = place ? 'Bắt đầu tìm' : 'Chọn vị trí để bắt đầu';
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
    const lk = safeUrl(r.link);
    const d = document.createElement('div'); d.className = 'item';
    d.innerHTML = '<b>' + esc(r.gia) + ' đ</b><span>' + (lk ? '<a target="_blank" rel="noopener noreferrer" href="' + esc(lk) + '">' : '') + esc(r.noi || r.dia_chi || '') + (lk ? '</a>' : '') + (r.m2 ? ' · ' + esc(r.m2) + ' m²' : '') + ' <small>(' + esc(r.nguon === 'Facebook' ? (r.nhom || 'Facebook') : r.nguon) + ')</small></span><span class="sc">' + (r.diem == null ? '' : esc(r.diem)) + '</span>';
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
  const el = $('srv'), wake = $('wake'); let slow = setTimeout(() => { wake.hidden = false; }, 2500);
  for (let i = 0; i < 40; i++) {
    try {
      const r = await fetch(API + '/api/health', { cache: 'no-store' });
      if (r.ok) { clearTimeout(slow); wake.hidden = true; el.textContent = 'Máy chủ sẵn sàng'; el.className = 'srv up'; return true; }
      if (r.status === 404 || (r.status === 503 && (r.headers.get('content-type') || '').indexOf('json') >= 0)) {      // lỗi cấu hình, không phải đang khởi động
        let msg = NOT_LINKED; try { const j = await r.json(); if (j.detail) msg = j.detail; } catch (e) { /* giữ thông báo mặc định */ }
        clearTimeout(slow); wake.hidden = false; wake.textContent = msg; wake.style.background = 'var(--bad-soft)'; wake.style.color = 'var(--bad)';
        el.textContent = 'Chưa nối backend'; el.className = 'srv down'; return false;
      }
    } catch (e) { /* máy chủ đang khởi động hoặc mạng chập chờn */ }
    el.textContent = 'Đang khởi động…'; el.className = 'srv';
    await new Promise(r => setTimeout(r, 3000));
  }
  clearTimeout(slow); el.textContent = 'Không kết nối được'; el.className = 'srv down'; return false;
}
// Cấu hình mặc định để giao diện hiện tức thì (< 2s) ngay cả khi backend đang ngủ
const DEFAULT_CFG = {
  map: { tile_url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', attribution: '© OpenStreetMap', provider: 'nominatim' },
  tiles: [
    { url: 'https://tile.openstreetmap.org/{z}/{x}/{y}.png', attribution: '© OpenStreetMap', subdomains: 'abc' },
    { url: 'https://{s}.basemaps.cartocdn.com/rastertiles/voyager/{z}/{x}/{y}{r}.png', attribution: '© OpenStreetMap © CARTO', subdomains: 'abcd' }
  ],
  fb_server_enabled: false,
  save_images_web: false,
  sites: [
    { id: 'phongtro.vn', verified: true, note: 'web đăng tin trọ chuyên biệt' },
    { id: 'muaban.net', verified: true, note: 'rao vặt lớn, có ngày đăng và nhãn tin hết hạn' },
    { id: 'guland.vn', verified: true, note: 'tổng hợp tin bất động sản' },
    { id: 'nhatot.com', verified: false, note: 'thường chặn bot (403) — nếu bị chặn sẽ tự bỏ qua' },
    { id: 'batdongsan.com.vn', verified: false, note: 'thường chặn bot — nếu bị chặn sẽ tự bỏ qua' }
  ]
};
function applyFeatureFlags() {
  if (!CFG) return;
  const fbbox = $('fbbox');
  if (fbbox && CFG.fb_server_enabled === false) {
    fbbox.hidden = true;
    const fbon = $('fbon'); if (fbon) fbon.checked = false;
  }
  const img = $('img');
  if (img && CFG.save_images_web === false) img.checked = false;
}
async function init() {
  // 1) Dựng giao diện NGAY LẬP TỨC, không chặn bởi /api/health (đảm bảo <= 2s kể cả khi Render ngủ)
  CFG = DEFAULT_CFG;
  renderSites(); renderPrefs(false); renderQuick(); initMap(); restoreState();
  $('guidelink').href = guideHref(); $('guidenav').href = guideHref();
  applyFeatureFlags(); updateSummary();
  // 2) Kết nối backend nền
  try {
    const ok = await health();
    if (!ok) return;
    CFG = await api('/api/config');
    if (CFG.need_code) { $('unlock').hidden = false; return; }
    renderSites(); restoreState(); applyFeatureFlags(); updateSummary();
    await refreshMe();
    if (ME.active_job) startRun(ME.active_job);
  } catch (e) { $('mapnote').textContent = 'Máy chủ chưa sẵn sàng: ' + e.message; }
}
window.__timtro = { grab: ttGrabFacebook, setPlace: setPlace, get state() { return { place: place, units: units, jid: jid }; } };
init();
})();
