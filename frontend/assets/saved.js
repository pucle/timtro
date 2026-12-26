/* Tìm Trọ — Quản lý tin đã lưu, ô dán bài chạy offline trên trình duyệt, so sánh 2–4 tin, xuất/nhập JSON & CSV an toàn.
 * 100% JS thuần, không thư viện ngoài, không dùng innerHTML với dữ liệu người dùng/tin đăng. */
(function () {
'use strict';

const STORE_KEY = 'timtro.saved.v2';
const SEEN_KEY = 'timtro.lastSeen.v1';
const THEME_KEY = 'timtro.theme.v1';
const STATUSES = [
  ['chua_goi', 'Chưa gọi'],
  ['da_goi', 'Đã gọi'],
  ['hen_xem', 'Hẹn xem'],
  ['loai', 'Loại'],
];
const STATUS_LABEL = Object.fromEntries(STATUSES);
const CORE_AMEN = [
  ['khep_kin', 'Khép kín', /khep kin|vskk|wc rieng|ve sinh rieng|nvs rieng|vs rieng/, /ve sinh chung|\bvsc\b|wc chung|vs chung/],
  ['gac_xep', 'Gác xép', /gac xep|gac lung|co gac|\bgac\b/, /khong\s*(?:co\s*)?gac|ko\s*(?:co\s*)?gac/],
  ['dieu_hoa', 'Điều hòa', /dieu hoa|may lanh/, /khong\s*(?:co\s*)?dieu hoa|khong may lanh|chi co quat/],
  ['nong_lanh', 'Nóng lạnh', /nong lanh|binh nuoc nong|nuoc nong/, /khong\s*(?:co\s*)?nong lanh/],
  ['gio_tu_do', 'Giờ tự do', /gio giac tu do|gio tu do|tu do gio giac|ra vao tu do|24\/24/, /gio (?:gioi nghiem|dong cua)|dong cua luc|khong tu do/],
  ['khong_chung_chu', 'Không chung chủ', /(?:khong|ko|k|0)\s*(?:o\s*)?chung\s*chu/, null],
  ['nuoi_thu', 'Nuôi thú', /(?:cho|duoc|nhan|thoai mai)\s*nuoi\s*(?:thu|pet|cho|meo)|nuoi\s*(?:thu cung|cho meo|meo)|pet\s*(?:ok|duoc)/, /khong\s*(?:cho\s*)?nuoi\s*(?:thu|pet|cho|meo)|cam\s*(?:nuoi\s*)?(?:thu|pet|cho|meo)|no\s*pet/],
  ['de_xe', 'Chỗ để xe', /cho de xe|de xe|bai xe|gui xe/, /het cho (?:de|gui) xe|khong (?:co )?cho de xe/],
];

const $ = id => document.getElementById(id);
const el = (tag, attrs, ...children) => {
  const n = document.createElement(tag);
  if (attrs) {
    Object.keys(attrs).forEach(k => {
      const v = attrs[k];
      if (v == null || v === false) return;
      if (k === 'class') n.className = v;
      else if (k === 'text') n.textContent = v;
      else if (k.startsWith('on') && typeof v === 'function') n.addEventListener(k.slice(2), v);
      else if (k === 'checked' || k === 'disabled' || k === 'hidden' || k === 'selected') n[k] = !!v;
      else n.setAttribute(k, String(v));
    });
  }
  children.forEach(c => {
    if (c == null || c === false) return;
    n.appendChild(typeof c === 'string' || typeof c === 'number' ? document.createTextNode(String(c)) : c);
  });
  return n;
};
const safeUrl = u => {
  const s = String(u || '').trim();
  try { const x = new URL(s); return (x.protocol === 'http:' || x.protocol === 'https:') ? x.href : ''; }
  catch (e) { return ''; }
};
const csvSafe = v => {
  const s = v == null ? '' : String(v);
  return (s && /^[=+\-@\t\r]/.test(s)) ? "'" + s : s;
};
const fmtVnd = n => {
  const v = Number(n) || 0;
  return v ? String(Math.round(v)).replace(/\B(?=(\d{3})+(?!\d))/g, '.') : '';
};
const norm = s => String(s || '').toLowerCase().replace(/đ/g, 'd').normalize('NFD').replace(/[\u0300-\u036f]/g, '');

// ---------------- Lưu trữ localStorage ----------------
function loadSaved() {
  try {
    const raw = JSON.parse(localStorage.getItem(STORE_KEY) || '[]');
    return Array.isArray(raw) ? raw : [];
  } catch (e) { return []; }
}
function saveAll(list) {
  try {
    localStorage.setItem(STORE_KEY, JSON.stringify(list));
    return true;
  } catch (e) {
    alert('Không lưu được vào trình duyệt (bộ nhớ đầy hoặc đang bị chặn). Hãy xuất JSON để sao lưu.');
    return false;
  }
}
function loadLastSeen() {
  const n = Number(localStorage.getItem(SEEN_KEY) || '0');
  return isFinite(n) ? n : 0;
}
function touchLastSeen() {
  try { localStorage.setItem(SEEN_KEY, String(Date.now())); } catch (e) {}
}
function itemIdOf(it) {
  if (it.id) return String(it.id);
  const lk = safeUrl(it.link);
  if (lk) return 'url:' + lk;
  const sig = norm((it.dia_chi || '') + '|' + (it.sdt || '') + '|' + (it.gia_so || '') + '|' + (it.noi_dung || '').slice(0, 60));
  return 'sig:' + sig.slice(0, 80);
}

// ---------------- Parser offline chạy hoàn toàn ở trình duyệt ----------------
function parsePriceOffline(text) {
  const t = String(text || '').toLowerCase();
  const m1 = t.match(/(\d+(?:[.,]\d+)?)\s*(?:triệu|trieu|tr|m)(?:\s*(\d{1,2}))?(?![a-zà-ỹ0-9²2])/);
  if (m1) {
    let v = parseFloat(m1[1].replace(',', '.')) * 1_000_000;
    if (m1[2]) v += parseFloat(m1[2]) * (m1[2].length === 1 ? 100_000 : 10_000);
    if (v >= 500_000 && v <= 50_000_000) return Math.round(v);
  }
  const m2 = t.match(/(\d{1,2})[.,](\d{3})[.,](\d{3})\s*(?:đ|vnd|vnđ|d)?/);
  if (m2) {
    const v = parseInt(m2[1] + m2[2] + m2[3], 10);
    if (v >= 500_000 && v <= 50_000_000) return v;
  }
  const m3 = t.match(/(\d{3,4})\s*k(?![a-zà-ỹ])/);
  if (m3) {
    const v = parseInt(m3[1], 10) * 1000;
    if (v >= 500_000 && v <= 5_000_000) return v;
  }
  return 0;
}
function parseAreaOffline(text) {
  const m = String(text || '').match(/(\d{1,3}(?:[.,]\d)?)\s*(?:m2|m²|mét vuông|met vuong)/i);
  if (!m) return null;
  const v = parseFloat(m[1].replace(',', '.'));
  return (v >= 6 && v <= 300) ? v : null;
}
function parsePhoneOffline(text) {
  const m = String(text || '').match(/(?:\+?84|0)[\s.\-]?\d(?:[\s.\-]?\d){8,9}/);
  if (!m) return '';
  let d = m[0].replace(/\D/g, '');
  if (d.startsWith('84')) d = '0' + d.slice(2);
  return (d.length === 10 || d.length === 11) ? d : '';
}
function parseAddrOffline(text) {
  const lines = String(text || '').split(/\n+/).map(l => l.trim()).filter(Boolean);
  const m1 = String(text || '').match(/(?:địa chỉ|đ\/c|vị trí)\s*[:：\-–]\s*([^\n]{5,110})/i);
  if (m1) return m1[1].trim();
  const m2 = String(text || '').match(/(?:ngõ|ngách|hẻm|số)\s*\d+[^\n,;]{0,60}/i);
  if (m2) return m2[0].trim();
  return lines.find(l => /(phường|quận|đường|phố|ngõ|hẻm)/i.test(l) && l.length <= 90) || '';
}
function parseAmenitiesOffline(text) {
  const low = norm(text);
  const out = {};
  CORE_AMEN.forEach(([k, , posRx, negRx]) => {
    if (k === 'khong_chung_chu') {
      if (posRx.test(low)) out[k] = 'co';
      else if (/chung\s*chu/.test(low)) out[k] = 'khong';
      else out[k] = 'chua_ro';
      return;
    }
    const isPos = posRx.test(low);
    const isNeg = negRx ? negRx.test(low) : false;
    out[k] = isPos && !isNeg ? 'co' : (isNeg ? 'khong' : 'chua_ro');
  });
  return out;
}
function parseRiskOffline(text) {
  const low = norm(text);
  const cb = [];
  if (/(chuyen khoan|chuyen coc|dat coc|coc giu cho|coc truoc).{0,40}(truoc|giu cho|chua xem|khong can xem)|coc online/.test(low)) {
    cb.push('Có chữ đòi cọc/chuyển khoản trước khi xem — cần kiểm tra kỹ');
  }
  return cb;
}
function parseBlocksOffline(raw) {
  const txt = String(raw || '').replace(/\r/g, '').slice(0, 60000);
  const parts = ('\n' + txt + '\n').split(/\n[ \t]*(?:-{3,}|={3,}|_{3,}|\*{3,})[ \t]*\n|\n[ \t]*\n[ \t]*\n+/);
  const urlRx = /https?:\/\/[^\s<>"')\]]+/g;
  const out = [];
  for (const part of parts) {
    const clean = part.trim();
    if (!clean) continue;
    const urls = clean.match(urlRx) || [];
    const body = clean.replace(urlRx, ' ').replace(/[ \t]+/g, ' ').trim();
    if (body.length < 10) continue;
    const link = safeUrl(urls[0] || '');
    const gia_so = parsePriceOffline(body);
    out.push({
      id: 'paste:' + Date.now() + ':' + out.length + ':' + Math.random().toString(36).slice(2, 6),
      nguon: link && /facebook\.com/i.test(link) ? 'Facebook (dán tay)' : 'Dán tay',
      gia_so: gia_so,
      gia: gia_so ? fmtVnd(gia_so) : 'chưa rõ',
      m2: parseAreaOffline(body),
      dia_chi: parseAddrOffline(body),
      sdt: parsePhoneOffline(body),
      link: link,
      noi_dung: body.slice(0, 500),
      tien_ich_tt: parseAmenitiesOffline(body),
      canh_bao: parseRiskOffline(body),
      trang_thai: 'chua_goi',
      ghi_chu: '',
      an: false,
      saved_at: Date.now(),
    });
    if (out.length >= 60) break;
  }
  return out;
}

// ---------------- Trạng thái UI ----------------
const PAGE_SIZE = 30;
let savedList = loadSaved();
let compareSet = new Set();
let pendingParsed = [];
let visibleLimit = PAGE_SIZE;
let filterTimer = null;
const lastSeenBefore = loadLastSeen();

function upsertSaved(item) {
  const id = itemIdOf(item);
  const idx = savedList.findIndex(x => itemIdOf(x) === id);
  if (idx >= 0) {
    const prev = savedList[idx];
    const oldPrice = prev.gia_so || 0;
    const newPrice = item.gia_so || oldPrice;
    savedList[idx] = Object.assign({}, prev, {
      gia_so: newPrice,
      gia: newPrice ? fmtVnd(newPrice) : (item.gia || prev.gia || 'chưa rõ'),
      gia_cu: (oldPrice && newPrice && oldPrice !== newPrice) ? oldPrice : prev.gia_cu,
      doi_gia: (oldPrice && newPrice && oldPrice !== newPrice) ? true : prev.doi_gia,
      dia_chi: item.dia_chi || prev.dia_chi || '',
      sdt: item.sdt || prev.sdt || '',
      m2: item.m2 || prev.m2 || null,
      link: safeUrl(item.link || prev.link),
      updated_at: Date.now(),
    });
  } else {
    savedList.unshift(Object.assign({}, item, {
      id: id,
      trang_thai: item.trang_thai || 'chua_goi',
      ghi_chu: item.ghi_chu || '',
      an: !!item.an,
      saved_at: item.saved_at || Date.now(),
      updated_at: Date.now(),
    }));
  }
  saveAll(savedList);
  updateSavedBadge();
  renderSavedList();
}

function updateSavedBadge() {
  const b = $('savedcount');
  if (b) b.textContent = String(savedList.filter(x => !x.an).length);
}

// ---------------- Render danh sách đã lưu ----------------
function filteredSaved() {
  const q = norm(($('sv_q') || {}).value || '');
  const st = ($('sv_status') || {}).value || '';
  const src = ($('sv_src') || {}).value || '';
  const maxP = (parseFloat(($('sv_pmax') || {}).value) || 0) * 1_000_000;
  const showHidden = !!($('sv_hidden') || {}).checked;
  return savedList.filter(x => {
    if (!showHidden && x.an) return false;
    if (st && x.trang_thai !== st) return false;
    if (src && x.nguon !== src) return false;
    if (maxP && x.gia_so && x.gia_so > maxP) return false;
    if (q) {
      const hay = norm([x.dia_chi, x.noi_dung, x.sdt, x.ghi_chu, x.nguon, x.gia].join(' '));
      if (!hay.includes(q)) return false;
    }
    return true;
  });
}

function renderSavedSources() {
  const sel = $('sv_src');
  if (!sel) return;
  const cur = sel.value;
  const srcs = Array.from(new Set(savedList.map(x => x.nguon || 'Dán tay')));
  sel.textContent = '';
  sel.appendChild(el('option', { value: '', text: 'Mọi nguồn' }));
  srcs.forEach(s => sel.appendChild(el('option', { value: s, text: s, selected: s === cur })));
}

function renderSavedList() {
  const wrap = $('sv_list');
  if (!wrap) return;
  renderSavedSources();
  const rows = filteredSaved();
  const shown = rows.slice(0, visibleLimit);
  const sum = $('sv_summary');
  if (sum) sum.textContent = `Hiển thị ${shown.length} / ${rows.length} tin khớp (${savedList.length} tin đã lưu) · Đang chọn so sánh: ${compareSet.size}/4`;
  wrap.textContent = '';
  if (!rows.length) {
    wrap.appendChild(el('div', { class: 'empty-box', text: savedList.length ? 'Không có tin nào khớp bộ lọc hiện tại.' : 'Chưa có tin đã lưu. Bạn có thể bấm "Lưu" ở kết quả quét hoặc dán bài vào ô phía trên (hoạt động ngay cả khi máy chủ đang ngủ).' }));
    return;
  }
  shown.forEach(it => {
    const isNew = lastSeenBefore > 0 && (it.saved_at || 0) > lastSeenBefore;
    const lk = safeUrl(it.link);
    const id = itemIdOf(it);
    const card = el('article', { class: 'sv-card' + (it.an ? ' is-hidden' : '') });
    const head = el('div', { class: 'sv-head' },
      el('b', { class: 'sv-price', text: it.gia_so ? fmtVnd(it.gia_so) + ' đ' : 'chưa rõ giá' }),
      it.m2 ? el('span', { class: 'chip', text: it.m2 + ' m²' }) : null,
      (it.gia_so && it.m2) ? el('span', { class: 'chip', text: fmtVnd(it.gia_so / it.m2) + ' đ/m²' }) : null,
      el('span', { class: 'chip src', text: it.nguon || 'Dán tay' }),
      isNew ? el('span', { class: 'chip new-tag', text: 'Mới' }) : null,
      it.doi_gia ? el('span', { class: 'chip warn-tag', text: `Đổi giá (cũ ${fmtVnd(it.gia_cu)} đ)` }) : null,
      it.an ? el('span', { class: 'chip', text: 'Đã ẩn' }) : null
    );
    const meta = el('div', { class: 'sv-meta' },
      el('div', { text: 'Địa chỉ: ' + (it.dia_chi || 'chưa rõ') }),
      el('div', { text: 'SĐT: ' + (it.sdt || 'chưa rõ') })
    );
    const amen = el('div', { class: 'chips sv-amen' });
    const tt = it.tien_ich_tt || {};
    CORE_AMEN.forEach(([k, label]) => {
      const v = tt[k] || 'chua_ro';
      if (v === 'co') amen.appendChild(el('span', { class: 'chip ok-tag', text: '✓ ' + label }));
      else if (v === 'khong') amen.appendChild(el('span', { class: 'chip bad-tag', text: '✕ ' + label }));
    });
    const warns = (it.canh_bao || []).map(w => el('div', { class: 'warnbox', text: '⚠ ' + w }));
    const body = it.noi_dung ? el('p', { class: 'sv-body', text: it.noi_dung }) : null;
    const statusSel = el('select', { 'aria-label': 'Trạng thái liên hệ', onchange: e => {
      it.trang_thai = e.target.value; it.updated_at = Date.now(); saveAll(savedList);
    }});
    STATUSES.forEach(([v, lbl]) => statusSel.appendChild(el('option', { value: v, text: lbl, selected: (it.trang_thai || 'chua_goi') === v })));
    const noteIn = el('input', { type: 'text', class: 'grow', placeholder: 'Ghi chú cá nhân...', value: it.ghi_chu || '', 'aria-label': 'Ghi chú', onchange: e => {
      it.ghi_chu = e.target.value.slice(0, 300); it.updated_at = Date.now(); saveAll(savedList);
    }});
    const cmpChk = el('input', { type: 'checkbox', checked: compareSet.has(id), 'aria-label': 'Chọn để so sánh', onchange: e => {
      if (e.target.checked) {
        if (compareSet.size >= 4) { e.target.checked = false; alert('Chỉ chọn tối đa 4 tin để so sánh.'); return; }
        compareSet.add(id);
      } else compareSet.delete(id);
      renderSavedList();
      renderCompare();
    }});
    const actions = el('div', { class: 'row sv-actions' },
      el('label', { class: 'chip' }, cmpChk, ' So sánh'),
      statusSel,
      noteIn,
      lk ? el('a', { class: 'btn small ghost', href: lk, target: '_blank', rel: 'noopener noreferrer', text: 'Link gốc ↗' }) : null,
      el('button', { class: 'btn small ghost', type: 'button', text: 'Báo tin sai', onclick: () => {
        const reason = prompt('Ghi chú vì sao tin sai/hết phòng (lưu cục bộ để tránh gọi nhầm):', 'Đã hết phòng / sai giá');
        if (reason == null) return;
        it.ghi_chu = ('[Báo sai] ' + reason + (it.ghi_chu ? ' · ' + it.ghi_chu : '')).slice(0, 300);
        it.trang_thai = 'loai';
        saveAll(savedList);
        renderSavedList();
      }}),
      el('button', { class: 'btn small ghost', type: 'button', text: it.an ? 'Hiện lại' : 'Ẩn tin', onclick: () => {
        it.an = !it.an; saveAll(savedList); updateSavedBadge(); renderSavedList();
      }}),
      el('button', { class: 'btn small danger', type: 'button', text: 'Xóa', onclick: () => {
        if (!confirm('Xóa tin này khỏi danh sách đã lưu?')) return;
        savedList = savedList.filter(x => itemIdOf(x) !== id);
        compareSet.delete(id);
        saveAll(savedList); updateSavedBadge(); renderSavedList(); renderCompare();
      }})
    );
    card.appendChild(head);
    card.appendChild(meta);
    if (amen.childNodes.length) card.appendChild(amen);
    warns.forEach(w => card.appendChild(w));
    if (body) card.appendChild(body);
    card.appendChild(actions);
    wrap.appendChild(card);
  });
  if (rows.length > shown.length) {
    const rem = rows.length - shown.length;
    wrap.appendChild(el('div', { class: 'row', style: 'justify-content:center;margin-top:10px' },
      el('button', { id: 'sv_more', type: 'button', class: 'btn small ghost',
        text: `Xem thêm ${Math.min(PAGE_SIZE, rem)} tin (còn ${rem} tin)`,
        onclick: () => { visibleLimit += PAGE_SIZE; renderSavedList(); } })
    ));
  }
}

function renderCompare() {
  const box = $('sv_compare');
  if (!box) return;
  const items = savedList.filter(x => compareSet.has(itemIdOf(x)));
  if (items.length < 2) { box.hidden = true; box.textContent = ''; return; }
  box.hidden = false;
  box.textContent = '';
  box.appendChild(el('div', { class: 'row' },
    el('h3', { text: `So sánh ${items.length} tin`, class: 'grow' }),
    el('button', { class: 'btn small ghost', type: 'button', text: 'Bỏ chọn hết', onclick: () => { compareSet.clear(); renderSavedList(); renderCompare(); } })
  ));
  const tbl = el('table', { class: 'cmp-table' });
  const thead = el('thead', null, el('tr', null, el('th', { text: 'Tiêu chí' }), ...items.map((x, i) => el('th', { text: `Tin #${i + 1}` }))));
  const row = (label, fn) => el('tr', null, el('th', { text: label }), ...items.map(x => el('td', { text: fn(x) })));
  const tbody = el('tbody', null,
    row('Giá/tháng', x => x.gia_so ? fmtVnd(x.gia_so) + ' đ' : 'chưa rõ'),
    row('Diện tích', x => x.m2 ? x.m2 + ' m²' : 'chưa rõ'),
    row('Giá/m²', x => (x.gia_so && x.m2) ? fmtVnd(x.gia_so / x.m2) + ' đ/m²' : 'chưa rõ'),
    row('Địa chỉ', x => x.dia_chi || 'chưa rõ'),
    row('SĐT', x => x.sdt || 'chưa rõ'),
    row('Nguồn', x => x.nguon || 'Dán tay'),
    row('Trạng thái', x => STATUS_LABEL[x.trang_thai] || 'Chưa gọi'),
    ...CORE_AMEN.map(([k, lbl]) => row(lbl, x => {
      const v = (x.tien_ich_tt || {})[k];
      return v === 'co' ? 'Có' : v === 'khong' ? 'Không' : 'Chưa rõ';
    })),
    row('Cảnh báo', x => (x.canh_bao || []).length ? x.canh_bao.join('; ') : 'Không'),
    row('Ghi chú', x => x.ghi_chu || '—')
  );
  tbl.appendChild(thead);
  tbl.appendChild(tbody);
  box.appendChild(el('div', { class: 'table-scroll' }, tbl));
}

// ---------------- Xem trước & sửa trước khi lưu (Ô dán bài offline) ----------------
function renderPastePreview() {
  const box = $('op_preview');
  if (!box) return;
  box.textContent = '';
  if (!pendingParsed.length) { box.hidden = true; return; }
  box.hidden = false;
  box.appendChild(el('div', { class: 'row' },
    el('b', { text: `Đã tách ${pendingParsed.length} tin — kiểm tra/sửa trước khi lưu:`, class: 'grow' }),
    el('button', { class: 'btn small', type: 'button', text: 'Lưu tất cả vào danh sách', onclick: () => {
      pendingParsed.forEach(upsertSaved);
      pendingParsed = [];
      $('op_text').value = '';
      renderPastePreview();
    }}),
    el('button', { class: 'btn small ghost', type: 'button', text: 'Hủy', onclick: () => { pendingParsed = []; renderPastePreview(); } })
  ));
  pendingParsed.forEach((it, idx) => {
    const row = el('div', { class: 'op-item' },
      el('div', { class: 'row' },
        el('label', null, 'Giá (đ) ', el('input', { type: 'number', value: it.gia_so || '', placeholder: 'chưa rõ', style: 'width:130px', oninput: e => { it.gia_so = parseInt(e.target.value, 10) || 0; it.gia = it.gia_so ? fmtVnd(it.gia_so) : 'chưa rõ'; } })),
        el('label', null, 'm² ', el('input', { type: 'number', value: it.m2 || '', placeholder: 'chưa rõ', style: 'width:80px', oninput: e => { it.m2 = parseFloat(e.target.value) || null; } })),
        el('label', null, 'SĐT ', el('input', { type: 'text', value: it.sdt || '', placeholder: 'chưa rõ', style: 'width:130px', oninput: e => { it.sdt = e.target.value.trim(); } }))
      ),
      el('div', { class: 'row' },
        el('label', { class: 'grow' }, 'Địa chỉ ', el('input', { type: 'text', value: it.dia_chi || '', placeholder: 'chưa rõ', oninput: e => { it.dia_chi = e.target.value.trim(); } })),
        el('label', { class: 'grow' }, 'Link gốc ', el('input', { type: 'text', value: it.link || '', placeholder: 'https://...', oninput: e => { it.link = safeUrl(e.target.value); } }))
      ),
      el('div', { class: 'hint', text: it.noi_dung.slice(0, 180) + (it.noi_dung.length > 180 ? '…' : '') }),
      el('div', { class: 'row' },
        el('button', { class: 'btn small', type: 'button', text: 'Lưu tin này', onclick: () => {
          upsertSaved(it); pendingParsed.splice(idx, 1); renderPastePreview();
        }}),
        el('button', { class: 'btn small ghost', type: 'button', text: 'Bỏ qua', onclick: () => {
          pendingParsed.splice(idx, 1); renderPastePreview();
        }})
      )
    );
    box.appendChild(row);
  });
}

// ---------------- Xuất / Nhập JSON, Xuất CSV, In PDF, Chia sẻ bộ lọc ----------------
function downloadBlob(content, filename, mime) {
  const blob = new Blob([content], { type: mime });
  const url = URL.createObjectURL(blob);
  const a = document.createElement('a');
  a.href = url; a.download = filename;
  document.body.appendChild(a); a.click(); a.remove();
  setTimeout(() => URL.revokeObjectURL(url), 1000);
}
function exportJson() {
  downloadBlob(JSON.stringify({ version: 2, exported_at: new Date().toISOString(), items: savedList }, null, 2),
    'timtro-da-luu.json', 'application/json;charset=utf-8');
}
function exportCsv() {
  const cols = ['gia_so', 'm2', 'dia_chi', 'sdt', 'nguon', 'trang_thai', 'ghi_chu', 'link', 'canh_bao', 'noi_dung'];
  const header = ['Giá (đ)', 'm²', 'Địa chỉ', 'SĐT', 'Nguồn', 'Trạng thái', 'Ghi chú', 'Link gốc', 'Cảnh báo', 'Nội dung'];
  const escCsv = v => '"' + csvSafe(v).replace(/"/g, '""') + '"';
  const lines = [header.map(escCsv).join(',')];
  filteredSaved().forEach(it => {
    lines.push(cols.map(k => {
      let v = it[k];
      if (k === 'trang_thai') v = STATUS_LABEL[v] || 'Chưa gọi';
      if (k === 'canh_bao') v = (v || []).join('; ');
      if (k === 'link') v = safeUrl(v);
      return escCsv(v);
    }).join(','));
  });
  downloadBlob('\uFEFF' + lines.join('\r\n'), 'timtro-da-luu.csv', 'text/csv;charset=utf-8');
}
function importJsonFile(file) {
  if (!file) return;
  const r = new FileReader();
  r.onload = () => {
    try {
      const data = JSON.parse(String(r.result || '{}'));
      const items = Array.isArray(data) ? data : (Array.isArray(data.items) ? data.items : null);
      if (!items) throw new Error('Sai định dạng JSON');
      let added = 0;
      items.slice(0, 500).forEach(it => { if (it && typeof it === 'object') { upsertSaved(it); added++; } });
      alert(`Đã nhập ${added} tin vào trình duyệt.`);
    } catch (e) {
      alert('Không đọc được file JSON: ' + e.message);
    }
  };
  r.readAsText(file, 'utf-8');
}
function buildFilterShareUrl() {
  const params = new URLSearchParams();
  const get = id => ($(id) ? $(id).value : '');
  if (get('pmin')) params.set('pmin', get('pmin'));
  if (get('pmax')) params.set('pmax', get('pmax'));
  if (get('radius')) params.set('rad', get('radius'));
  if (get('maxbai')) params.set('n', get('maxbai'));
  const st = window.__timtro && window.__timtro.state;
  if (st && st.place && st.place.lat) {
    params.set('lat', Number(st.place.lat).toFixed(5));
    params.set('lon', Number(st.place.lon).toFixed(5));
    if (st.place.name) params.set('name', String(st.place.name).slice(0, 60));
  }
  const url = location.origin + location.pathname + '#filter=' + encodeURIComponent(params.toString());
  try {
    navigator.clipboard.writeText(url).then(() => alert('Đã sao chép link chỉ chứa bộ lọc (không kèm ghi chú hay dữ liệu cá nhân).'));
  } catch (e) {
    prompt('Link bộ lọc:', url);
  }
}
function applySharedFilterFromHash() {
  const m = location.hash.match(/#filter=([^&]+)/);
  if (!m) return;
  try {
    const p = new URLSearchParams(decodeURIComponent(m[1]));
    if (p.get('pmin') && $('pmin')) $('pmin').value = p.get('pmin');
    if (p.get('pmax') && $('pmax')) $('pmax').value = p.get('pmax');
    if (p.get('rad') && $('radius')) { $('radius').value = p.get('rad'); if ($('radlabel')) $('radlabel').textContent = p.get('rad') + ' km'; }
    if (p.get('n') && $('maxbai')) $('maxbai').value = p.get('n');
    const lat = parseFloat(p.get('lat')), lon = parseFloat(p.get('lon'));
    if (isFinite(lat) && isFinite(lon) && window.__timtro && window.__timtro.setPlace) {
      setTimeout(() => window.__timtro.setPlace(lat, lon, p.get('name') || 'Vị trí chia sẻ', 15), 100);
    }
  } catch (e) {}
}

// ---------------- Dark mode ----------------
function applyTheme(t) {
  if (t === 'dark' || t === 'light') document.documentElement.dataset.theme = t;
  else delete document.documentElement.dataset.theme;
  const b = $('themetoggle');
  if (b) b.textContent = document.documentElement.dataset.theme === 'dark' ? '☀ Sáng' : '☾ Tối';
}

// ---------------- Trang trạng thái nguồn ----------------
async function loadSourceStatus() {
  const box = $('status_body');
  if (!box) return;
  box.textContent = 'Đang kiểm tra trạng thái nguồn…';
  try {
    const r = await fetch('/api/ready', { cache: 'no-store' });
    const d = await r.json();
    box.textContent = '';
    box.appendChild(el('p', { text: `Hàng đợi: ${d.running || 0}/${d.max_jobs || 1} đang chạy · ${d.queued || 0}/${d.max_queue || 8} chờ · Cache: ${d.cache_items || 0} trang` }));
    box.appendChild(el('p', { text: `FB server: ${d.fb_server_enabled ? 'BẬT' : 'TẮT (an toàn)'} · Lưu ảnh nguồn: ${d.save_images_web ? 'BẬT' : 'TẮT'}` }));
    const cb = d.sources_cb || {};
    const keys = Object.keys(cb);
    if (!keys.length) box.appendChild(el('p', { class: 'hint', text: 'Chưa có lượt quét nào sau lần khởi động gần nhất.' }));
    else {
      const ul = el('ul');
      keys.forEach(h => {
        const s = cb[h];
        ul.appendChild(el('li', { text: `${h}: ${s.open ? 'TẠM NGẮT (' + s.reason + ', thử lại sau ' + s.retry_in + 's)' : 'Hoạt động bình thường'}` }));
      });
      box.appendChild(ul);
    }
  } catch (e) {
    box.textContent = 'Máy chủ đang ngủ hoặc mất kết nối. Bạn vẫn xem được tin đã lưu và dùng ô dán bài offline.';
  }
}

// ---------------- Chuyển view & gắn sự kiện ----------------
function showSaved(on) {
  ['form', 'run', 'done'].forEach(v => { if ($('view-' + v)) $('view-' + v).hidden = on; });
  if ($('view-saved')) $('view-saved').hidden = !on;
  if ($('view-status')) $('view-status').hidden = true;
  if (on) { renderSavedList(); renderCompare(); touchLastSeen(); }
}
function showStatus(on) {
  ['form', 'run', 'done', 'saved'].forEach(v => { if ($('view-' + v)) $('view-' + v).hidden = on; });
  if ($('view-status')) $('view-status').hidden = !on;
  if (on) loadSourceStatus();
}

function wire() {
  applyTheme(localStorage.getItem(THEME_KEY) || '');
  updateSavedBadge();
  applySharedFilterFromHash();

  if ($('themetoggle')) $('themetoggle').addEventListener('click', () => {
    const cur = document.documentElement.dataset.theme === 'dark' ? 'light' : 'dark';
    localStorage.setItem(THEME_KEY, cur);
    applyTheme(cur);
  });
  if ($('navsaved')) $('navsaved').addEventListener('click', () => showSaved($('view-saved').hidden));
  if ($('navstatus')) $('navstatus').addEventListener('click', () => showStatus($('view-status').hidden));
  if ($('sv_back')) $('sv_back').addEventListener('click', () => showSaved(false));
  if ($('st_back')) $('st_back').addEventListener('click', () => showStatus(false));
  if ($('st_refresh')) $('st_refresh').addEventListener('click', loadSourceStatus);
  if ($('st_delme')) $('st_delme').addEventListener('click', async () => {
    if (!confirm('Xóa phiên hiện tại trên máy chủ (và dừng mọi lượt quét đang chạy)? Dữ liệu đã lưu trên trình duyệt vẫn giữ nguyên.')) return;
    const msgEl = $('st_delmsg');
    if (msgEl) msgEl.textContent = 'Đang xóa phiên…';
    try {
      const r = await fetch('/api/me', { method: 'DELETE', credentials: 'same-origin' });
      if (!r.ok) throw new Error('HTTP ' + r.status);
      if (msgEl) msgEl.textContent = '✔ Đã xóa phiên trên máy chủ.';
    } catch (e) {
      if (msgEl) msgEl.textContent = 'Không xóa được lúc này (máy chủ có thể đang ngủ hoặc mất mạng).';
    }
  });
  if ($('sharefilter')) $('sharefilter').addEventListener('click', buildFilterShareUrl);

  if ($('op_parse')) $('op_parse').addEventListener('click', () => {
    pendingParsed = parseBlocksOffline($('op_text').value);
    if (!pendingParsed.length) alert('Chưa thấy nội dung hợp lệ (ít nhất 10 ký tự mỗi bài; ngăn cách nhiều bài bằng --- hoặc 2 dòng trống).');
    renderPastePreview();
  });
  ['sv_q', 'sv_pmax'].forEach(id => {
    if ($(id)) $(id).addEventListener('input', () => {
      clearTimeout(filterTimer);
      filterTimer = setTimeout(() => { visibleLimit = PAGE_SIZE; renderSavedList(); }, 150);
    });
  });
  ['sv_status', 'sv_src', 'sv_hidden'].forEach(id => {
    if ($(id)) $(id).addEventListener('input', () => { visibleLimit = PAGE_SIZE; renderSavedList(); });
  });
  if ($('sv_export_json')) $('sv_export_json').addEventListener('click', exportJson);
  if ($('sv_export_csv')) $('sv_export_csv').addEventListener('click', exportCsv);
  if ($('sv_print')) $('sv_print').addEventListener('click', () => window.print());
  if ($('sv_import_btn') && $('sv_import')) {
    $('sv_import_btn').addEventListener('click', () => $('sv_import').click());
    $('sv_import').addEventListener('change', e => { importJsonFile(e.target.files[0]); e.target.value = ''; });
  }
  if ($('sv_clear')) $('sv_clear').addEventListener('click', () => {
    if (!confirm('Xóa TOÀN BỘ tin đã lưu và dữ liệu cục bộ trên trình duyệt này? Không thể hoàn tác.')) return;
    savedList = []; compareSet.clear();
    try { localStorage.removeItem(STORE_KEY); localStorage.removeItem(SEEN_KEY); } catch (e) {}
    updateSavedBadge(); renderSavedList(); renderCompare();
  });

  // Đăng ký PWA Service Worker (không bắt buộc — nếu trình duyệt không hỗ trợ thì bỏ qua)
  if ('serviceWorker' in navigator && location.protocol === 'https:') {
    navigator.serviceWorker.register('/sw.js').catch(() => {});
  }
}

window.timtroSaved = { save: upsertSaved, parseOffline: parseBlocksOffline, list: () => savedList.slice() };
if (document.readyState === 'loading') document.addEventListener('DOMContentLoaded', wire);
else wire();
})();
