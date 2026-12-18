const $ = id => document.getElementById(id);
const msg = (t, ok) => { $('msg').textContent = t; $('msg').style.color = ok ? '#188038' : '#d93025'; };
chrome.storage.local.get(['server', 'code'], v => { if (v.server) $('server').value = v.server; if (v.code) $('code').value = v.code; });
$('send').addEventListener('click', async () => {
  let origin;
  try { origin = new URL($('server').value.trim()).origin; } catch (e) { return msg('Địa chỉ trang không hợp lệ.'); }
  const code = $('code').value.trim().toUpperCase();
  if (code.length !== 8) return msg('Mã kết nối gồm 8 ký tự.');
  try {
    const granted = await chrome.permissions.request({ origins: [origin + '/*'] });
    if (!granted) return msg('Cần cho phép tiện ích kết nối tới trang của bạn.');
    const cookies = await chrome.cookies.getAll({ domain: 'facebook.com' });
    if (!cookies.some(c => c.name === 'c_user') || !cookies.some(c => c.name === 'xs')) return msg('Chưa thấy đăng nhập Facebook trên Chrome này.');
    const r = await fetch(origin + '/api/fb/cookies', { method: 'POST', headers: { 'Content-Type': 'application/json' },
      body: JSON.stringify({ code: code, cookies: cookies, ua: navigator.userAgent }) });
    const d = await r.json().catch(() => ({}));
    if (!r.ok) return msg(typeof d.detail === 'string' ? d.detail : 'Máy chủ từ chối (' + r.status + ').');
    chrome.storage.local.set({ server: origin, code: code });
    msg('Đã gửi phiên Facebook ✔ — quay lại trang Tìm Trọ và bấm “Kiểm tra kết nối”.', true);
  } catch (e) { msg('Lỗi: ' + e.message); }
});
