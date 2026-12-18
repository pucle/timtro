"""Tool tìm nhà trọ trên Facebook (v2). Chạy bằng chay.bat hoặc: python app.py"""
import os
import queue
import threading
import tkinter as tk
import webbrowser
from pathlib import Path
from tkinter import messagebox, ttk

import diadiem as geo
import nhatro_scraper as core


def open_path(p):
    p = Path(p)
    if os.name == "nt":
        os.startfile(p)
    else:
        webbrowser.open(p.as_uri())


class App(tk.Tk):
    def __init__(self):
        super().__init__()
        self.title("Tìm nhà trọ - Facebook")
        self.geometry("1200x760")
        self.minsize(980, 560)
        self.q = queue.Queue()
        self.results = []
        self.stop_flag = False
        self.run_dir = None
        self.meta = {}
        self.geo_area = None
        self.geo_wards = []
        self._build()
        self.after(150, self._poll)

    def _build(self):
        f = ttk.LabelFrame(self, text="Yêu cầu tìm trọ", padding=10)
        f.pack(fill="x", padx=10, pady=8)

        ttk.Label(f, text="Khu vực mong muốn:").grid(row=0, column=0, sticky="w")
        self.areas = ttk.Entry(f, width=60)
        self.areas.insert(0, "Bách Kinh Xây")
        self.areas.grid(row=0, column=1, columnspan=5, sticky="we", padx=5, pady=3)
        ttk.Button(f, text="Chọn quận…", command=self.pick_districts).grid(row=0, column=6, padx=5)
        ttk.Label(f, text="(gõ quận / phường / tên đường, cách nhau dấu phẩy)", foreground="#666").grid(
            row=1, column=1, columnspan=5, sticky="w", padx=5)

        ttk.Button(f, text="🎓 Chọn theo trường + bán kính…", command=self.open_geo).grid(
            row=1, column=6, padx=5, sticky="w")
        self.geo_lbl = tk.StringVar(value="")
        ttk.Label(f, textvariable=self.geo_lbl, foreground="#188038").grid(row=4, column=0, columnspan=7, sticky="w")
        ttk.Button(f, text="Bỏ chọn theo trường", command=self.clear_geo).grid(row=4, column=6, sticky="e")

        ttk.Label(f, text="Thành phố:").grid(row=2, column=0, sticky="w")
        self.city = ttk.Entry(f, width=16)
        self.city.insert(0, "Hà Nội")
        self.city.grid(row=2, column=1, sticky="w", padx=5, pady=3)

        ttk.Label(f, text="Giá từ (triệu):").grid(row=2, column=2, sticky="e")
        self.pmin = ttk.Spinbox(f, from_=0, to=50, increment=0.5, width=6)
        self.pmin.set(1)
        self.pmin.grid(row=2, column=3, sticky="w", padx=5)
        ttk.Label(f, text="đến:").grid(row=2, column=4, sticky="e")
        self.pmax = ttk.Spinbox(f, from_=0, to=50, increment=0.5, width=6)
        self.pmax.set(3)
        self.pmax.grid(row=2, column=5, sticky="w", padx=5)

        ttk.Label(f, text="Từ khóa thêm (tùy chọn):").grid(row=3, column=0, sticky="w")
        self.kw = ttk.Entry(f, width=40)
        self.kw.grid(row=3, column=1, columnspan=3, sticky="we", padx=5, pady=3)
        ttk.Label(f, text="Tin trong N ngày (0 = bất kỳ):").grid(row=3, column=4, sticky="e")
        self.age = ttk.Spinbox(f, from_=0, to=365, width=6)
        self.age.set(0)
        self.age.grid(row=3, column=5, sticky="w", padx=5)

        g = ttk.LabelFrame(self, text="Nguồn quét", padding=10)
        g.pack(fill="x", padx=10)
        self.var_search = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Tìm bài viết trên toàn Facebook", variable=self.var_search).grid(row=0, column=0, sticky="w")
        self.var_groups = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Tự tìm group rồi quét", variable=self.var_groups).grid(row=0, column=1, sticky="w", padx=15)
        ttk.Label(g, text="Số group tối đa:").grid(row=0, column=2, sticky="e")
        self.maxg = ttk.Spinbox(g, from_=1, to=40, width=5)
        self.maxg.set(15)
        self.maxg.grid(row=0, column=3, sticky="w", padx=5)
        ttk.Label(g, text="Bước cuộn tối đa/nguồn:").grid(row=0, column=4, sticky="e")
        self.scrolls = ttk.Spinbox(g, from_=2, to=400, width=5)
        self.scrolls.set(40)
        self.scrolls.grid(row=0, column=5, sticky="w", padx=5)

        self.var_cmt = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Quét cả comment", variable=self.var_cmt).grid(row=1, column=0, sticky="w")
        self.var_joined = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Quét các group tôi đã tham gia (feed tổng + group liên quan)",
                        variable=self.var_joined).grid(row=5, column=0, columnspan=4, sticky="w", pady=(4, 0))
        self.var_img = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Tải ảnh", variable=self.var_img).grid(row=1, column=1, sticky="w", padx=15)
        self.var_req = tk.BooleanVar(value=False)
        ttk.Checkbutton(g, text="Nghiêm ngặt: bỏ cả tin không ghi rõ khu vực", variable=self.var_req).grid(
            row=1, column=2, columnspan=3, sticky="w")

        self.var_web = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="Web phongtro.vn", variable=self.var_web).grid(row=2, column=0, sticky="w")
        self.var_mb = tk.BooleanVar(value=True)
        ttk.Checkbutton(g, text="muaban.net", variable=self.var_mb).grid(row=2, column=5, sticky="w")
        self.var_bds = tk.BooleanVar(value=False)
        ttk.Checkbutton(g, text="Web batdongsan.com.vn (thử nghiệm)", variable=self.var_bds).grid(
            row=2, column=1, columnspan=2, sticky="w", padx=15)
        ttk.Label(g, text="Số trang web/phường:").grid(row=2, column=3, sticky="e")
        self.webpages = ttk.Spinbox(g, from_=1, to=10, width=5)
        self.webpages.set(4)
        self.webpages.grid(row=2, column=4, sticky="w", padx=5)
        ttk.Label(g, text="Đào sâu comment (số bài):").grid(row=1, column=4, columnspan=2, sticky="e")
        self.deep = ttk.Spinbox(g, from_=0, to=100, width=5)
        self.deep.set(20)
        self.deep.grid(row=1, column=6, sticky="w", padx=5)

        ttk.Label(g, text="Số tin tối đa trong báo cáo (0 = không giới hạn):").grid(row=6, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.maxbai = ttk.Spinbox(g, from_=0, to=300, width=6)
        self.maxbai.set(100)
        self.maxbai.grid(row=6, column=3, sticky="w", padx=5, pady=(6, 0))
        ttk.Label(g, text="Chế độ:").grid(row=6, column=4, sticky="e", pady=(6, 0))
        self.mode = ttk.Combobox(g, values=["nhanh", "can_bang", "ky"], width=9, state="readonly")
        self.mode.set("can_bang")
        self.mode.grid(row=6, column=5, sticky="w", padx=5, pady=(6, 0))

        ttk.Label(g, text="Link group muốn quét thêm (tùy chọn, mỗi dòng 1 link):").grid(
            row=3, column=0, columnspan=3, sticky="w", pady=(6, 0))
        self.extra = tk.Text(g, height=2, width=100)
        self.extra.grid(row=4, column=0, columnspan=7, sticky="we", pady=2)

        bf = ttk.Frame(self)
        bf.pack(fill="x", padx=10, pady=6)
        ttk.Button(bf, text="🔐 Mở Chrome để đăng nhập", command=self.open_login).pack(side="left")
        self.btn_start = ttk.Button(bf, text="▶ Bắt đầu", command=self.start)
        self.btn_start.pack(side="left", padx=5)
        self.btn_stop = ttk.Button(bf, text="■ Dừng", command=self.stop, state="disabled")
        self.btn_stop.pack(side="left")
        ttk.Button(bf, text="📄 Xuất báo cáo (PDF + HTML + CSV + ZIP)", command=self.export).pack(side="left", padx=5)
        ttk.Button(bf, text="Mở PDF", command=self.open_pdf).pack(side="left")
        ttk.Button(bf, text="Mở báo cáo HTML", command=self.open_html).pack(side="left", padx=5)
        ttk.Button(bf, text="Mở thư mục kết quả", command=self.open_folder).pack(side="left", padx=5)
        ttk.Button(bf, text="Xóa danh sách", command=self.clear).pack(side="right")

        self.status = tk.StringVar(
            value="Lần đầu: bấm 'Mở Chrome để đăng nhập', đăng nhập Facebook, rồi nhập khu vực + giá và bấm Bắt đầu.")
        ttk.Label(self, textvariable=self.status, foreground="#0a5", wraplength=1150).pack(fill="x", padx=10, pady=2)

        cols = ("diem", "loai", "gia", "khu_vuc", "km", "dia_chi", "sdt", "nhom", "link")
        self.tree = ttk.Treeview(self, columns=cols, show="headings")
        for c, t, w in (("diem", "Điểm", 50), ("loai", "Loại", 70), ("gia", "Giá", 95), ("khu_vuc", "Khu vực", 110),
                        ("km", "Km", 50), ("dia_chi", "Địa chỉ", 200), ("sdt", "SĐT", 100), ("nhom", "Nguồn/Group", 150),
                        ("link", "Link", 380)):
            self.tree.heading(c, text=t)
            self.tree.column(c, width=w, anchor="w")
        sb = ttk.Scrollbar(self, orient="vertical", command=self.tree.yview)
        self.tree.configure(yscrollcommand=sb.set)
        sb.pack(side="right", fill="y", padx=(0, 10), pady=(0, 10))
        self.tree.pack(fill="both", expand=True, padx=(10, 0), pady=(0, 10))
        self.tree.bind("<Double-1>", self.open_link)
        self.menu = tk.Menu(self, tearoff=0)
        self.menu.add_command(label="Mở bài/comment gốc", command=self.open_link)
        self.menu.add_command(label="Sao chép link", command=self.copy_link)
        self.tree.bind("<Button-3>", self._popup)

    # ------------------------------------------------ hành động
    def pick_districts(self):
        top = tk.Toplevel(self)
        top.title("Chọn quận/huyện")
        cur = {a["label"] for a in core.parse_areas(self.areas.get())}
        vars_ = {}
        for i, d in enumerate(core.HANOI_DISTRICTS):
            v = tk.BooleanVar(value=d in cur)
            vars_[d] = v
            ttk.Checkbutton(top, text=d, variable=v).grid(row=i // 3, column=i % 3, sticky="w", padx=12, pady=3)

        def ok():
            others = [a["label"] for a in core.parse_areas(self.areas.get())
                      if a["label"] not in core.HANOI_DISTRICTS]
            chosen = [d for d, v in vars_.items() if v.get()]
            self.areas.delete(0, "end")
            self.areas.insert(0, ", ".join(chosen + others))
            top.destroy()
        ttk.Button(top, text="OK", command=ok).grid(row=10, column=0, columnspan=3, pady=8)

    # ------------------------------------------------ chọn theo trường + bán kính
    def clear_geo(self):
        self.geo_area, self.geo_wards = None, []
        self.geo_lbl.set("")

    def open_geo(self):
        top = tk.Toplevel(self)
        top.title("Chọn khu vực theo trường đại học + bán kính")
        top.geometry("820x640")
        self._geo_top = top
        unis = geo.universities()
        names = list(unis)
        ttk.Label(top, text="Trường / cụm trường:").grid(row=0, column=0, sticky="w", padx=8, pady=6)
        self._g_cb = ttk.Combobox(top, values=names, width=62)
        self._g_cb.set(names[0])
        self._g_cb.grid(row=0, column=1, columnspan=3, sticky="w", padx=4)
        ttk.Label(top, text="…hoặc nhập địa điểm / toạ độ:").grid(row=1, column=0, sticky="w", padx=8)
        self._g_custom = ttk.Entry(top, width=64)
        self._g_custom.grid(row=1, column=1, columnspan=3, sticky="w", padx=4)
        ttk.Label(top, text="(vd: Học viện Tài chính, hoặc 21.005, 105.843 — chuột phải trên Google Maps → sao chép toạ độ)",
                  foreground="#666").grid(row=2, column=1, columnspan=3, sticky="w", padx=4)
        ttk.Label(top, text="Bán kính (km):").grid(row=3, column=0, sticky="w", padx=8, pady=6)
        self._g_rad = ttk.Spinbox(top, from_=0.5, to=10, increment=0.5, width=6)
        self._g_rad.set(2)
        self._g_rad.grid(row=3, column=1, sticky="w", padx=4)
        ttk.Button(top, text="Tính khu vực lân cận", command=self._geo_compute).grid(row=3, column=2, sticky="w")
        ttk.Button(top, text="🗺 Xem bản đồ", command=self._geo_map).grid(row=3, column=3, sticky="w")
        self._g_info = tk.StringVar(value="Chọn trường + bán kính rồi bấm 'Tính khu vực lân cận'.")
        ttk.Label(top, textvariable=self._g_info, foreground="#188038", wraplength=780).grid(
            row=4, column=0, columnspan=4, sticky="w", padx=8)
        ttk.Label(top, text="Phường lân cận (giữ Ctrl để bỏ bớt phường không muốn):").grid(
            row=5, column=0, columnspan=4, sticky="w", padx=8, pady=(8, 0))
        self._g_list = tk.Listbox(top, selectmode="extended", height=18, exportselection=False)
        self._g_list.grid(row=6, column=0, columnspan=4, sticky="nsew", padx=8)
        top.grid_rowconfigure(6, weight=1)
        top.grid_columnconfigure(3, weight=1)
        bf = ttk.Frame(top)
        bf.grid(row=7, column=0, columnspan=4, pady=8)
        ttk.Button(bf, text="✔ Dùng khu vực này", command=self._geo_use).pack(side="left", padx=6)
        ttk.Button(bf, text="Đóng", command=top.destroy).pack(side="left")
        self._geo_data = None

    def _geo_compute(self):
        text = self._g_custom.get().strip() or self._g_cb.get()
        try:
            rad = float(self._g_rad.get())
        except ValueError:
            messagebox.showwarning("Sai số", "Bán kính phải là số (km).")
            return
        self._g_info.set("Đang tính (cần Internet để lấy tên đường từ OpenStreetMap)...")

        def work():
            try:
                lat, lon, short, ali = geo.geocode(text)
                wd = geo.nearby_wards(lat, lon, rad)
                try:
                    names = geo.osm_names(lat, lon, rad)
                except Exception as e:  # noqa
                    names = []
                    self.q.put(("log", f"Không lấy được tên đường từ OpenStreetMap ({e}); chỉ dùng tên phường."))
                self.q.put(("geo", {"text": text, "lat": lat, "lon": lon, "short": short, "ali": ali,
                                    "rad": rad, "wards": wd, "names": names}))
            except Exception as e:  # noqa
                self.q.put(("geo_err", str(e)))

        threading.Thread(target=work, daemon=True).start()

    def _geo_result(self, d):
        self._geo_data = d
        if not getattr(self, "_geo_top", None) or not self._geo_top.winfo_exists():
            return
        self._g_list.delete(0, "end")
        for w in d["wards"]:
            self._g_list.insert("end", f"Phường {w[0]} — {w[1]} km")
        self._g_list.select_set(0, "end")
        self._g_info.set(f"Tâm: {d['lat']:.4f}, {d['lon']:.4f} · {len(d['wards'])} phường · "
                         f"{len(d['names'])} tên đường/khu vực để so khớp bài viết. (toạ độ phường là xấp xỉ)")

    def _geo_map(self):
        d = self._geo_data
        if not d:
            messagebox.showinfo("Chưa tính", "Bấm 'Tính khu vực lân cận' trước.")
            return
        path = core.OUT_DIR / "ban_do.html"
        geo.map_html(path, (d["lat"], d["lon"]), d["rad"], d["short"], d["wards"], d["names"])
        geo.open_map(path)

    def _geo_use(self):
        d = self._geo_data
        if not d:
            messagebox.showinfo("Chưa tính", "Bấm 'Tính khu vực lân cận' trước.")
            return
        sel = [d["wards"][i] for i in self._g_list.curselection()]
        if not sel:
            messagebox.showwarning("Chưa chọn phường", "Chọn ít nhất một phường.")
            return
        label = f"Quanh {d['short']} (≤{d['rad']:g} km)"
        self.geo_area = geo.build_geo_area(label, d["short"], d["ali"], sel, d["names"],
                                          center=(d["lat"], d["lon"]), radius=d["rad"])
        self.geo_wards = [w[0] for w in sel]
        self.areas.delete(0, "end")      # khu vực theo trường thay cho ô gõ tay (muốn thêm khu khác thì gõ lại)
        self.geo_lbl.set(f"Khu vực theo trường: {label} · {len(sel)} phường · {len(d['names'])} tên đường/khu vực")
        self._geo_top.destroy()

    def open_login(self):
        try:
            core.open_browser("https://www.facebook.com/")
            self.status.set("Đã mở Chrome. Đăng nhập Facebook (tự làm bước xác minh), xong để nguyên cửa sổ và bấm Bắt đầu.")
        except Exception as e:  # noqa
            messagebox.showerror("Lỗi", str(e))

    def start(self):
        try:
            pmin = int(float(self.pmin.get()) * 1_000_000)
            pmax = int(float(self.pmax.get()) * 1_000_000)
            scrolls = int(self.scrolls.get())
            maxg = int(self.maxg.get())
            age = int(self.age.get())
        except ValueError:
            messagebox.showwarning("Sai số", "Giá, số lần cuộn, số group, số ngày phải là số.")
            return
        if pmin > pmax:
            messagebox.showwarning("Sai giá", "Giá tối thiểu lớn hơn giá tối đa.")
            return
        areas = ([self.geo_area] if self.geo_area else []) + core.parse_areas(self.areas.get())
        wards = list(self.geo_wards) or geo.wards_from_text(self.areas.get())
        web_sites = [n for n, v in (("phongtro.vn", self.var_web.get()), ("muaban.net", self.var_mb.get()),
                                    ("batdongsan.com.vn", self.var_bds.get())) if v]
        extra = [u.strip() for u in self.extra.get("1.0", "end").splitlines() if "facebook.com" in u]
        if not (self.var_search.get() or self.var_groups.get() or self.var_joined.get() or extra or web_sites):
            messagebox.showwarning("Chưa chọn nguồn", "Bật ít nhất một nguồn: tìm bài viết, tự tìm group, web, hoặc nhập link group.")
            return
        keywords = [k.strip().lower() for k in self.kw.get().split(",") if k.strip()]
        cfg = {"areas": areas, "pmin": pmin, "pmax": pmax, "keywords": keywords,
               "with_comments": self.var_cmt.get(), "save_images": self.var_img.get(),
               "scrolls": scrolls, "use_search": self.var_search.get(), "use_groups": self.var_groups.get(),
               "max_groups": maxg, "group_urls": extra, "city": self.city.get().strip(),
               "area_strict": self.var_req.get(), "max_age_days": age, "use_joined": self.var_joined.get(),
               "deep_posts": int(self.deep.get() or 0), "use_web": bool(web_sites), "web_sites": web_sites,
               "wards": wards, "web_pages": int(self.webpages.get() or 4),
               "coords": (self.geo_area or {}).get("coords", {}), "radius": (self.geo_area or {}).get("radius"),
               "max_bai": int(self.maxbai.get() or 0), "che_do": self.mode.get() or "can_bang"}

        self.stop_flag = False
        self.btn_start.config(state="disabled")
        self.btn_stop.config(state="normal")
        self.clear()
        self.run_dir = core.new_run_dir()
        src = [s for s, on in (("tìm bài toàn Facebook", cfg["use_search"]), ("tự tìm group", cfg["use_groups"]),
                               (f"{len(extra)} group nhập tay", bool(extra)),
                               ("web: " + ", ".join(web_sites), bool(web_sites))) if on]
        self.meta = {"areas": [a["label"] for a in areas] + ([f"phường: {', '.join(wards[:8])}"] if wards else []),
                     "pmin": pmin, "pmax": pmax,
                     "keywords": keywords, "sources": ", ".join(src),
                     "coords": (self.geo_area or {}).get("coords", {}), "radius": (self.geo_area or {}).get("radius"),
                     "center": list((self.geo_area or {}).get("center") or []) or None,
                     "center_name": (self.geo_area or {}).get("label"), "max_bai": cfg["max_bai"]}
        run_dir = self.run_dir

        def run():
            try:
                core.scrape(cfg, log=lambda m: self.q.put(("log", m)),
                            on_result=lambda r: self.q.put(("row", r)),
                            should_stop=lambda: self.stop_flag, run_dir=run_dir)
                self.q.put(("done", None))
            except Exception as e:  # noqa
                self.q.put(("error", str(e)))

        threading.Thread(target=run, daemon=True).start()

    def stop(self):
        self.stop_flag = True
        self.status.set("Đang dừng...")

    def _poll(self):
        try:
            while True:
                kind, data = self.q.get_nowait()
                if kind == "log":
                    self.status.set(data)
                elif kind == "row":
                    self.results.append(data)
                    self.tree.insert("", "end", iid=str(len(self.results) - 1),
                                     values=(data.get("diem", ""), data.get("nguon") if data.get("nguon") != "Facebook" else data["loai"],
                                             data["gia"], data["khu_vuc"], data.get("km", ""), data["dia_chi"],
                                             data["sdt"], data["nhom"], data["link"]))
                elif kind == "geo":
                    self._geo_result(data)
                elif kind == "geo_err":
                    self.status.set("Lỗi tính khu vực: " + data)
                    messagebox.showerror("Lỗi", data)
                elif kind in ("done", "error"):
                    self.btn_start.config(state="normal")
                    self.btn_stop.config(state="disabled")
                    if kind == "error":
                        self.status.set("Lỗi: " + data)
                        messagebox.showerror("Lỗi", data)
                    else:
                        self.status.set(f"Hoàn tất: {len(self.results)} kết quả. {core.LAST_STATS.get('text', '')}")
                        if self.results:
                            self.export(silent=True)
        except queue.Empty:
            pass
        self.after(150, self._poll)

    def _selected(self):
        sel = self.tree.selection()
        return self.results[int(sel[0])] if sel else None

    def open_link(self, _e=None):
        r = self._selected()
        if r and r["link"]:
            webbrowser.open(r["link"])

    def copy_link(self):
        r = self._selected()
        if r:
            self.clipboard_clear()
            self.clipboard_append(r["link"])

    def _popup(self, e):
        row = self.tree.identify_row(e.y)
        if row:
            self.tree.selection_set(row)
            self.menu.tk_popup(e.x_root, e.y_root)

    def clear(self):
        self.results.clear()
        self.tree.delete(*self.tree.get_children())

    def export(self, silent=False):
        if not self.results:
            if not silent:
                messagebox.showinfo("Trống", "Chưa có kết quả để xuất.")
            return
        if self.run_dir is None:
            self.run_dir = core.new_run_dir()
        try:
            pdf, html_path, _csv, zip_path, pdf_err = core.export(
                self.results, self.run_dir, self.meta, make_zip=not silent)
        except Exception as e:  # noqa
            messagebox.showerror("Lỗi xuất báo cáo", str(e))
            return
        if pdf_err:
            messagebox.showwarning("Không tạo được PDF",
                                   f"{pdf_err}\n\nVẫn có file HTML/CSV. Cài thư viện: pip install reportlab pillow")
        msg = f"Đã xuất vào: {self.run_dir}"
        if zip_path:
            msg += f"  |  ZIP: {zip_path}"
        self.status.set(msg)
        if not silent:
            open_path(html_path or pdf)

    def open_pdf(self):
        if self.run_dir and (self.run_dir / "baocao.pdf").exists():
            open_path(self.run_dir / "baocao.pdf")
        elif self.results:
            self.export(silent=True)
            if (self.run_dir / "baocao.pdf").exists():
                open_path(self.run_dir / "baocao.pdf")
        else:
            messagebox.showinfo("Chưa có báo cáo", "Hãy chạy tìm kiếm trước.")

    def open_html(self):
        if self.run_dir and (self.run_dir / "baocao.html").exists():
            open_path(self.run_dir / "baocao.html")
        elif self.results:
            self.export(silent=True)
            if (self.run_dir / "baocao.html").exists():
                open_path(self.run_dir / "baocao.html")
        else:
            messagebox.showinfo("Chưa có báo cáo", "Hãy chạy tìm kiếm trước.")

    def open_folder(self):
        target = self.run_dir if self.run_dir and self.run_dir.exists() else core.OUT_DIR
        target.mkdir(parents=True, exist_ok=True)
        open_path(target)


if __name__ == "__main__":
    App().mainloop()
