"""Bộ test offline cho Phase 2: parser, tiện ích 3 trạng thái, gộp trùng, rủi ro, giải thích điểm, chi phí tháng, đa dạng Top-20."""
import os
import unittest

os.environ["TIMTRO_NO_AUTOAPP"] = "1"

import nhatro_scraper as core
import phantich


def _mk_row(i, gia=2500000, nguon="phongtro.vn", sdt="0912000001", dia_chi="Số 10 Ngõ 20 Bạch Mai",
            text="Cho thuê phòng trọ khép kín 20m2, điều hòa, nóng lạnh, điện 4k/số, nước 100k/người",
            tieu_de="Phòng trọ Bách Khoa", m2=20, link=None, khu="Hà Nội", tuoi="Hôm nay"):
    return {
        "id": i, "nguon": nguon, "loai": "Web", "gia": core.fmt_vnd(gia), "gia_so": gia,
        "khu_vuc": khu, "noi": "Bạch Mai", "gan": "Bạch Mai", "dia_chi": dia_chi,
        "sdt": sdt, "nhom": nguon, "tuoi": tuoi, "tieu_de": tieu_de,
        "noi_dung": text, "van_ban": text, "dien_tich": f"{m2} m2" if m2 else "",
        "link": link or f"https://{nguon}/p/{i}", "anh": [],
    }


class TestPhase2AccuracyAndRanking(unittest.TestCase):
    def test_amenities_three_state_and_nuoi_thu(self):
        r1 = _mk_row(1, text="Phòng khép kín có gác xép, điều hòa, không chung chủ, giờ tự do, chỗ để xe, cho nuôi thú cưng.")
        phantich.phan_tich_tin(r1)
        tt = r1["tien_ich_tt"]
        self.assertEqual(tt["khep_kin"], "co")
        self.assertEqual(tt["gac_xep"], "co")
        self.assertEqual(tt["dieu_hoa"], "co")
        self.assertEqual(tt["khong_chung_chu"], "co")
        self.assertEqual(tt["gio_tu_do"], "co")
        self.assertEqual(tt["de_xe"], "co")
        self.assertEqual(tt["nuoi_thu"], "co")
        self.assertEqual(tt["nong_lanh"], "chua_ro")  # không nhắc != không

        r2 = _mk_row(2, text="Phòng vệ sinh chung, ở chung chủ, không có gác, cấm nuôi pet, hết chỗ để xe.")
        phantich.phan_tich_tin(r2)
        tt2 = r2["tien_ich_tt"]
        self.assertEqual(tt2["khep_kin"], "khong")
        self.assertEqual(tt2["khong_chung_chu"], "khong")
        self.assertEqual(tt2["gac_xep"], "khong")
        self.assertEqual(tt2["nuoi_thu"], "khong")
        self.assertEqual(tt2["de_xe"], "khong")
        self.assertEqual(tt2["dieu_hoa"], "chua_ro")

    def test_monthly_cost_estimate_and_gia_m2(self):
        r = _mk_row(1, gia=3000000, m2=25, text="Phòng 25m2, điện 4k/số, nước 100k/người, mạng 50k, dịch vụ 100k/người")
        phantich.phan_tich_tin(r)
        self.assertEqual(r["gia_m2"], 120000)
        est = r["chi_phi_uoc_tinh"]
        self.assertIsNotNone(est)
        # 3tr + 80*4k (320k) + 100k + 50k + 100k = 3.570.000
        self.assertEqual(est["tong"], 3_570_000)

        r_no_util = _mk_row(2, gia=2500000, m2=20, text="Phòng trọ thoáng mát gần trường")
        phantich.phan_tich_tin(r_no_util)
        self.assertIsNone(r_no_util["chi_phi_uoc_tinh"])

    def test_median_comparison_requires_min_8_samples(self):
        small = [_mk_row(i, gia=2500000, m2=20) for i in range(5)]
        for r in small:
            phantich.phan_tich_tin(r)
        phantich.gan_so_sanh_trung_vi(small, min_samples=8)
        self.assertNotIn("so_sanh_trung_vi", small[0])

        big = [_mk_row(i, gia=2000000 + i * 100000, m2=20) for i in range(10)]
        for r in big:
            phantich.phan_tich_tin(r)
        phantich.gan_so_sanh_trung_vi(big, min_samples=8)
        self.assertIn("so_sanh_trung_vi", big[0])
        self.assertEqual(big[0]["so_sanh_trung_vi"]["n_mau"], 10)

    def test_dedup_merges_cross_post_and_keeps_links(self):
        a = _mk_row(1, nguon="phongtro.vn", sdt="0912345678", dia_chi="Số 15 Ngõ 40 Tạ Quang Bửu",
                    text="Phòng trọ 20m2 khép kín điều hòa nóng lạnh gần Bách Khoa giá 2.5tr LH 0912345678")
        b = _mk_row(2, nguon="muaban.net", sdt="0912345678", dia_chi="15 ngõ 40 Tạ Quang Bửu",
                    text="Cho thuê phòng 20m2 khép kín điều hòa nóng lạnh gần Bách Khoa giá 2.5tr LH 0912345678")
        for r in (a, b):
            phantich.phan_tich_tin(r)
        out = phantich.gop_trung([a, b])
        self.assertEqual(len(out), 1)
        self.assertEqual(out[0]["so_nguon"], 2)
        self.assertEqual(len(out[0]["links_khac"]), 1)

    def test_dedup_does_not_merge_different_rooms_same_building(self):
        a = _mk_row(1, sdt="0912345678", dia_chi="Số 15 Ngõ 40 Tạ Quang Bửu", tieu_de="Cho thuê phòng P101",
                    text="Phòng P101 20m2 khép kín điều hòa giá 2.5tr")
        b = _mk_row(2, sdt="0912345678", dia_chi="Số 15 Ngõ 40 Tạ Quang Bửu", tieu_de="Cho thuê phòng P202",
                    text="Phòng P202 20m2 khép kín điều hòa giá 2.5tr")
        for r in (a, b):
            phantich.phan_tich_tin(r)
        out = phantich.gop_trung([a, b])
        self.assertEqual(len(out), 2)

    def test_risk_warnings_neutral_and_multi_address_phone(self):
        rows = [
            _mk_row(1, sdt="0988111222", dia_chi="Số 1 Bạch Mai", text="Yêu cầu chuyển khoản cọc trước khi xem phòng"),
            _mk_row(2, sdt="0988111222", dia_chi="Số 20 Minh Khai"),
            _mk_row(3, sdt="0988111222", dia_chi="Số 99 Đại La"),
        ]
        for r in rows:
            phantich.phan_tich_tin(r)
        phantich.danh_dau_sdt_nhieu_dia_chi(rows, min_addrs=3)
        joined = " | ".join(rows[0]["canh_bao"])
        self.assertIn("cần kiểm tra", joined.lower())
        self.assertNotIn("lừa đảo", joined.lower())
        self.assertIn("3 địa chỉ", joined)

    def test_score_explanation_present(self):
        r = _mk_row(1, gia=1500000, m2=22, tuoi="Hôm nay", text="Khép kín, điều hòa, nóng lạnh, điện 4k/số")
        phantich.phan_tich_tin(r)
        phantich.cham_diem(r, 1_000_000, 4_000_000, radius_km=2.0, prefs={"khep_kin": "bat_buoc", "nuoi_thu": "bat_buoc"})
        gt = r["giai_thich_diem"]
        self.assertTrue(len(gt["cao"]) >= 1)
        self.assertTrue(any("Nuôi thú cưng" in x for x in gt["thap"]))

    def test_top20_diversity_caps_source_50pct_and_phone_2(self):
        rows = []
        # 18 tin điểm cao từ phongtro.vn, 12 tin điểm thấp hơn từ muaban.net
        for i in range(18):
            rows.append(dict(_mk_row(i, nguon="phongtro.vn", sdt=f"09110000{i // 4:02d}", dia_chi=f"Số {i+1} Phố A"), diem=95 - i))
        for i in range(12):
            rows.append(dict(_mk_row(100 + i, nguon="muaban.net", sdt=f"09220000{i:02d}", dia_chi=f"Số {i+1} Phố B"), diem=70 - i))
        top = phantich.chon_top(rows, 20, per_phone=2, per_addr=2, max_source_ratio=0.5, strict_diversity=True)
        self.assertEqual(len(top), 20)
        from collections import Counter
        sc = Counter(r["nguon"] for r in top)
        pc = Counter(r["sdt"] for r in top)
        self.assertLessEqual(sc["phongtro.vn"], 10)  # <= 50% của Top 20
        self.assertLessEqual(sc["muaban.net"], 10)
        self.assertTrue(all(v <= 2 for v in pc.values()))  # <= 2 tin/SĐT

    def test_top20_fallback_when_insufficient_alternatives(self):
        rows = [dict(_mk_row(i, nguon="phongtro.vn", sdt=f"09110000{i:02d}", dia_chi=f"Số {i+1} Phố A"), diem=90 - i) for i in range(15)]
        top = phantich.chon_top(rows, 20, per_phone=2, max_source_ratio=0.5)
        self.assertEqual(len(top), 15)  # không mất tin khi chỉ có 1 nguồn


if __name__ == "__main__":
    unittest.main()
