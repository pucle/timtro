"""Loại tin ghi rõ quận/huyện nằm quá xa tâm tìm kiếm.
Vì sao cần: khoảng cách ước lượng theo TÊN ĐƯỜNG dễ sai khi tên trùng (vd. 'Vườn Lài' có cả ở Tân Phú và Quận 12), nên tin ở Quận 12/Bình Tân
vẫn được ghi '~2 km'. Ở đây ta định vị tâm của quận/huyện được nhắc rồi so với bán kính (có dung sai vì quận rộng)."""
import re
import threading

import diadiem
import geo_provider

NAME_RX = re.compile(r"(?:Quận|quận|QUẬN|Q\.\s?|Huyện|huyện|HUYỆN|Thị xã|thị xã)\s*(\d{1,2}|[A-ZÀ-Ỹ][a-zà-ỹ]+(?:\s[A-ZÀ-Ỹ][a-zà-ỹ]+)?)")
MARGIN_KM = 2.0
# Không geocode hàng loạt lên Nominatim công cộng: mặc định chỉ dùng cache (0 lookup mới).
# Chủ máy có tự dựng Nominatim hoặc API riêng có thể đặt TIMTRO_FAR_LOOKUPS=10.
import os as _os
MAX_LOOKUPS = int(_os.environ.get("TIMTRO_FAR_LOOKUPS", "0"))


class FarDistrict:
    def __init__(self, lat, lon, radius_km, province, search=None):
        self.c, self.r, self.prov = (lat, lon), radius_km, (province or "")
        self.search = search or geo_provider.search
        self.memo, self.lookups, self.lock = {}, 0, threading.Lock()

    def _dist(self, label):
        if label in self.memo:
            return self.memo[label]
        d = None
        key = f"dist:{label}|{self.prov}|{round(self.c[0], 2)},{round(self.c[1], 2)}"
        hit = diadiem._cache_get(key)
        if hit:
            d = hit[0][0] if isinstance(hit[0], (list, tuple)) else hit[0]
        elif self.lookups < MAX_LOOKUPS:
            self.lookups += 1
            try:
                res = self.search(f"{label}, {self.prov}".strip(", "), limit=1)
                if res:
                    d = diadiem.haversine(self.c[0], self.c[1], res[0]["lat"], res[0]["lon"])
                    diadiem._cache_put(key, [[d]])
            except Exception:
                d = None
        self.memo[label] = d
        return d

    def is_far(self, text):
        """True nếu mọi quận/huyện được nhắc đều xa hơn bán kính + dung sai. Không nhắc quận nào / không định vị được -> False."""
        names = []
        for m in NAME_RX.finditer(text or ""):
            n = m.group(1).strip()
            names.append(("Quận " + n) if n.isdigit() else ("Quận " + n))
        names = list(dict.fromkeys(names))[:3]
        if not names:
            return False
        with self.lock:
            ds = [self._dist(n) for n in names]
        known = [d for d in ds if d is not None]
        return bool(known) and len(known) == len(names) and min(known) > self.r + MARGIN_KM
