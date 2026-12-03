"""权益产品预测配置：校验、版本化保存、空值处理。"""
import tempfile
import unittest
from pathlib import Path

import rights_forecast
import storage


class RightsForecastTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory()
        self.original = storage.DB_PATH
        storage.DB_PATH = Path(self.temp.name) / 'forecast.db'
        storage.init_storage()

    def tearDown(self):
        storage.DB_PATH = self.original
        self.temp.cleanup()

    def _series(self, value=65.0):
        return [value] * rights_forecast.MONTHS

    def test_empty_until_first_save(self):
        self.assertEqual(rights_forecast.view(), {'version': 0, 'products': {}, 'updatedAt': None})

    def test_save_and_version_bump(self):
        first = rights_forecast.save({'version': 0, 'products': {
            '上海移动': {'retention': self._series(70), 'refund': self._series(8)}}})
        self.assertEqual(first['version'], 1)
        self.assertEqual(first['products']['上海移动']['retention'][0], 70.0)
        second = rights_forecast.save({'version': 1, 'products': {
            '上海移动': {'retention': self._series(66), 'refund': self._series(9)}}})
        self.assertEqual(second['version'], 2)
        self.assertEqual(second['products']['上海移动']['refund'][11], 9.0)

    def test_stale_version_is_rejected(self):
        rights_forecast.save({'version': 0, 'products': {}})
        with self.assertRaises(ValueError):
            rights_forecast.save({'version': 0, 'products': {}})

    def test_series_must_have_twelve_months(self):
        with self.assertRaises(ValueError):
            rights_forecast.save({'version': 0, 'products': {
                '广西': {'retention': [65.0] * 11, 'refund': self._series()}}})

    def test_rate_range_and_partial_values(self):
        with self.assertRaises(ValueError):
            rights_forecast.save({'version': 0, 'products': {
                '山西锦江': {'retention': [120.0] * 12, 'refund': self._series()}}})
        saved = rights_forecast.save({'version': 0, 'products': {
            '山西锦江': {'retention': [None] * 11 + [50], 'refund': [None] * 12}}})
        self.assertEqual(saved['products']['山西锦江']['retention'][11], 50.0)
        self.assertIsNone(saved['products']['山西锦江']['retention'][0])

    def test_product_can_reuse_another_products_forecast(self):
        saved = rights_forecast.save({'version': 0, 'products': {
            '山西锦江': {'retention': self._series(70), 'refund': self._series(9)},
            '山西龙腾': {'sharedFrom': '山西锦江'}}})
        self.assertEqual(saved['products']['山西龙腾']['sharedFrom'], '山西锦江')
        self.assertEqual(saved['products']['山西龙腾']['retention'][0], 70.0)
        self.assertEqual(saved['products']['山西龙腾']['refund'][11], 9.0)

    def test_reuse_rejects_self_chain_and_missing_source(self):
        with self.assertRaises(ValueError):
            rights_forecast.save({'version': 0, 'products': {
                '山西锦江': {'sharedFrom': '山西锦江'}}})
        with self.assertRaises(ValueError):
            rights_forecast.save({'version': 0, 'products': {
                '山西锦江': {'retention': self._series(70), 'refund': self._series(9)},
                '山西龙腾': {'sharedFrom': '山西锦江'},
                '河北': {'sharedFrom': '山西龙腾'}}})
        with self.assertRaises(ValueError):
            rights_forecast.save({'version': 0, 'products': {
                '山西龙腾': {'sharedFrom': '不存在的产品'}}})

    def test_all_empty_products_are_dropped(self):
        saved = rights_forecast.save({'version': 0, 'products': {
            '河北': {'retention': [None] * 12, 'refund': [None] * 12}}})
        self.assertEqual(saved['products'], {})


if __name__ == '__main__':
    unittest.main()
