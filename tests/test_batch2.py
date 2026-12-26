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


if __name__ == "__main__":
    unittest.main()
