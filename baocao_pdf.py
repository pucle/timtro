"""PDF báo cáo: dựng trang HTML tĩnh dùng CÙNG bảng màu/thẻ/biểu đồ với baocao.html rồi in bằng Chromium -> PDF.
Nhờ vậy PDF giống hệt báo cáo HTML (thẻ ảnh, điểm, chip, cảnh báo, biểu đồ) và mọi link đều bấm được.
Biến môi trường TIMTRO_CHROMIUM_PATH (tuỳ chọn) trỏ tới file chạy Chromium/Chrome nếu máy không có bản của Playwright."""
import base64
import html
import os
from pathlib import Path

import fblink

CSS = r"""
@page{size:A4;margin:0}
:root{--ink:#14202f;--mut:#5d6877;--pri:#1f6feb;--ok:#188038;--bad:#d93025;--warn:#b45f06;--line:#e4e8ee;--bg:#f4f6fa}
*{box-sizing:border-box;-webkit-print-color-adjust:exact;print-color-adjust:exact}
html,body{margin:0;padding:0}
body{font-family:"Be Vietnam Pro","Segoe UI","Liberation Sans","Noto Sans","DejaVu Sans",Arial,sans-serif;color:var(--ink);font-size:9.6pt;line-height:1.45}
a{color:inherit;text-decoration:none}
.cover{background:linear-gradient(135deg,#1558c8,#4d86f0);color:#fff;padding:11mm 14mm 6mm;margin:0}
.cover .brand{display:flex;align-items:center;gap:8px;font-weight:600;font-size:10pt;opacity:.92;margin-bottom:9px}
.cover .mark{width:22px;height:22px;border-radius:6px;background:#fff;display:flex;align-items:center;justify-content:center}
.cover h1{margin:0 0 5px;font-size:23pt;line-height:1.12;font-weight:700;letter-spacing:-.4px}
.cover .m{font-size:8.6pt;line-height:1.5;opacity:.96}
.cover .m div::before{content:"";display:inline-block;width:4px;height:4px;border-radius:50%;background:#fff;opacity:.7;margin:0 7px 2px 0}
.wrap{padding:6mm 14mm 4mm}
.tiles{display:grid;grid-template-columns:repeat(7,1fr);gap:7px;margin:0 0 9px}
.tile{background:#fff;border:1px solid var(--line);border-radius:9px;padding:8px 9px;box-shadow:0 1px 2px rgba(20,32,47,.07)}
.tile b{display:block;font-size:13.5pt;color:var(--pri);line-height:1.15;font-variant-numeric:tabular-nums}
.tile span{font-size:7.4pt;color:var(--mut)}
.note{font-size:8pt;color:var(--mut);margin:-2px 0 8px}
.charts{display:grid;grid-template-columns:1fr 1fr;gap:8px;margin-bottom:6px}
.ch{background:#fff;border:1px solid var(--line);border-radius:9px;padding:9px 11px;break-inside:avoid}
.ch h3{margin:0 0 6px;font-size:9.4pt}
.bar{display:flex;align-items:center;gap:7px;margin:2.5px 0;font-size:7.9pt}
.bar .l{width:40%;overflow:hidden;text-overflow:ellipsis;white-space:nowrap}
.bar .t{flex:1;background:var(--line);border-radius:3px;height:9px;overflow:hidden}
.bar .t i{display:block;height:100%}
.bar .v{width:24px;text-align:right;color:var(--mut);font-variant-numeric:tabular-nums}
h2.sec{font-size:13pt;margin:12px 0 6px;color:var(--ink);display:flex;align-items:center;gap:8px;break-after:avoid}
h2.sec::before{content:"";width:4px;height:15px;border-radius:2px;background:var(--pri)}
h3.grp{font-size:10.4pt;margin:10px 0 6px;color:var(--ok);break-after:avoid}
h3.grp small{color:var(--mut);font-weight:400}
.help{font-size:7.9pt;color:var(--mut);margin:0 0 6px}
.top{width:100%;border-collapse:separate;border-spacing:0;border:1px solid var(--line);border-radius:9px;overflow:hidden;background:#fff}
.top td{padding:4px 8px;white-space:normal;border-bottom:1px solid var(--line);vertical-align:middle;font-size:8.5pt}
.top tr:last-child td{border-bottom:0}.top tr{break-inside:avoid}
.rank{width:22px;height:22px;border-radius:50%;background:var(--pri);color:#fff;font-weight:700;font-size:8.5pt;display:flex;align-items:center;justify-content:center}
.grid{display:grid;grid-template-columns:1fr 1fr;gap:9px}
.card{background:#fff;border:1px solid var(--line);border-radius:10px;overflow:hidden;display:flex;flex-direction:column;break-inside:avoid;box-shadow:0 1px 2px rgba(20,32,47,.07)}
.th{display:grid;grid-auto-flow:column;grid-auto-columns:1fr;gap:2px;background:#e9ecf1}
.th img{width:100%;height:27mm;object-fit:cover;display:block}.th.one img{height:44mm}
.noimg{height:9mm;display:flex;align-items:center;justify-content:center;background:var(--line);color:var(--mut);font-size:7.6pt}
.body{padding:8px 10px 9px;display:flex;flex-direction:column;gap:4px;flex:1}
.tp{display:flex;align-items:center;gap:7px}
.price{font-size:13.5pt;font-weight:700;color:var(--bad);font-variant-numeric:tabular-nums}
.score{margin-left:auto;font-weight:700;font-size:8.6pt;padding:1px 8px;border-radius:11px;color:#fff;background:#8a8d91}
.score.hi{background:var(--ok)}.score.mid{background:#f29900}
.chips,.tags{display:flex;flex-wrap:wrap;gap:3px}
.chip{font-size:7.4pt;padding:1px 7px;border-radius:9px;background:var(--line)}
.chip.src{background:#e7f0ff;color:#1558c8}.chip.km{background:#e6f4ea;color:var(--ok)}.chip.new{background:#fff3e0;color:var(--warn)}
.tag{font-size:7.4pt;padding:0 6px;border-radius:8px;border:1px solid var(--ok);color:var(--ok)}
.area{font-size:8.3pt;color:var(--ok);font-weight:600}.addr{font-size:9.2pt;font-weight:600}.ttl{font-size:8.8pt;font-weight:500}
.util{font-size:7.9pt;color:var(--mut)}.good{color:var(--ok)}.bad{color:var(--warn)}
.warn{font-size:7.9pt;color:var(--warn);background:#fff3e0;border-radius:5px;padding:2px 6px}
.txt{font-size:8.3pt;line-height:1.42;color:#2b3645}
.phone{font-size:8.8pt;font-weight:700;color:var(--ok)}
.lk{margin-top:auto;padding-top:3px}
.btn{display:inline-block;white-space:nowrap;background:var(--pri);color:#fff;font-weight:600;font-size:8.3pt;padding:3px 10px;border-radius:7px}
.btn.alt{background:#fff;color:var(--pri);border:1px solid var(--pri)}
.url{display:block;font-size:6.6pt;color:var(--mut);word-break:break-all;margin-top:2px}
.other{font-size:7.4pt;color:var(--mut)}.other a{text-decoration:underline}
table.all{width:100%;border-collapse:collapse;font-size:7.9pt;background:#fff}
table.all th{background:#e7f0ff;color:#1558c8;text-align:left;padding:5px 6px;border-bottom:1px solid #c9dcfb}
table.all td{padding:4px 6px;border-bottom:1px solid var(--line);vertical-align:top}
table.all tr:nth-child(even) td{background:#f8fafc}table.all tr{break-inside:avoid}table.all thead{display:table-header-group}
.a{color:var(--pri);font-weight:600;text-decoration:underline}
.disc{margin-top:10px;font-size:7.6pt;color:var(--mut);border-top:1px solid var(--line);padding-top:6px}
.pb{break-before:page}
"""

FOOTER = ('<div style="width:100%;font-family:Arial,sans-serif;font-size:7.5px;color:#8a93a0;padding:0 14mm;'
          'display:flex;justify-content:space-between"><span>Báo cáo tìm nhà trọ</span>'
          '<span>Trang <span class="pageNumber"></span>/<span class="totalPages"></span></span></div>')


def _e(s):
    return html.escape(str(s if s is not None else ""))


def _fmt(v):
    return f"{int(v):,}".replace(",", ".")


def _bars(rows, color, title, maxrows=8):
    rows = list(rows)[:maxrows]
    mx = max([v for _, v in rows] + [1])
    body = "".join(f'<div class="bar"><span class="l">{_e(l)}</span><span class="t"><i style="width:{v / mx * 100:.0f}%;background:{color}"></i></span>'
                   f'<span class="v">{v}</span></div>' for l, v in rows) or '<div class="util">Chưa có dữ liệu</div>'
    return f'<div class="ch"><h3>{_e(title)}</h3>{body}</div>'


def _score_cls(d):
    return "hi" if d >= 75 else "mid" if d >= 55 else ""


def _thumbs(r, run_dir, n=3):
    from baocao import thumb_bytes
    out = []
    for rel in (r.get("anh") or [])[:n]:
        b, _ = thumb_bytes(Path(run_dir) / rel, 520, 72)
        if b:
            out.append("data:image/jpeg;base64," + base64.b64encode(b).decode())
    return out


SHORT = {"post": "Mở bài", "comment": "Mở bình luận", "post_of_comment": "Mở bài", "photo": "Mở ảnh", "web": "Mở tin"}


def _link_html(r, full=True):
    url, kind = fblink.resolve(r)
    if not url:
        return '<span class="other">Chưa lấy được link chính xác</span>' if full else '<span class="other">Chưa có link</span>'
    alt = False
    btn = f'<a class="btn{" alt" if alt else ""}" href="{_e(url)}">▶ {_e(fblink.LABELS[kind] if full else SHORT[kind])}</a>'
    if not full:
        return btn
    return btn + (f'<a class="url" href="{_e(url)}">{_e(url)}</a>')


def _card(r, run_dir):
    imgs = _thumbs(r, run_dir)
    th = (f'<div class="th{" one" if len(imgs) == 1 else ""}">' + "".join(f'<img src="{u}" alt="">' for u in imgs) + "</div>") if imgs \
        else '<div class="noimg">Không có ảnh</div>'
    src = (r.get("nhom") or "Facebook") if r.get("nguon", "Facebook") == "Facebook" else r.get("nguon")
    chips = [f'<span class="chip src">{_e(src)}</span>', f'<span class="chip">{_e(r.get("loai_phong", "Phòng trọ"))}</span>']
    if r.get("m2"):
        chips.append(f'<span class="chip">{r["m2"]:g} m²</span>')
    if r.get("km") is not None:
        chips.append(f'<span class="chip km">~{_e(r["km"])} km tới tâm</span>')
    if r.get("tuoi"):
        chips.append(f'<span class="chip new">{_e(r["tuoi"])}</span>')
    if r.get("so_nguon", 1) > 1:
        chips.append(f'<span class="chip">đăng {r["so_nguon"]} nơi</span>')
    ut = " · ".join(x for x in (f"Điện {r['dien']}" if r.get("dien") else "", f"Nước {r['nuoc']}" if r.get("nuoc") else "",
                                f"Mạng {r['net']}" if r.get("net") else "", r.get("coc", "")) if x)
    area = _e(r.get("noi") or r.get("khu_vuc", "")) + (f" · gần {_e(r['gan'])}" if r.get("gan") and r.get("gan") != r.get("noi") else "")
    parts = [f'<div class="tp"><span class="price">{_e(r["gia"])} đ</span><span class="score {_score_cls(r.get("diem", 0))}">{r.get("diem", 0)}</span></div>',
             f'<div class="chips">{"".join(chips)}</div>', f'<div class="area">{area}</div>',
             f'<div class="addr">{_e(r.get("dia_chi")) or "(chưa rõ địa chỉ)"}</div>']
    if r.get("tieu_de"):
        parts.append(f'<div class="ttl">{_e(r["tieu_de"])[:110]}</div>')
    if ut:
        parts.append(f'<div class="util">{_e(ut)}</div>')
    if r.get("tien_ich"):
        parts.append('<div class="tags">' + "".join(f'<span class="tag">{_e(t)}</span>' for t in r["tien_ich"]) + "</div>")
    if r.get("uu_diem"):
        parts.append(f'<div class="util good">＋ {_e(" · ".join(r["uu_diem"]))}</div>')
    if r.get("nhuoc_diem"):
        parts.append(f'<div class="util bad">− {_e(" · ".join(r["nhuoc_diem"]))}</div>')
    for w in r.get("canh_bao", []):
        parts.append(f'<div class="warn">⚠ {_e(w)}</div>')
    nd = r.get("noi_dung", "")
    parts.append(f'<div class="txt">{_e(nd[:260])}{"…" if len(nd) > 260 else ""}</div>')
    if r.get("sdt"):
        parts.append(f'<div class="phone">☎ {_e(r["sdt"])}</div>')
    parts.append(f'<div class="lk">{_link_html(r)}</div>')
    oth = [o for o in r.get("links_khac", []) if fblink.clean_link(o.get("link", "")) or str(o.get("link", "")).startswith("http")]
    oth = [o for o in oth if "facebook.com" not in o["link"] or fblink.clean_link(o["link"])][:3]
    if oth:
        parts.append('<div class="other">Cũng đăng ở: ' + " · ".join(f'<a href="{_e(o["link"])}">{_e(o.get("nguon") or "link")}</a>' for o in oth) + "</div>")
    return f'<div class="card">{th}<div class="body">{"".join(parts)}</div></div>'


def build_html(rows, stats, meta, run_dir, max_cards=60):
    from baocao import meta_lines
    tiles = [(stats["n"], "Tin sau khi gộp trùng"), (stats.get("n_trung", 0), "Tin trùng đã gộp"), (stats["co_sdt"], "Có SĐT"), (stats["co_anh"], "Có ảnh")]
    if stats.get("med"):
        tiles += [(_fmt(stats["min"]), "Giá thấp nhất"), (_fmt(stats["med"]), "Giá trung vị"), (_fmt(stats["max"]), "Giá cao nhất")]
    hist = [((f"{a / 1e6:.1f}–{b / 1e6:.1f} tr").replace(".", ","), c) for a, b, c in stats.get("hist", [])]
    o = ['<!doctype html><html lang="vi"><head><meta charset="utf-8"><title>Báo cáo tìm nhà trọ</title><style>', CSS, "</style></head><body>",
         '<div class="cover"><div class="brand"><span class="mark"><svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="#1f6feb" stroke-width="2.6" '
         'stroke-linecap="round" stroke-linejoin="round"><path d="M3 11l9-7 9 7v9a1 1 0 0 1-1 1h-5v-6H9v6H4a1 1 0 0 1-1-1z"/></svg></span>Tìm Trọ</div>',
         '<h1>Báo cáo tìm nhà trọ</h1><div class="m">', "".join(f"<div>{_e(l)}</div>" for l in meta_lines(meta)), "</div></div>", '<div class="wrap">',
         '<div class="tiles">', "".join(f'<div class="tile"><b>{_e(v)}</b><span>{_e(l)}</span></div>' for v, l in tiles), "</div>",
         '<div class="charts">', _bars(hist, "#d93025", "Phân bố giá (số tin)", 10), _bars(stats.get("khu", []), "#188038", "Số tin theo đường / khu vực"),
         _bars(stats.get("nguon", []), "#1f6feb", "Theo nguồn", 6), _bars(stats.get("loai", []), "#f29900", "Theo loại phòng", 6), "</div>"]
    if not rows:
        o.append('<p>Chưa tìm thấy tin phù hợp.</p></div></body></html>')
        return "".join(o)
    o += ['<h2 class="sec">Top gợi ý</h2>',
          '<p class="help">Điểm 0–100 = độ phù hợp (giá, gần tâm, độ mới, chất lượng phòng, tiện ích bạn chọn) điều chỉnh theo độ tin cậy của thông tin, trừ điểm nếu có dấu hiệu xấu. '
          'Tiện ích không được nhắc tới = chưa rõ. Chỉ là gợi ý dựa trên chữ trong tin — hãy xem phòng trực tiếp trước khi đặt cọc.</p>', '<table class="top">']
    for i, r in enumerate(rows[:10], 1):
        o.append(f'<tr><td style="width:30px"><div class="rank">{i}</div></td><td style="white-space:nowrap"><b style="color:var(--bad);font-size:10.5pt">{_e(r["gia"])} đ</b></td>'
                 f'<td><span class="score {_score_cls(r.get("diem", 0))}" style="color:#fff">{r.get("diem", 0)}</span></td>'
                 f'<td><div class="area">{_e(r.get("noi") or r.get("khu_vuc", ""))}</div><div>{_e(r.get("dia_chi"))}</div></td>'
                 f'<td>{_e(r.get("sdt"))}</td><td style="text-align:right">{_link_html(r, False)}</td></tr>')
    o.append("</table>")
    groups = {}
    for r in rows[:max_cards]:
        groups.setdefault(r.get("noi") or (r.get("khu_vuc") or "Chưa rõ khu vực").split(",")[0].strip(), []).append(r)
    o.append(f'<h2 class="sec pb">Chi tiết (top {min(len(rows), max_cards)} theo điểm)</h2>')
    for name in sorted(groups, key=lambda k: (k == "Chưa rõ khu vực", k)):
        o.append(f'<h3 class="grp">{_e(name)} <small>({len(groups[name])} tin)</small></h3><div class="grid">' + "".join(_card(r, run_dir) for r in groups[name]) + "</div>")
    o.append('<h2 class="sec pb">Bảng tổng hợp tất cả tin</h2><table class="all"><thead><tr><th>#</th><th>Điểm</th><th>Giá (đ)</th><th>m²</th><th>Khu vực</th><th>Địa chỉ</th><th>SĐT</th><th>Nguồn</th><th>Link</th></tr></thead><tbody>')
    for r in rows:
        url, kind = fblink.resolve(r)
        lk = f'<a class="a" href="{_e(url)}">{"Bình luận" if kind == "comment" else "Mở"} ↗</a>' if url else ""
        src = (r.get("nhom") or "Facebook") if r.get("nguon", "Facebook") == "Facebook" else r.get("nguon")
        o.append(f'<tr><td>{r["id"]}</td><td><b>{r.get("diem", 0)}</b></td><td><b style="color:var(--bad)">{_e(r["gia"])}</b></td><td>{_e(f"{r[chr(109)+chr(50)]:g}") if r.get("m2") else ""}</td>'
                 f'<td>{_e(r.get("noi") or r.get("khu_vuc", ""))}</td><td>{_e(r.get("dia_chi"))}</td><td>{_e(r.get("sdt"))}</td><td>{_e(str(src)[:24])}</td><td>{lk}</td></tr>')
    o.append('</tbody></table><div class="disc">Thông tin tổng hợp tự động từ các web/nhóm công khai, chỉ mang tính tham khảo. Điểm và cảnh báo chỉ là gợi ý dựa trên chữ trong tin — luôn xem phòng trực tiếp trước khi đặt cọc.</div></div></body></html>')
    return "".join(o)


def render(html_str, pdf_path):
    from playwright.sync_api import sync_playwright
    exe = os.environ.get("TIMTRO_CHROMIUM_PATH", "").strip()
    args = ["--no-sandbox", "--disable-dev-shm-usage"]
    with sync_playwright() as p:
        browser, err = None, None
        attempts = [dict(executable_path=exe)] if exe else [dict(), dict(channel="chrome"), dict(channel="msedge")]
        for kw in attempts:
            try:
                browser = p.chromium.launch(headless=True, args=args, **kw)
                break
            except Exception as e:  # noqa
                err = e
        if not browser:
            raise RuntimeError(f"Không mở được Chromium để in PDF: {err}")
        try:
            page = browser.new_page()
            page.set_content(html_str, wait_until="load")
            page.pdf(path=str(pdf_path), format="A4", print_background=True, display_header_footer=True, header_template="<span></span>",
                     footer_template=FOOTER, margin={"top": "0", "bottom": "11mm", "left": "0", "right": "0"})
        finally:
            browser.close()
    return pdf_path


def export_pdf(rows, stats, meta, run_dir, path, max_cards=60):
    return render(build_html(rows, stats, meta, run_dir, max_cards), path)
