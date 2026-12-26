"""Test tái hiện lỗi ĐỢT 2 (độ chính xác parser & phân loại)."""
import os
import unittest

os.environ["TIMTRO_NO_AUTOAPP"] = "1"

import nhatro_scraper as core
import phantich
import relevance


class TestBatch2Accuracy(unittest.TestCase):
    def test_item6_dimension_not_parsed_as_price(self):
        txt = "CHO THUÊ NHÀ NGUYÊN CĂN Hẻm Thành Thái DT: 3,5m x 15m, 7m × 6m. Giá: 20tr / tháng"
        prices = core.extract_prices(txt)
        self.assertNotIn(3_500_000, prices, f"3,5m x 15m misparsed as price: {prices}")
        self.assertNotIn(7_000_000, prices, f"7m x 6m misparsed as price: {prices}")
        self.assertIn(20_000_000, prices)

        # Cũng kiểm tra định dạng '2.5m' đứng sau 'rộng'/'dài'
        self.assertNotIn(2_500_000, core.extract_prices("Phòng rộng 2,5m x 4m, giá 3 triệu/tháng"))

    def test_item7_pass_and_room_not_sell_or_commercial(self):
        c48 = "Còn 1 phòng cho thuê, đặt điểm như sau: Phòng tầng 2, khu nhà 2 mặt tiền, giờ tự do"
        c52 = "Phòng trọ mới xây 100%, hỗ trợ giá rẻ cho các bạn, nhận giữ cọc tới hết tháng 12"
        c56 = "PASS PHÒNG TRỌ 376 Khương Đình. Mình chuyển về quê nên cần tìm bạn nhận pass lại phòng đang ở."
        self.assertEqual(phantich.loai_hinh_cua(phantich.norm(c48)), "Phòng trọ")
        self.assertEqual(phantich.loai_hinh_cua(phantich.norm(c52)), "Phòng trọ")
        self.assertEqual(phantich.loai_hinh_cua(phantich.norm(c56)), "Phòng trọ")
        # Tin bán / đất / mặt bằng thật vẫn PHẢI bị loại
        self.assertEqual(phantich.loai_hinh_cua(phantich.norm("Cần bán nhà mặt phố Cầu Giấy 4 tầng 12 tỷ")), "Bán/Sang nhượng")
        self.assertEqual(phantich.loai_hinh_cua(phantich.norm("Cho thuê đất trống làm kho xưởng 500m2")), "Mặt bằng/Văn phòng")
        self.assertEqual(phantich.loai_hinh_cua(phantich.norm("Sang nhượng cửa hàng cafe đang kinh doanh")), "Mặt bằng/Văn phòng")
        self.assertEqual(phantich.loai_hinh_cua(phantich.norm("Bán căn hộ Vinhomes Smart City 2PN giá 3 tỷ")), "Bán/Sang nhượng")

    def test_item8_filter_non_rental_junk_and_nightly_prices(self):
        c103 = "NHÀ LẮP GHÉP PANEL 7M × 6M – THIẾT KẾ HIỆN ĐẠI, 2 PHÒNG NGỦ, TRỌN GÓI 273 TRIỆU đồng"
        c104 = "Bị mạo danh, chặn xuất cảnh, người dân kiện cơ quan đăng ký kinh doanh đòi hơn 874 triệu đồng"
        c87 = "Ở M Village 1 đêm: 4 bài học vận hành tôi mang về. Chuỗi vừa gọi vốn thành công 26 triệu USD từ Mizuho"
        c79 = "Studio giá 900k/ đêm ( tháng 17-19triệu ), 3 phòng ngủ 2triệu-2tr3 / đêm"
        self.assertFalse(relevance.is_rental_listing(c103), "Prefab house ad should be rejected")
        self.assertFalse(relevance.is_rental_listing(c104), "News article should be rejected")
        self.assertFalse(relevance.is_rental_listing(c87), "Hotel review / fundraising article should be rejected")
        # Giá theo đêm & USD không được tính là giá thuê tháng
        p79 = core.extract_prices(c79)
        self.assertNotIn(900_000, p79, f"Nightly 900k/đêm leaked: {p79}")
        self.assertNotIn(2_000_000, p79, f"Nightly 2tr/đêm leaked: {p79}")
        self.assertNotIn(2_300_000, p79, f"Nightly 2tr3/đêm leaked: {p79}")
        self.assertNotIn(26_000_000, core.extract_prices(c87), "26 triệu USD leaked as rent")

    def test_item9_ambiguous_multi_area_and_multi_price(self):
        # #95: Hai diện tích khác nhau (25m2 vs 35m2) -> không tự đoán, để None ("chưa rõ")
        r95 = {"van_ban": "CHO THUÊ PHÒNG Diện tích: 25m² LH 09xx Diện tích 35m2 Giá thuê 3.500.000đ/tháng",
               "tieu_de": "", "dien_tich": "", "gia_so": 3_500_000}
        phantich.phan_tich_tin(r95)
        self.assertIsNone(r95["m2"], f"Conflicting areas 25 vs 35 should yield None, got {r95['m2']}")
        self.assertTrue(r95.get("dien_tich_mo_ho"))

        # #100: Giá đồ thanh lý ("tủ lạnh 1,1tr", "tủ nhựa 950k") không lẫn vào giá phòng
        c100 = "Pass trọ gác lửng 1800k, điện 3.5k\nNệm m2x2m + pallet 400k\nTủ nhựa 3 cánh 950k\ntủ lạnh toshiba 1,1tr"
        p100 = core.extract_prices(c100)
        self.assertIn(1_800_000, p100)
        self.assertNotIn(1_100_000, p100, f"Fridge price 1,1tr leaked: {p100}")
        self.assertNotIn(950_000, p100, f"Wardrobe price 950k leaked: {p100}")

        # Tin nhiều mức giá phòng không chắc chắn -> gắn cờ gia_mo_ho + ghi chú
        r_amb = {"van_ban": "Cho thuê nhiều phòng giá 2tr hoặc 3,5tr/tháng, LH trực tiếp",
                 "tieu_de": "", "dien_tich": "", "gia": "2.000.000 / 3.500.000", "gia_so": 2_000_000}
        phantich.phan_tich_tin(r_amb)
        self.assertTrue(r_amb.get("gia_mo_ho"))


if __name__ == "__main__":
    unittest.main()
