import unittest

import nhatro_scraper
import phantich
import relevance


class TestEvalFixes(unittest.TestCase):
    def test_price_does_not_eat_area_after_trieu(self):
        cases = [
            ("Căn full nt 4 triệu 20 m² Giờ tự do", 4_000_000),
            ("Cho thuê phòng 2 triệu 18 m² Phố Vọng", 2_000_000),
            ("Phòng 3 triệu 30 m² Máy lạnh WC riêng", 3_000_000),
            ("Phòng 3 triệu 15 m² Có ban công", 3_000_000),
            ("Phòng 3 triệu 25 m² Không chung chủ", 3_000_000),
        ]
        for txt, expected in cases:
            with self.subTest(txt=txt):
                prices = nhatro_scraper.extract_prices(txt)
                self.assertTrue(prices, f"no prices for {txt!r}")
                self.assertEqual(prices[0], expected)

    def test_bare_meter_distance_and_area_not_parsed_as_millions(self):
        self.assertEqual(nhatro_scraper.extract_prices("cách đường lớn 50m, phòng 3tr2 chưa chia"), [3_200_000])
        self.assertEqual(nhatro_scraper.extract_prices("phòng khép kín 25m Minh Khai, 3.2 triệu 25 m²"), [3_200_000])
        self.assertEqual(nhatro_scraper.extract_prices("ngang 9,9m, hai mặt tiền đường 5,5m"), [])

    def test_price_range_preserves_order_and_skips_discount(self):
        self.assertEqual(nhatro_scraper.extract_prices("Phòng cho thuê giá chỉ 2.2 - 3.7 triệu/tháng"), [2_200_000, 3_700_000])
        self.assertEqual(nhatro_scraper.extract_prices("Giá từ: 1,7 triệu -> 2,5 triệu/tháng"), [1_700_000, 2_500_000])
        # Discount amount "giảm hơn 1trieu" and old price "từ 8trieu xuống" must not be extracted as rent
        prices = nhatro_scraper.extract_prices("Giá 5xxtr - 6xxtr. Đang khuyến mãi giảm hơn 1trieu từ 8trieu xuống.")
        self.assertNotIn(1_000_000, prices)
        self.assertNotIn(8_000_000, prices)

    def test_ban_lo_goc_stays_rejected(self):
        txt = nhatro_scraper.norm("Bán lô góc tặng nhà mái thái 2 phòng ngủ Hòa Minh Đà Nẵng")
        self.assertEqual(phantich.loai_hinh_cua(txt), "Bán/Sang nhượng")

    def test_co_ban_nha_cho_thue_not_classified_as_sell(self):
        txt = nhatro_scraper.norm("Cho thuê phòng 15m2. Thông tin cơ bản nhà cho thuê: Điện 4k/số")
        self.assertEqual(phantich.loai_hinh_cua(txt), "Phòng trọ")
        # Real sale ad stays Bán/Sang nhượng
        self.assertEqual(phantich.loai_hinh_cua(nhatro_scraper.norm("Cần bán nhà mặt tiền 3 tỷ")), "Bán/Sang nhượng")
        self.assertEqual(phantich.loai_hinh_cua(nhatro_scraper.norm("Bán đất nền 100m2 giá rẻ")), "Bán/Sang nhượng")

    def test_commercial_collab_and_showroom_classified_commercial(self):
        txt = nhatro_scraper.norm("GÓC CHO THUÊ / HỢP TÁC KINH DOANH. Hợp làm cafe, spa, showroom, siêu thị mini")
        self.assertEqual(phantich.loai_hinh_cua(txt), "Mặt bằng/Văn phòng")
        # University name "Kinh doanh và Công nghệ" must NOT trigger Mặt bằng
        uni = nhatro_scraper.norm("Phòng trọ gần Đại học Kinh doanh và Công nghệ, giá 2tr5")
        self.assertEqual(phantich.loai_hinh_cua(uni), "Phòng trọ")

    def test_nguyen_can_hashtag_not_apartment(self):
        txt = nhatro_scraper.norm("16 triệu/tháng 36m2 2 tầng 3PN 2WC #chothue #nhanguyencan #quan10")
        self.assertEqual(phantich.loai_hinh_cua(txt), "Nguyên căn")

    def test_relevance_accepts_short_rental_cards_and_rejects_cho_ghep_cargo(self):
        # Real short cards from rental sites
        self.assertTrue(relevance.is_rental_listing("Căn full nt mặt tiền Hàn Hải Nguyên 4 triệu 20 m² Giờ tự do Full NT"))
        self.assertTrue(relevance.is_rental_listing("Phòng Trung Tâm TP 2.2 triệu 25 m² Có gác"))
        self.assertTrue(relevance.is_rental_listing("TÌM PHÒNG MỸ ĐÌNH? CÓ NGAY CCMN 30 PHÚ MỸ GIÁ CHỈ 3TR7"))
        self.assertTrue(relevance.is_rental_listing("[GÓC PASS TRỌ] cần pass lại trọ 2tr8/th"))
        # Cargo sharing "cho ghép" must NOT match "ở ghép"
        self.assertFalse(relevance.is_rental_listing("Có bác xe tải hay xe bán tải nào về cho ghép với ạ Cho e xin giá cước"))

    def test_area_ignores_mezzanine_and_total_subareas(self):
        rec = {
            "tieu_de": "PHÒNG TRỌ SINH VIÊN 20M2",
            "noi_dung": "5 2 triệu/tháng 20 m² - DIỆN TÍCH 20M2, CÓ GÁC LỬNG 10M2 ( TỔNG 30 M2)",
            "dien_tich": "",
        }
        phantich.phan_tich_tin(rec)
        self.assertEqual(rec.get("m2"), 20.0)


if __name__ == "__main__":
    unittest.main()
