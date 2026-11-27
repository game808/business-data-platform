from types import SimpleNamespace
import tempfile
import unittest
from concurrent.futures import ThreadPoolExecutor
from datetime import date
from pathlib import Path
from threading import Event
from unittest.mock import Mock, patch

import app
import dashboards
from dashboard_cache import DashboardCache
from storage import init_storage, save_dataset, delete_dataset, get_dataset_revision, save_analysis
from auth_helpers import authenticated


class DashboardCacheTests(unittest.TestCase):
    def test_cache_hit_none_and_year_isolation_with_bounded_size(self):
        cache = DashboardCache(limit=2)
        compute = Mock(return_value=None)
        self.assertIsNone(cache.get(("rights", 2026), lambda: 1, compute))
        cache.get(("rights", 2026), lambda: 1, compute)
        self.assertEqual(compute.call_count, 1)
        cache.get(("rights", 2025), lambda: 1, compute)
        cache.get(("topup", 2026), lambda: 1, compute)
        self.assertEqual(len(cache.values), 2)
        cache.get(("rights", 2026), lambda: 1, compute)
        self.assertEqual(compute.call_count, 4)

    def test_saved_results_survive_memory_reset_and_follow_data_revision(self):
        with tempfile.TemporaryDirectory() as directory, patch("storage.DB_PATH", Path(directory) / "test.db"):
            init_storage()
            version = [1]
            compute = Mock(side_effect=lambda: {"amount": version[0] * 10})
            first = DashboardCache(namespace="dashboard-result-test")
            self.assertEqual(first.get("micro", lambda: version[0], compute), {"amount": 10})
            restarted = DashboardCache(namespace="dashboard-result-test")
            self.assertEqual(restarted.get("micro", lambda: version[0], compute), {"amount": 10})
            compute.assert_called_once()
            version[0] = 2
            self.assertEqual(restarted.get("micro", lambda: version[0], compute), {"amount": 20})
            self.assertEqual(compute.call_count, 2)

    def test_mutation_during_compute_retries_and_errors_are_not_cached(self):
        version = [1]
        cache = DashboardCache()
        def compute():
            value = version[0]
            version[0] = 2
            return value
        self.assertEqual(cache.get("x", lambda: version[0], compute), 2)
        with self.assertRaises(ValueError):
            cache.get("error", lambda: 2, Mock(side_effect=ValueError("failed")))
        self.assertEqual(cache.get("error", lambda: 2, lambda: 3), 3)

    def test_concurrent_identical_requests_compute_once(self):
        cache = DashboardCache()
        started, release = Event(), Event()
        def calculate():
            started.set()
            self.assertTrue(release.wait(2))
            return 10
        compute = Mock(side_effect=calculate)
        with ThreadPoolExecutor(max_workers=2) as pool:
            first = pool.submit(cache.get, "x", lambda: 1, compute)
            self.assertTrue(started.wait(2))
            second = pool.submit(cache.get, "x", lambda: 1, compute)
            release.set()
            self.assertEqual(first.result(), 10)
            self.assertEqual(second.result(), 10)
        compute.assert_called_once()

    def test_upload_replace_delete_and_whitelist_invalidate_but_reports_do_not(self):
        with tempfile.TemporaryDirectory() as directory, patch("storage.DB_PATH", Path(directory) / "test.db"), \
                patch.object(dashboards, "DASHBOARD_CACHE", DashboardCache()), patch.object(dashboards, "WHITELIST_PATH") as whitelist, \
                patch.object(dashboards, "_latest_dashboard", return_value={"amount": 10}) as compute:
            whitelist.read_bytes.return_value = b"original rules"
            init_storage()
            initial = get_dataset_revision()
            init_storage()
            self.assertEqual(initial, get_dataset_revision())
            app._cached_latest_dashboard("micro_topup")
            app._cached_latest_dashboard("micro_topup")
            self.assertEqual(compute.call_count, 1)
            save_dataset("x", "x.csv", [{"amount": 1}], {})
            self.assertNotEqual(initial, get_dataset_revision())
            app._cached_latest_dashboard("micro_topup")
            self.assertEqual(compute.call_count, 2)
            save_analysis("x", {}, {"summary": {}, "quality": {}})
            app._cached_latest_dashboard("micro_topup")
            self.assertEqual(compute.call_count, 2)
            # 同 ID、同秒、同行数替换依然失效。
            save_dataset("x", "x.csv", [{"amount": 2}], {})
            app._cached_latest_dashboard("micro_topup")
            self.assertEqual(compute.call_count, 3)
            whitelist.read_bytes.return_value = b"updated aliases"
            app._cached_latest_dashboard("micro_topup")
            self.assertEqual(compute.call_count, 4)
            delete_dataset("x")
            app._cached_latest_dashboard("micro_topup")
            self.assertEqual(compute.call_count, 5)

    def test_endpoint_only_computes_requested_business(self):
        handler = app.DashboardHandler.__new__(app.DashboardHandler)
        handler.headers = {"Host": "127.0.0.1:8765"}
        handler.server = SimpleNamespace(server_port=8765, server_address=("127.0.0.1", 8765))
        handler.path = "/api/fixed-dashboards?businessType=qinghai_topup&year=2025"
        handler._json = Mock()
        handler._error = Mock()
        with patch.object(app, "_cached_latest_dashboard", return_value={"amount": 30}) as compute:
            with authenticated():
                handler.do_GET()
        compute.assert_called_once_with("qinghai_topup", 2025)
        handler._json.assert_called_once_with(200, {"dashboards": {"qinghai_topup": {"amount": 30}}})

    def test_business_analysis_endpoint_returns_compact_summaries_for_all_types(self):
        handler = app.DashboardHandler.__new__(app.DashboardHandler)
        handler.headers = {"Host": "127.0.0.1:8765"}
        handler.server = SimpleNamespace(server_port=8765, server_address=("127.0.0.1", 8765))
        handler.path = "/api/business-analysis"
        handler._json = Mock()
        handler._error = Mock()
        with patch.object(app, "_cached_business_analysis", side_effect=lambda kind: {"businessType": kind}) as compute:
            with authenticated():
                handler.do_GET()
        self.assertEqual(compute.call_count, len(app.DASHBOARD_TYPES))
        payload = handler._json.call_args.args[1]["dashboards"]
        self.assertEqual(set(payload), set(app.DASHBOARD_TYPES))

    def test_business_analysis_can_load_one_card_without_waiting_for_other_types(self):
        handler = app.DashboardHandler.__new__(app.DashboardHandler)
        handler.headers = {"Host": "127.0.0.1:8765"}
        handler.server = SimpleNamespace(server_port=8765, server_address=("127.0.0.1", 8765))
        handler.path = "/api/business-analysis?businessType=micro_topup"
        handler._json = Mock()
        handler._error = Mock()
        with patch.object(app, "_cached_business_analysis", return_value={"businessType": "micro_topup"}) as compute:
            with authenticated():
                handler.do_GET()
        compute.assert_called_once_with("micro_topup")
        handler._json.assert_called_once_with(200, {"dashboards": {"micro_topup": {"businessType": "micro_topup"}}})
        handler.path = "/api/business-analysis?businessType=invalid"
        with patch.object(app, "_cached_business_analysis") as compute:
            with authenticated():
                handler.do_GET()
        compute.assert_not_called()
        handler._error.assert_called_once_with(400, "未知业务分类")

    def test_new_business_day_invalidates_cached_cutoff(self):
        cutoff = [date(2026, 9, 5)]
        with patch.object(dashboards, "DASHBOARD_CACHE", DashboardCache()), \
                patch.object(dashboards, "WHITELIST_PATH") as whitelist, \
                patch.object(dashboards, "get_dataset_revision", return_value=("db", 1)), \
                patch.object(dashboards, "_reporting_cutoff_date", side_effect=lambda: cutoff[0]), \
                patch.object(dashboards, "_latest_dashboard", return_value={"amount": 10}) as compute:
            whitelist.read_bytes.return_value = b"rules"
            app._cached_latest_dashboard("qinghai_topup")
            app._cached_latest_dashboard("qinghai_topup")
            self.assertEqual(compute.call_count, 1)
            cutoff[0] = date(2026, 9, 6)
            app._cached_latest_dashboard("qinghai_topup")
            self.assertEqual(compute.call_count, 2)

    def test_metadata_skips_unrelated_file_decompression(self):
        with patch("dashboards.list_datasets", return_value=[{"datasetId": "x", "businessType": "manager_topup"}]), \
                patch("dashboards.get_dataset") as get:
            self.assertIsNone(app._latest_dashboard("micro_topup"))
        get.assert_not_called()


if __name__ == "__main__":
    unittest.main()
