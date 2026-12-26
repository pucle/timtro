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


if __name__ == "__main__":
    unittest.main()
