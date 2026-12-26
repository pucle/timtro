'use strict';
const $ = id => document.getElementById(id);
const msg = (t, ok = true) => {
  $('msg').textContent = t;
  $('msg').style.color = ok ? '#188038' : '#d93025';
};

// Hàm chạy cục bộ trong tab hiện tại (KHÔNG tải mã từ xa, KHÔNG đọc cookie/mật khẩu, KHÔNG tự cuộn/tự bấm).
function readSelectionSafe() {
  const sel = window.getSelection ? String(window.getSelection().toString() || '').trim() : '';
  const url = /^https?:\/\//i.test(location.href) ? location.href : '';
  return { text: sel.slice(0, 6000), url };
}

$('grab').addEventListener('click', async () => {
  try {
    const [tab] = await chrome.tabs.query({ active: true, currentWindow: true });
    if (!tab || !tab.id) return msg('Không xác định được tab hiện tại.', false);
    const res = await chrome.scripting.executeScript({ target: { tabId: tab.id }, func: readSelectionSafe });
    const data = res && res[0] && res[0].result;
    if (!data || !data.text) {
      return msg('Chưa có chữ nào được bôi đen. Hãy bôi đen nội dung tin trọ trước khi bấm.', false);
    }
    $('preview').value = data.text + (data.url ? '\n' + data.url : '');
    msg('Đã lấy chữ đang chọn. Hãy kiểm tra/sửa rồi bấm "Sao chép" để dán vào Tìm Trọ → Đã lưu.');
  } catch (e) {
    msg('Không đọc được trang này (trang hệ thống hoặc bị trình duyệt hạn chế).', false);
  }
});

$('copy').addEventListener('click', async () => {
  const val = $('preview').value.trim();
  if (!val) return msg('Chưa có nội dung để sao chép.', false);
  try {
    await navigator.clipboard.writeText(val);
    msg('Đã sao chép! Mở Tìm Trọ → Đã lưu → Dán bài để tách & lưu.');
  } catch (e) {
    msg('Trình duyệt chặn sao chép. Hãy bấm Ctrl+A rồi Ctrl+C trong ô trên.', false);
  }
});
