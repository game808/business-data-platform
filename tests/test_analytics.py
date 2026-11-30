import copy
import io
import tempfile
import unittest
import zipfile
from pathlib import Path
from unittest.mock import patch

from analytics import ROW_COUNT_METRIC, analyze, business_report, infer_business_mapping, infer_schema, parse_date, parse_number, read_csv_bytes, read_xlsx_bytes
from app import _aggregate_standardized_rows, _build_rights_retention, _combine_business_datasets, _distributor_period_tables, _entity_tables, _filename_business_type, _fixed_dashboard, _manual_entry_record, _monthly_dataset_groups, _standardize_business_rows, _statistics_records
import storage


class AnalyticsTests(unittest.TestCase):
    def setUp(self):
        self.rows = [
            {"日期": "2024-01-01", "地区": "华东", "销售额": "100"},
            {"日期": "2024-02-01", "地区": "华东", "销售额": "120"},
            {"日期": "2025-01-01", "地区": "华东", "销售额": "150"},
            {"日期": "2025-01-05", "地区": "华南", "销售额": "50"},
            {"日期": "2025-02-01", "地区": "华东", "销售额": "180"},
            {"日期": "2025-02-03", "地区": "华南", "销售额": "60"},
        ]

    def test_monthly_overall_yoy_and_mom(self):
        result = analyze(
            self.rows,
            date_column="日期",
            metric_column="销售额",
            dimensions=["地区"],
        )
        summary = result["summary"]
        self.assertEqual(summary["latestPeriod"], "2025-02")
        self.assertEqual(summary["value"], 240)
        self.assertAlmostEqual(summary["momRate"], 0.2)
        self.assertAlmostEqual(summary["yoyRate"], 1.0)

    def test_dimension_comparison_uses_same_dimension(self):
        result = analyze(
            self.rows,
            date_column="日期",
            metric_column="销售额",
            dimensions=["地区"],
        )
        east = next(row for row in result["breakdown"] if row["地区"] == "华东")
        self.assertAlmostEqual(east["momRate"], 0.2)
        self.assertAlmostEqual(east["yoyRate"], 0.5)

    def test_parsers_and_schema(self):
        self.assertEqual(str(parse_date("2025年2月")), "2025-02-01")
        self.assertEqual(str(parse_date("2026-08-01 23:46:21.999999")), "2026-08-01")
        self.assertEqual(parse_number("(1,200.50)"), -1200.5)
        self.assertAlmostEqual(parse_number("12.5%"), 0.125)
        schema = infer_schema(self.rows)
        self.assertEqual(schema["suggested"]["dateColumn"], "日期")
        self.assertEqual(schema["suggested"]["metricColumn"], "销售额")

    def test_manager_topup_prefers_face_value_over_discounted_payment(self):
        rows = [{
            "话费充值时间": "2026-08-01 10:00:00",
            "地市": "海西",
            "渠道经理": "甲",
            "话费金额(元)": 100,
            "支付金额(元)": 98.5,
        }]
        mapping = infer_business_mapping(rows, "manager_topup")
        self.assertEqual(mapping["fields"]["amount"], "话费金额(元)")
        report = business_report(
            rows,
            business_type="manager_topup",
            date_column=mapping["dateColumn"],
            fields=mapping["fields"],
            grain="month",
        )
        self.assertEqual(report["summary"]["amount"], 100)

    def test_delete_dataset_also_removes_related_history(self):
        original_path = storage.DB_PATH
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                storage.DB_PATH = Path(temp_dir) / "dashboard.db"
                storage.init_storage()
                storage.save_dataset("d1", "错误数据.csv", [{"日期": "2026-01-01"}], {"businessType": "rights_product"})
                storage.save_analysis("d1", {"grain": "day"}, {"summary": {"latestPeriod": "2026-01-01"}, "quality": {}})
                deleted = storage.delete_dataset("d1")
                self.assertEqual(deleted["fileName"], "错误数据.csv")
                self.assertIsNone(storage.get_dataset("d1"))
                self.assertEqual(storage.list_history(), [])
        finally:
            storage.DB_PATH = original_path

    def test_decoded_dataset_cache_is_invalidated_on_replace(self):
        original_path = storage.DB_PATH
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                storage.DB_PATH = Path(temp_dir) / "dashboard.db"
                storage.init_storage()
                storage.save_dataset("same", "first.csv", [{"值": 1}], {})
                self.assertEqual(storage.get_dataset("same")["records"][0]["值"], 1)
                storage.save_dataset("same", "second.csv", [{"值": 2}], {})
                self.assertEqual(storage.get_dataset("same")["records"][0]["值"], 2)
        finally:
            storage.DB_PATH = original_path
            storage._get_dataset_cached.cache_clear()

    def test_history_groups_daily_uploads_into_one_business_month(self):
        original_path = storage.DB_PATH
        try:
            with tempfile.TemporaryDirectory() as temp_dir:
                storage.DB_PATH = Path(temp_dir) / "dashboard.db"
                storage.init_storage()
                base_schema = {"businessType": "manager_topup", "fileSize": 120, "storageName": "manager_1.xlsx"}
                storage.save_dataset("m1", "9月1日.xlsx", [{"日期": "2026-09-01", "地市": "海西", "客户经理": "甲", "充值金额": 10}], base_schema)
                storage.save_dataset("m2", "9月2日.xlsx", [{"日期": "2026-09-02", "地市": "海西", "客户经理": "乙", "充值金额": 20}], {**base_schema, "storageName": "manager_2.xlsx"})
                groups = _monthly_dataset_groups()
                self.assertEqual(len(groups), 1)
                self.assertEqual(groups[0]["month"], "2026-09")
                self.assertEqual(groups[0]["sourceFileCount"], 2)
                self.assertEqual(groups[0]["rowCount"], 2)
                self.assertEqual(groups[0]["fileSize"], 240)
        finally:
            storage.DB_PATH = original_path
            storage._get_dataset_cached.cache_clear()

    def test_daily_previous_day_and_same_day_last_year(self):
        rows = [
            {"日期": "2024-08-25", "指标": 100},
            {"日期": "2025-08-24", "指标": 120},
            {"日期": "2025-08-25", "指标": 150},
        ]
        result = analyze(rows, date_column="日期", metric_column="指标", grain="day")
        self.assertEqual(result["summary"]["latestPeriod"], "2025-08-25")
        self.assertAlmostEqual(result["summary"]["momRate"], 0.25)
        self.assertAlmostEqual(result["summary"]["yoyRate"], 0.5)

    def test_csv_mixed_newlines_and_quoted_newline(self):
        payload = '日期,说明,金额\r2025-01-01,"第一行\n第二行",100\r\n2025-01-02,正常,120\n'.encode("utf-8")
        rows = read_csv_bytes(payload)
        self.assertEqual(len(rows), 2)
        self.assertEqual(rows[0]["金额"], "100")
        self.assertIn("第二行", rows[0]["说明"])

    def test_record_count_does_not_sum_numeric_values(self):
        rows = [
            {"日期": "2025-08-25", "产品": "A", "金额": 654223},
            {"日期": "2025-08-25", "产品": "A", "金额": 154330},
            {"日期": "2025-08-25", "产品": "B", "金额": None},
        ]
        result = analyze(
            rows,
            date_column="日期",
            metric_column=ROW_COUNT_METRIC,
            dimensions=["产品"],
            grain="day",
        )
        self.assertEqual(result["summary"]["value"], 3)
        breakdown = {row["产品"]: row["value"] for row in result["breakdown"]}
        self.assertEqual(breakdown, {"A": 2, "B": 1})

    def test_micro_topup_quarter_report(self):
        rows = [
            {"日期": "2025-01-01", "分销商": "甲", "充值金额": 90, "面值": 100, "进货渠道": "上游A"},
            {"日期": "2025-02-01", "分销商": "甲", "充值金额": 45, "面值": 50, "进货渠道": "上游B"},
            {"日期": "2025-04-01", "分销商": "甲", "充值金额": 180, "面值": 100, "进货渠道": "上游A"},
            {"日期": "2025-04-02", "分销商": "甲", "充值金额": 180, "面值": 100, "进货渠道": "上游A"},
        ]
        result = business_report(
            rows,
            business_type="micro_topup",
            date_column="日期",
            fields={"distributor": "分销商", "amount": "充值金额", "face_value": "面值", "purchase_channel": "进货渠道"},
            grain="quarter",
        )
        self.assertEqual(result["summary"]["latestPeriod"], "2025-Q2")
        self.assertEqual(result["summary"]["count"], 2)
        self.assertEqual(result["summary"]["amount"], 360)
        self.assertEqual(result["sections"]["distributorTotals"][0]["amount"], 360)
        self.assertEqual(result["sections"]["channelFaces"][0]["count"], 2)
        self.assertGreaterEqual(
            result["sections"]["distributorTotals"][0]["amount"],
            result["sections"]["distributorTotals"][-1]["amount"],
        )
        self.assertGreaterEqual(
            result["sections"]["distributorFaces"][0]["amount"],
            result["sections"]["distributorFaces"][-1]["amount"],
        )
        self.assertGreaterEqual(
            result["sections"]["channelFaces"][0]["amount"],
            result["sections"]["channelFaces"][-1]["amount"],
        )

        filtered = business_report(
            rows,
            business_type="micro_topup",
            date_column="日期",
            fields={"distributor": "分销商", "amount": "充值金额", "face_value": "面值", "purchase_channel": "进货渠道"},
            grain="day",
            date_from="2025-04-02",
            date_to="2025-04-02",
            distributor_filter="甲",
        )
        self.assertEqual(filtered["summary"]["count"], 1)
        self.assertEqual(filtered["summary"]["amount"], 180)

    def test_micro_topup_profit_rules_and_quality(self):
        rows = [
            {"日期": "2026-01-01", "分销商": "甲", "充值金额": 100, "进货价": 92, "面值": 100, "进货渠道": "全国移动小额"},
            {"日期": "2026-01-02", "分销商": "乙", "充值金额": 100, "进货价": 93, "面值": 100, "进货渠道": "青海移动(文航)"},
            {"日期": "2026-02-01", "分销商": "甲", "充值金额": 100, "进货价": 90, "面值": 100, "进货渠道": "润普54"},
            {"日期": "2026-02-02", "分销商": "乙", "充值金额": 50, "进货价": 45, "面值": 50, "进货渠道": "快快收"},
            {"日期": "2026-02-03", "分销商": "乙", "充值金额": 100, "进货价": 90, "面值": 100, "进货渠道": "其他渠道"},
            {"日期": "2026-02-04", "分销商": "丙", "充值金额": 100, "进货价": 90, "面值": 100, "进货渠道": ""},
        ]
        mapping = infer_business_mapping(rows, "micro_topup")
        self.assertEqual(mapping["fields"]["purchase_price"], "进货价")
        result = business_report(
            rows,
            business_type="micro_topup",
            date_column="日期",
            fields=mapping["fields"],
            grain="month",
        )
        self.assertEqual(result["summary"]["profit"], 10)
        self.assertAlmostEqual(result["summary"]["profitPeriodRate"], -1 / 3)
        self.assertEqual(result["quality"]["profitValidRows"], 5)
        self.assertEqual(result["quality"]["missingProfitChannelRows"], 1)
        february_distributors = {
            row["distributor"]: row["profit"]
            for row in result["sections"]["distributorTotals"]
            if row["period"] == "2026-02"
        }
        self.assertAlmostEqual(february_distributors["甲"], 4)
        self.assertAlmostEqual(february_distributors["乙"], 6)

    def test_micro_topup_amount_uses_sales_price(self):
        rows = [
            {"日期": "2026-09-01", "分销商": "甲", "充值金额": 100, "销售价": 96,
             "进货价": 90, "面值": 100, "进货渠道": "全国移动小额"},
            {"日期": "2026-09-01", "分销商": "乙", "充值金额": 50, "销售价": 48,
             "进货价": 45, "面值": 50, "进货渠道": "其他渠道"},
        ]
        mapping = infer_business_mapping(rows, "micro_topup")
        self.assertEqual(mapping["fields"]["amount"], "销售价")
        result = business_report(
            rows, business_type="micro_topup", date_column="日期",
            fields=mapping["fields"], grain="month",
        )
        self.assertEqual(result["summary"]["amount"], 144)
        self.assertEqual(
            sum(row["amount"] for row in result["sections"]["distributorTotals"]),
            144,
        )

    def test_qinghai_topup_amount_uses_face_value(self):
        rows = [
            {"日期": "2026-09-01", "分销商": "甲", "充值金额": 96, "销售价": 95,
             "进货价": 90, "面值": 100, "进货渠道": "青海移动(文航)"},
            {"日期": "2026-09-02", "分销商": "乙", "充值金额": 48, "销售价": 47,
             "进货价": 45, "面值": 50, "进货渠道": "青海移动(文航)"},
        ]
        mapping = infer_business_mapping(rows, "qinghai_topup")
        self.assertEqual(mapping["fields"]["amount"], "面值")
        result = business_report(
            rows, business_type="qinghai_topup", date_column="日期",
            fields=mapping["fields"], grain="month",
        )
        self.assertEqual(result["summary"]["amount"], 150)

    def test_manager_keeps_all_names_and_months(self):
        rows = [
            {"日期": "2026-09-01", "地市": "海西", "客户经理": "刘述伟", "充值金额": 100},
            {"日期": "2026-10-01", "地市": "海西", "客户经理": "刘述伟", "充值金额": 300},
            {"日期": "2026-10-01", "地市": "海西", "客户经理": "其他经理", "充值金额": 200},
        ]
        records, scope = _statistics_records({
            "fileName": "客户经理.xlsx", "records": rows,
            "schema": {"businessType": "manager_topup"},
        })
        self.assertEqual([row["客户经理"] for row in records], ["其他经理"])
        self.assertEqual(scope["excludedManagerRows"], 0)

    def test_henan_happy_profit_ignores_six_percent_fee(self):
        rows = [
            {"日期": "2026-02-01", "分销商": "河南开心连连", "销售价": 100,
             "进货价": 90, "面值": 100, "进货渠道": "其他渠道"},
            {"日期": "2026-02-02", "分销商": "河南开心连连", "销售价": 50,
             "进货价": 45, "面值": 50, "进货渠道": ""},
            {"日期": "2026-02-03", "分销商": "其他分销商", "销售价": 100,
             "进货价": 90, "面值": 100, "进货渠道": "其他渠道"},
        ]
        mapping = infer_business_mapping(rows, "micro_topup")
        result = business_report(
            rows, business_type="micro_topup", date_column="日期",
            fields=mapping["fields"], grain="month",
        )
        profits = {
            row["distributor"]: row["profit"]
            for row in result["sections"]["distributorTotals"]
        }
        self.assertEqual(profits["河南开心连连"], 15)
        self.assertAlmostEqual(profits["其他分销商"], 4)
        self.assertEqual(result["quality"]["missingProfitChannelRows"], 0)

    def test_amount_only_distributor_counts_amount_without_profit(self):
        """内部测试账号（山西退费充值）只计金额、不计利润。"""
        import business_rules as rules_module
        rows = [
            {"日期": "2026-02-01", "分销商": "内部测试账号", "销售价": 100,
             "进货价": 100, "面值": 100, "进货渠道": "全国移动小额"},
            {"日期": "2026-02-02", "分销商": "正常分销商", "销售价": 100,
             "进货价": 90, "面值": 100, "进货渠道": "其他渠道"},
        ]
        mapping = infer_business_mapping(rows, "micro_topup")
        rules = copy.deepcopy(rules_module.load_rules())
        rules['profitRules']['profitExcludedDistributors'] = ['内部测试账号']

        class Selector:
            is_temporal = False

            def __call__(self, *args):
                return rules

        with patch.object(rules_module, 'rule_selector', return_value=Selector()):
            result = business_report(
                rows, business_type="micro_topup", date_column="日期",
                fields=mapping["fields"], grain="month",
            )
        totals = {row["distributor"]: row for row in result["sections"]["distributorTotals"]}
        self.assertEqual(totals["内部测试账号"]["amount"], 100)
        self.assertIsNone(totals["内部测试账号"]["profit"])
        self.assertAlmostEqual(totals["正常分销商"]["profit"], 4)  # 100-90-100×6% 手续费

    def test_micro_latest_day_totals_all_accumulated_files_and_channels(self):
        datasets = [
            {"id": "older", "fileName": "小额话费-首日.xlsx", "createdAt": "2026-07-30T08:00:00+00:00", "schema": {"businessType": "micro_topup"}, "records": [
                {"日期": "2026-07-30", "分销商": "甲", "充值金额": 100, "进货价": 90, "面值": 100, "进货渠道": "全国移动小额"},
                {"日期": "2026-07-31", "分销商": "乙", "充值金额": 50, "进货价": 45, "面值": 50, "进货渠道": "青海文航"},
            ]},
            {"id": "latest", "fileName": "小额话费-次日.xlsx", "createdAt": "2026-07-31T09:30:00+00:00", "schema": {"businessType": "micro_topup"}, "records": [
                {"日期": "2026-07-31", "分销商": "丙", "充值金额": 200, "进货价": 180, "面值": 200, "进货渠道": "其他渠道"},
            ]},
        ]
        dashboard = _fixed_dashboard(*_combine_business_datasets(datasets, "micro_topup"))
        self.assertEqual(dashboard["daily"]["latestPeriod"], "2026-07-31")
        self.assertEqual(dashboard["daily"]["amount"], 250)
        self.assertEqual(dashboard["daily"]["count"], 2)
        self.assertEqual(dashboard["daily"]["profit"], 13)
        self.assertEqual(dashboard["syncUpdatedAt"], "2026-07-31T09:30:00+00:00")
        self.assertIn("所有渠道", dashboard["latestDayScope"])

    def test_qinghai_topup_uses_micro_dashboard_rules_independently(self):
        datasets = [
            {"id": "qh-new", "fileName": "青海话费-新.xlsx", "schema": {"businessType": "qinghai_topup"}, "records": [
                {"日期": "2026-08-02", "订单号": "QH-1", "分销商": "甲", "充值金额": 100, "进货价": 90, "面值": 100, "进货渠道": "全国移动小额"},
                {"日期": "2026-08-02", "订单号": "QH-2", "分销商": "乙", "充值金额": 200, "进货价": 180, "面值": 200, "进货渠道": "其他渠道"},
            ]},
            {"id": "qh-old", "fileName": "青海话费-旧.xlsx", "schema": {"businessType": "qinghai_topup"}, "records": [
                {"日期": "2026-08-01", "订单号": "QH-1", "分销商": "丙", "充值金额": 50, "进货价": 45, "面值": 50, "进货渠道": "青海文航"},
            ]},
        ]
        combined, mapping = _combine_business_datasets(datasets, "qinghai_topup")
        self.assertEqual(mapping["businessType"], "qinghai_topup")
        self.assertEqual(combined["skippedDuplicateRowCount"], 1)
        dashboard = _fixed_dashboard(combined, mapping)
        self.assertEqual(dashboard["businessType"], "qinghai_topup")
        self.assertEqual(dashboard["daily"]["amount"], 300)
        self.assertEqual(dashboard["daily"]["count"], 2)
        self.assertEqual({row["distributor"] for row in dashboard["distributorYearlyRows"]}, {"甲", "乙"})

    def test_qinghai_dashboard_exposes_current_month_daily_totals_and_running_totals(self):
        rows = [
            {"日期": "2026-08-01", "订单号": "QH-D1", "分销商": "广州翼游", "充值金额": 100, "进货价": 90, "面值": 100, "进货渠道": "青海移动(文航)"},
            {"日期": "2026-08-03", "订单号": "QH-D2", "分销商": "广州翼游2", "充值金额": 50, "进货价": 45, "面值": 50, "进货渠道": "青海移动(文航)"},
        ]
        mapping = infer_business_mapping(rows, "qinghai_topup")
        result = _fixed_dashboard({"id": "qh", "fileName": "青海.xlsx", "rowCount": 2, "records": rows}, mapping)
        daily_rows = result["currentMonthDailyRows"]
        self.assertEqual(result["currentMonthDailyPeriod"], "2026-08")
        self.assertEqual([row["period"] for row in daily_rows], ["2026-08-01", "2026-08-03"])
        self.assertEqual([row["cumulativeAmount"] for row in daily_rows], [100, 150])
        self.assertEqual([row["cumulativeCount"] for row in daily_rows], [1, 2])

    def test_fixed_business_mapping_and_month_comparison(self):
        rows = [
            {"接单时间": "2025-07-01", "分 销 商": "甲", "面值(元)": 10, "进 货 渠 道": "上游A"},
            {"接单时间": "2025-08-01", "分 销 商": "甲", "面值(元)": 20, "进 货 渠 道": "上游A"},
            {"接单时间": "2026-07-01", "分 销 商": "甲", "面值(元)": 30, "进 货 渠 道": "上游A"},
            {"接单时间": "2026-08-01", "分 销 商": "甲", "面值(元)": 40, "进 货 渠 道": "上游A"},
        ]
        mapping = infer_business_mapping(rows)
        self.assertEqual(mapping["businessType"], "micro_topup")
        self.assertEqual(infer_business_mapping(rows, "rights_product"), None)
        result = business_report(rows, grain="month", business_type=mapping["businessType"], date_column=mapping["dateColumn"], fields=mapping["fields"])
        self.assertEqual(result["summary"]["latestPeriod"], "2026-08")
        self.assertAlmostEqual(result["summary"]["amountPeriodRate"], 1 / 3)
        self.assertEqual(result["summary"]["amountYoyRate"], 1.0)
        self.assertEqual(result["periodTotals"][0]["period"], "2026-08")
        self.assertEqual(result["periodTotals"][0]["amount"], 40)
        yearly = business_report(rows, grain="year", business_type=mapping["businessType"], date_column=mapping["dateColumn"], fields=mapping["fields"])
        self.assertEqual(yearly["periodTotals"][0]["period"], "2026")
        self.assertEqual(yearly["periodTotals"][0]["amount"], 70)

    def test_distributor_tables_include_all_twelve_months(self):
        monthly = [
            {"period": "2026-01", "distributor": "甲", "amount": 100.0, "count": 2.0},
            {"period": "2026-02", "distributor": "甲", "amount": 150.0, "count": 3.0},
            {"period": "2025-02", "distributor": "甲", "amount": 75.0, "count": 1.0},
            {"period": "2026-02", "distributor": "乙", "amount": 50.0, "count": 1.0},
        ]
        yearly = [
            {"period": "2026", "distributor": "甲", "amount": 250.0, "count": 5.0},
            {"period": "2026", "distributor": "乙", "amount": 50.0, "count": 1.0},
            {"period": "2025", "distributor": "甲", "amount": 75.0, "count": 1.0},
        ]
        result = _distributor_period_tables(monthly, yearly, "2026-02")
        current_year = result["distributorMonthlyRows"]
        self.assertEqual(len(current_year), 24)
        self.assertEqual([row["period"] for row in current_year[:12]], [f"2026-{month:02d}" for month in range(1, 13)])
        february = current_year[1]
        self.assertEqual(february["amountPeriodRate"], 0.5)
        self.assertEqual(february["amountYoyRate"], 1.0)
        self.assertEqual(current_year[2]["amount"], 0.0)
        self.assertIsNone(current_year[2]["amountPeriodRate"])
        self.assertEqual(result["distributorYearlyRows"][0]["distributor"], "甲")

    def test_latest_month_dashboard_uses_same_day_progress_for_mom_and_yoy(self):
        rows = [
            {"日期": "2025-09-01", "分销商": "甲", "充值金额": 100, "面值": 100, "进货渠道": "全国移动小额"},
            {"日期": "2025-09-05", "分销商": "甲", "充值金额": 100, "面值": 100, "进货渠道": "全国移动小额"},
            {"日期": "2025-09-20", "分销商": "甲", "充值金额": 1000, "面值": 1000, "进货渠道": "全国移动小额"},
            {"日期": "2026-08-01", "分销商": "甲", "充值金额": 100, "面值": 100, "进货渠道": "全国移动小额"},
            {"日期": "2026-08-05", "分销商": "甲", "充值金额": 100, "面值": 100, "进货渠道": "全国移动小额"},
            {"日期": "2026-08-20", "分销商": "甲", "充值金额": 800, "面值": 800, "进货渠道": "全国移动小额"},
            {"日期": "2026-09-01", "分销商": "甲", "充值金额": 150, "面值": 150, "进货渠道": "全国移动小额"},
            {"日期": "2026-09-05", "分销商": "甲", "充值金额": 150, "面值": 150, "进货渠道": "全国移动小额"},
        ]
        mapping = infer_business_mapping(rows, "micro_topup")
        dashboard = _fixed_dashboard(
            {"id": "topup", "fileName": "话费.xlsx", "rowCount": len(rows), "records": rows}, mapping
        )
        self.assertEqual(dashboard["monthly"]["amount"], 300)
        self.assertEqual(dashboard["monthly"]["previousAmount"], 200)
        self.assertEqual(dashboard["monthly"]["yoyAmount"], 200)
        self.assertEqual(dashboard["monthly"]["amountPeriodRate"], 0.5)
        self.assertEqual(dashboard["monthly"]["amountYoyRate"], 0.5)
        september = next(row for row in dashboard["distributorMonthlyRows"] if row["period"] == "2026-09")
        self.assertEqual(september["previousAmount"], 200)
        self.assertEqual(september["yoyAmount"], 200)
        self.assertEqual(september["amountPeriodRate"], 0.5)
        self.assertEqual(september["amountYoyRate"], 0.5)

    def test_latest_year_dashboard_compares_same_calendar_progress(self):
        rows = [
            {"日期": "2025-08-10", "地市": "海西", "客户经理": "甲", "充值金额": 50},
            {"日期": "2025-12-31", "地市": "海西", "客户经理": "甲", "充值金额": 950},
            {"日期": "2026-08-10", "地市": "海西", "客户经理": "甲", "充值金额": 100},
        ]
        mapping = infer_business_mapping(rows, "manager_topup")
        dashboard = _fixed_dashboard(
            {"id": "manager-ytd", "fileName": "客户经理.xlsx", "rowCount": len(rows), "records": rows}, mapping
        )
        self.assertEqual(dashboard["yearly"]["amount"], 100)
        self.assertEqual(dashboard["yearly"]["yoyAmount"], 50)
        self.assertEqual(dashboard["yearly"]["amountYoyRate"], 1.0)
        self.assertIn("同月同日", dashboard["yearlyComparisonScope"])

    def test_rights_latest_month_also_uses_same_day_progress(self):
        rows = [
            {"日期": "2025-09-03", "分销商": "甲", "产品名称": "会员"},
            {"日期": "2025-09-20", "分销商": "甲", "产品名称": "会员"},
            {"日期": "2026-08-03", "分销商": "甲", "产品名称": "会员"},
            {"日期": "2026-08-20", "分销商": "甲", "产品名称": "会员"},
            {"日期": "2026-09-03", "分销商": "甲", "产品名称": "会员"},
            {"日期": "2026-09-03", "分销商": "甲", "产品名称": "会员"},
        ]
        mapping = infer_business_mapping(rows, "rights_product")
        dashboard = _fixed_dashboard(
            {"id": "rights-mtd", "fileName": "权益.xlsx", "rowCount": len(rows), "records": rows}, mapping
        )
        self.assertEqual(dashboard["monthly"]["count"], 2)
        self.assertEqual(dashboard["monthly"]["previousCount"], 1)
        self.assertEqual(dashboard["monthly"]["yoyCount"], 1)
        self.assertEqual(dashboard["monthly"]["countPeriodRate"], 1.0)

    def test_manager_latest_month_same_period_applies_to_manager_and_city(self):
        rows = [
            {"日期": "2025-09-03", "地市": "海西", "客户经理": "甲", "充值金额": 50},
            {"日期": "2025-09-20", "地市": "海西", "客户经理": "甲", "充值金额": 950},
            {"日期": "2026-08-03", "地市": "海西", "客户经理": "甲", "充值金额": 100},
            {"日期": "2026-08-20", "地市": "海西", "客户经理": "甲", "充值金额": 900},
            {"日期": "2026-09-03", "地市": "海西", "客户经理": "甲", "充值金额": 150},
        ]
        mapping = infer_business_mapping(rows, "manager_topup")
        dashboard = _fixed_dashboard(
            {"id": "manager", "fileName": "客户经理.xlsx", "rowCount": len(rows), "records": rows}, mapping
        )
        manager = next(row for row in dashboard["entityMonthlyRows"] if row["period"] == "2026-09")
        city = next(row for row in dashboard["cityMonthlyRows"] if row["period"] == "2026-09")
        for row in (manager, city):
            self.assertEqual(row["previousPrimary"], 100)
            self.assertEqual(row["yoyPrimary"], 50)
            self.assertEqual(row["periodRate"], 0.5)
            self.assertEqual(row["yoyRate"], 2.0)

    def test_legacy_filename_business_type(self):
        self.assertEqual(_filename_business_type("权益产品.csv"), "rights_product")
        self.assertEqual(_filename_business_type("fw_bill20260825.csv"), "rights_product")
        self.assertEqual(_filename_business_type("bill20260825.xlsx"), "micro_topup")
        self.assertEqual(_filename_business_type("2026青海话费.xlsx"), "qinghai_topup")
        ambiguous = [{"接单时间": "2026-08-01", "产品名称": "权益A", "面值": 10, "分销商": "甲", "进货渠道": "乙"}]
        self.assertEqual(infer_business_mapping(ambiguous)["businessType"], "micro_topup")
        rights_mapping = infer_business_mapping(ambiguous, "rights_product")
        self.assertEqual(rights_mapping["businessType"], "rights_product")
        self.assertEqual(rights_mapping["fields"]["distributor"], "分销商")

    def test_retention_mapping_uses_cohort_and_observation_months(self):
        rows = [{"办理月份": "2026-08", "留存月份": "2026-09", "产品名称": "产品A", "留存量": 80}]
        mapping = infer_business_mapping(rows, "rights_retention")
        self.assertEqual(mapping["businessType"], "rights_retention")
        self.assertEqual(mapping["dateColumn"], "办理月份")
        self.assertEqual(mapping["fields"]["retained_count"], "留存量")

    def test_retention_dashboard_calculates_t1_and_latest_upload_wins(self):
        dashboard = {
            "displayYear": "2026",
            "daily": {"latestPeriod": "2026-08-25"},
            "entityMonthlyRows": [{"period": "2026-08", "entity": "产品A", "primary": 100}],
        }
        newest = {
            "fileName": "9月留存-修订.csv",
            "schema": {"businessType": "rights_retention"},
            "records": [{"办理月份": "2026-08", "留存月份": "2026-09", "产品名称": "产品A", "留存量": 75}],
        }
        older = {
            "fileName": "9月留存.csv",
            "schema": {"businessType": "rights_retention"},
            "records": [
                {"办理月份": "2026-08", "留存月份": "2026-09", "产品名称": "产品A", "留存量": 80},
                {"办理月份": "2026-08", "留存月份": "2026-10", "产品名称": "产品A", "留存量": 60},
            ],
        }
        result = _build_rights_retention([newest, older], dashboard)
        row = result["rows"][0]
        self.assertEqual(row["baseCount"], 100)
        # T1 = 办理当月（原始办理量），T2 = 次月，T3 = 第 2 个月
        self.assertEqual(row["stages"]["T1"]["retainedCount"], 100)
        self.assertAlmostEqual(row["stages"]["T1"]["retentionRate"], 1.0)
        self.assertEqual(row["stages"]["T2"]["retainedCount"], 75)
        self.assertAlmostEqual(row["stages"]["T2"]["retentionRate"], 0.75)
        self.assertAlmostEqual(row["stages"]["T3"]["retentionRate"], 0.6)

    def test_phone_retention_matches_booking_and_deduplicates_phone(self):
        dashboard = {
            "displayYear": "2026",
            "daily": {"latestPeriod": "2026-08-25"},
            "entityMonthlyRows": [
                {"period": "2026-08", "entity": "产品A", "primary": 2},
                {"period": "2026-08", "entity": "产品B", "primary": 1},
            ],
        }
        bookings = {
            "fileName": "8月权益办理.csv",
            "schema": {"businessType": "rights_product"},
            "records": [
                {"接单时间": "2026-08-01", "产品名称": "产品A", "充值账号": "13800000001"},
                {"接单时间": "2026-08-02", "产品名称": "产品A", "充值账号": "13800000002"},
                {"接单时间": "2026-08-03", "产品名称": "产品B", "充值账号": "13800000003"},
            ],
        }
        retention = {
            "fileName": "9月次月留存.xlsx",
            "schema": {"businessType": "rights_retention"},
            "records": [
                {"留存月份": "2026-09", "手机号": "13800000001"},
                {"留存月份": "2026-09", "手机号": "13800000001"},
                {"留存月份": "2026-09", "手机号": "13800000003"},
                {"留存月份": "2026-09", "手机号": "13800000999"},
                {"留存月份": "2026-09", "手机号": ""},
            ],
        }
        result = _build_rights_retention([retention, bookings], dashboard)
        rows = {row["product"]: row for row in result["rows"]}
        self.assertEqual(rows["产品A"]["stages"]["T2"]["retainedCount"], 1)
        self.assertAlmostEqual(rows["产品A"]["stages"]["T2"]["retentionRate"], 0.5)
        self.assertEqual(rows["产品B"]["stages"]["T2"]["retainedCount"], 1)
        self.assertEqual(result["quality"]["duplicatePhoneRows"], 1)
        self.assertEqual(result["quality"]["unmatchedPhoneRows"], 1)
        self.assertEqual(result["quality"]["missingPhoneRows"], 1)

    def test_phone_retention_without_month_uses_latest_matching_booking_month(self):
        dashboard = {
            "displayYear": "2026",
            "daily": {"latestPeriod": "2026-08-25"},
            "entityMonthlyRows": [{"period": "2026-08", "entity": "产品A", "primary": 1}],
        }
        bookings = {
            "fileName": "权益办理.csv", "schema": {"businessType": "rights_product"},
            "records": [{"接单时间": "2026-08-01", "产品名称": "产品A", "手机号": "13800000001"}],
        }
        retention = {
            "fileName": "次月留存.xlsx", "schema": {"businessType": "rights_retention"},
            "records": [{"手机号": "13800000001"}],
        }
        result = _build_rights_retention([retention, bookings], dashboard)
        self.assertEqual(result["rows"][0]["stages"]["T2"]["retentionMonth"], "2026-09")
        self.assertEqual(result["quality"]["inferredCohortRows"], 1)

    def test_phone_retention_recognizes_headers_per_worksheet(self):
        dashboard = {
            "displayYear": "2026", "daily": {"latestPeriod": "2026-08-25"},
            "entityMonthlyRows": [
                {"period": "2026-08", "entity": "产品A", "primary": 1},
                {"period": "2026-08", "entity": "产品B", "primary": 1},
            ],
        }
        bookings = {"fileName": "权益办理.xlsx", "schema": {"businessType": "rights_product"},
            "records": [
                {"接单时间": "2026-08-01", "产品名称": "产品A", "充值账号": "13800000001"},
                {"接单时间": "2026-08-01", "产品名称": "产品B", "充值账号": "13800000002"},
            ]}
        retention = {"fileName": "9月留存.xlsx", "schema": {"businessType": "rights_retention"},
            "records": [
                {"用户手机号": "13800000001", "下发日期": "2026-09-01", "__工作表__": "产品A"},
                {"手机号": "13800000002", "发放时间": "2026-09-01", "__工作表__": "产品B"},
                {"手机号": "13800000999", "发放时间": "2026-09-01", "__工作表__": "产品B"},
            ]}
        result = _build_rights_retention([retention, bookings], dashboard)
        retained = {row["product"]: row["stages"]["T2"]["retainedCount"] for row in result["rows"]}
        self.assertEqual(retained, {"产品A": 1, "产品B": 1})
        self.assertEqual(result["quality"]["matchedPhoneRows"], 2)
        self.assertEqual(result["quality"]["unmatchedPhoneRows"], 1)
        self.assertEqual(result["sourceSheets"], ["产品A", "产品B"])

    def test_entity_tables_expand_months_and_sort_daily(self):
        daily = [
            {"period": "2026-08-01", "entity": "甲", "primary": 2, "count": 2, "previousPrimary": None, "periodRate": None, "yoyPrimary": None, "yoyRate": None},
            {"period": "2026-08-01", "entity": "乙", "primary": 5, "count": 5, "previousPrimary": None, "periodRate": None, "yoyPrimary": None, "yoyRate": None},
        ]
        monthly = [{"period": "2026-08", "entity": "甲", "primary": 2, "count": 2, "previousPrimary": None, "periodRate": None, "yoyPrimary": None, "yoyRate": None}]
        yearly = [{"period": "2026", "entity": "甲", "primary": 2, "count": 2, "previousPrimary": None, "periodRate": None, "yoyPrimary": None, "yoyRate": None}]
        result = _entity_tables(daily, monthly, yearly, "2026-08", entity_label="分销商", primary_label="办理笔数", count_mode=True)
        self.assertEqual(len(result["entityMonthlyRows"]), 12)
        self.assertEqual(result["entityDailyRows"][0]["entity"], "乙")
        self.assertEqual(result["entityMonthlyRows"][7]["primary"], 2)
        self.assertIsNone(result["entityMonthlyRows"][8]["periodRate"])

    def test_monthly_pivots_rank_by_latest_month_not_year_total(self):
        monthly = [
            {"period": "2026-07", "entity": "甲", "primary": 990, "count": 99},
            {"period": "2026-08", "entity": "甲", "primary": 10, "count": 1},
            {"period": "2026-07", "entity": "乙", "primary": 100, "count": 10},
            {"period": "2026-08", "entity": "乙", "primary": 100, "count": 10},
        ]
        yearly = [
            {"period": "2026", "entity": "甲", "primary": 1000, "count": 100},
            {"period": "2026", "entity": "乙", "primary": 200, "count": 20},
        ]
        result = _entity_tables([], monthly, yearly, "2026-08", entity_label="客户经理", primary_label="充值金额", count_mode=False)
        self.assertEqual(result["entityMonthlyRows"][0]["entity"], "乙")
        self.assertEqual(result["entityYearlyRows"][0]["entity"], "甲")

    def test_manager_city_is_preserved_for_all_three_filterable_tables(self):
        business_rows = [{
            "period": "2026-08-01", "city": "海西", "manager": "刘述伟",
            "amount": 100, "count": 1, "previousAmount": None,
            "amountPeriodRate": None, "yoyAmount": None, "amountYoyRate": None,
        }]
        standardized = _standardize_business_rows(business_rows, ["city", "manager"])
        monthly = [{**standardized[0], "period": "2026-08"}]
        yearly = [{**standardized[0], "period": "2026"}]
        result = _entity_tables(
            standardized, monthly, yearly, "2026-08",
            entity_label="地市 / 客户经理", primary_label="充值金额", count_mode=False,
        )
        self.assertEqual(result["entityDailyRows"][0]["city"], "海西")
        self.assertEqual(result["entityMonthlyRows"][7]["city"], "海西")
        self.assertEqual(result["entityYearlyRows"][0]["city"], "海西")

    def test_manager_city_monthly_aggregation_recalculates_comparisons(self):
        rows = [
            {"period": "2026-07", "entity": "海西 / 甲", "city": "海西", "manager": "甲", "primary": 60, "count": 2},
            {"period": "2026-07", "entity": "海西 / 乙", "city": "海西", "manager": "乙", "primary": 40, "count": 1},
            {"period": "2026-08", "entity": "海西 / 甲", "city": "海西", "manager": "甲", "primary": 120, "count": 3},
            {"period": "2026-08", "entity": "海西 / 乙", "city": "海西", "manager": "乙", "primary": 80, "count": 2},
            {"period": "2025-08", "entity": "海西 / 甲", "city": "海西", "manager": "甲", "primary": 50, "count": 1},
            {"period": "2025-08", "entity": "海西 / 乙", "city": "海西", "manager": "乙", "primary": 50, "count": 1},
        ]
        aggregated = _aggregate_standardized_rows(rows, "city")
        august = next(row for row in aggregated if row["period"] == "2026-08")
        self.assertEqual(august["primary"], 200)
        self.assertEqual(august["count"], 5)
        self.assertEqual(august["periodRate"], 1.0)
        self.assertEqual(august["yoyRate"], 1.0)

    def test_manager_fixed_dashboard_keeps_yearly_city_manager_summary(self):
        rows = [
            {"日期": "2025-08-01", "地市": "海西", "客户经理": "甲", "充值金额": 100},
            {"日期": "2026-08-01", "地市": "海西", "客户经理": "甲", "充值金额": 150},
            {"日期": "2026-08-02", "地市": "黄南", "客户经理": "乙", "充值金额": 80},
        ]
        mapping = infer_business_mapping(rows, "manager_topup")
        dashboard = _fixed_dashboard(
            {"id": "manager", "fileName": "客户经理.xlsx", "rowCount": len(rows), "records": rows},
            mapping,
        )
        current_year = [row for row in dashboard["entityYearlyRows"] if row["period"] == "2026"]
        self.assertEqual({(row["city"], row["manager"]) for row in current_year}, {("海西", "甲"), ("黄南", "乙")})
        haixi = next(row for row in current_year if row["city"] == "海西")
        self.assertEqual(haixi["primary"], 150)
        self.assertEqual(haixi["yoyRate"], 0.5)

    def test_incremental_business_files_accumulate_and_keep_previous_year_for_comparison(self):
        datasets = [
            {"id": "2025", "fileName": "2025客户经理.xlsx", "schema": {"businessType": "manager_topup"}, "records": [
                {"日期": "2025-08-01", "地市": "海西", "客户经理": "甲", "充值金额": 100},
            ]},
            {"id": "2026", "fileName": "客户经理.xlsx", "schema": {"businessType": "manager_topup"}, "records": [
                {"日期": "2026-08-01", "地市": "海西", "客户经理": "甲", "充值金额": 150},
            ]},
            {"id": "2026-next", "fileName": "客户经理-次日.xlsx", "schema": {"businessType": "manager_topup"}, "records": [
                {"日期": "2026-08-02", "地市": "海西", "客户经理": "甲", "充值金额": 80},
            ]},
        ]
        combined = _combine_business_datasets(datasets, "manager_topup")
        self.assertIsNotNone(combined)
        dashboard = _fixed_dashboard(*combined)
        self.assertEqual(dashboard["daily"]["latestPeriod"], "2026-08-02")
        self.assertEqual(dashboard["daily"]["amount"], 80)
        self.assertEqual(dashboard["monthly"]["amount"], 230)
        self.assertEqual(dashboard["yearly"]["amount"], 230)
        self.assertEqual({row["period"] for row in dashboard["monthlyRows"]}, {"2026-08"})
        self.assertEqual({row["period"] for row in dashboard["yearlyRows"]}, {"2026"})
        self.assertEqual(dashboard["availableYears"], ["2025", "2026"])
        self.assertEqual(dashboard["uploadFileCount"], 2)
        previous_year = _combine_business_datasets(datasets, "manager_topup", 2025)
        previous_dashboard = _fixed_dashboard(*previous_year)
        self.assertEqual(previous_dashboard["displayYear"], "2025")
        self.assertEqual(previous_dashboard["daily"]["latestPeriod"], "2025-08-01")
        self.assertEqual({row["period"] for row in previous_dashboard["monthlyRows"]}, {"2025-08"})

    def test_business_unique_keys_remove_duplicate_rows_and_keep_missing_keys(self):
        micro_datasets = [
            {"id": "new", "fileName": "小额-新.xlsx", "schema": {"businessType": "micro_topup"}, "records": [
                {"日期": "2026-08-02", "订单号": "A-1", "分销商": "甲", "充值金额": 150, "进货价": 140, "面值": 150, "进货渠道": "全国移动小额"},
                {"日期": "2026-08-02", "订单号": "B-1", "分销商": "甲", "充值金额": 200, "进货价": 180, "面值": 200, "进货渠道": "其他"},
                {"日期": "2026-08-02", "订单号": "", "分销商": "甲", "充值金额": 30, "进货价": 25, "面值": 30, "进货渠道": "全国移动小额"},
            ]},
            {"id": "old", "fileName": "小额-旧.xlsx", "schema": {"businessType": "micro_topup"}, "records": [
                {"日期": "2026-08-01", "订单号": "A-1", "分销商": "乙", "充值金额": 100, "进货价": 90, "面值": 100, "进货渠道": "全国移动小额"},
                {"日期": "2026-08-01", "订单号": "C-1", "分销商": "乙", "充值金额": 50, "进货价": 45, "面值": 50, "进货渠道": "全国移动小额"},
                {"日期": "2026-08-01", "订单号": "", "分销商": "乙", "充值金额": 20, "进货价": 18, "面值": 20, "进货渠道": "全国移动小额"},
            ]},
        ]
        combined, mapping = _combine_business_datasets(micro_datasets, "micro_topup")
        self.assertEqual(mapping["fields"]["order_id"], "__order_id__")
        self.assertEqual(len(combined["records"]), 5)
        self.assertEqual(combined["skippedDuplicateRowCount"], 1)
        dashboard = _fixed_dashboard(combined, mapping)
        self.assertEqual(dashboard["monthly"]["amount"], 450)
        self.assertIn("重复明细已剔除 1 行", dashboard["fileName"])

        manager_datasets = [
            {"id": "manager-new", "fileName": "经理-新.xlsx", "schema": {"businessType": "manager_topup"}, "records": [
                {"日期": "2026-08-02", "订单编号": 1001.0, "地市": "海西", "客户经理": "甲", "充值金额": 200},
            ]},
            {"id": "manager-old", "fileName": "经理-旧.xlsx", "schema": {"businessType": "manager_topup"}, "records": [
                {"日期": "2026-08-01", "订单编号": "1001", "地市": "海西", "客户经理": "乙", "充值金额": 100},
                {"日期": "2026-08-01", "订单编号": "1002", "地市": "海西", "客户经理": "乙", "充值金额": 50},
            ]},
        ]
        manager_combined, manager_mapping = _combine_business_datasets(manager_datasets, "manager_topup")
        self.assertEqual(len(manager_combined["records"]), 2)
        self.assertEqual(manager_combined["skippedDuplicateRowCount"], 1)
        self.assertEqual(_fixed_dashboard(manager_combined, manager_mapping)["monthly"]["amount"], 250)

    def test_rights_product_deduplicates_phone_within_month_and_product(self):
        datasets = [
            {"id": "rights-new", "fileName": "权益-新.xlsx", "schema": {"businessType": "rights_product"}, "records": [
                {"日期": "2026-08-02", "手机号": "+86 138-0013-8000", "分销商": "甲", "产品名称": "产品A"},
                {"日期": "2026-08-02", "手机号": "", "分销商": "甲", "产品名称": "产品B"},
            ]},
            {"id": "rights-old", "fileName": "权益-旧.xlsx", "schema": {"businessType": "rights_product"}, "records": [
                {"日期": "2026-08-01", "手机号": "13800138000", "分销商": "乙", "产品名称": "产品C"},
                {"日期": "2026-09-01", "手机号": "13800138000", "分销商": "乙", "产品名称": "产品D"},
                {"日期": "2026-08-01", "手机号": "", "分销商": "乙", "产品名称": "产品E"},
            ]},
        ]
        combined, mapping = _combine_business_datasets(datasets, "rights_product")
        self.assertEqual(mapping["fields"]["phone"], "__phone__")
        self.assertEqual(len(combined["records"]), 5)
        self.assertEqual(combined["skippedDuplicateRowCount"], 0)
        dashboard = _fixed_dashboard(combined, mapping)
        august = next(row for row in dashboard["monthlyRows"] if row["period"] == "2026-08")
        september = next(row for row in dashboard["monthlyRows"] if row["period"] == "2026-09")
        self.assertEqual(august["count"], 4)
        self.assertEqual(september["count"], 1)

    def test_manual_entry_is_added_without_replacing_latest_uploaded_file(self):
        datasets = [
            {"id": "manual", "fileName": "手动录入.json", "schema": {"businessType": "manager_topup", "entryMode": "manual"}, "records": [
                {"接单时间": "2026-08-02", "地市": "海西", "客户经理": "甲", "充值金额": 50},
            ]},
            {"id": "base", "fileName": "客户经理.xlsx", "schema": {"businessType": "manager_topup"}, "records": [
                {"日期": "2026-08-01", "地市": "海西", "客户经理": "甲", "充值金额": 150},
            ]},
            {"id": "duplicate", "fileName": "客户经理-重复上传.xlsx", "schema": {"businessType": "manager_topup"}, "records": [
                {"日期": "2026-08-01", "地市": "海西", "客户经理": "甲", "充值金额": 150},
            ]},
        ]
        dashboard = _fixed_dashboard(*_combine_business_datasets(datasets, "manager_topup"))
        self.assertEqual(dashboard["monthly"]["amount"], 200)
        self.assertIn("手动录入 1 条", dashboard["fileName"])
        self.assertIn("重复文件已忽略 1 份", dashboard["fileName"])
        self.assertEqual(dashboard["skippedDuplicateFileCount"], 1)

    def test_manual_entry_record_validates_business_fields(self):
        business_type, record = _manual_entry_record({
            "businessType": "micro_topup", "date": "2026-08-30", "distributor": "甲",
            "amount": "99.50", "purchasePrice": "94", "faceValue": "100", "purchaseChannel": "全国移动小额", "orderNumber": "M-1",
        })
        self.assertEqual(business_type, "micro_topup")
        self.assertEqual(record["充值金额"], 99.5)
        self.assertEqual(record["进货价"], 94)
        self.assertEqual(record["面值(元)"], 100)
        self.assertEqual(record["订单号"], "M-1")
        qinghai_type, qinghai_record = _manual_entry_record({
            "businessType": "qinghai_topup", "date": "2026-08-30", "distributor": "青海渠道",
            "amount": "50", "faceValue": "50", "purchaseChannel": "青海上游", "orderNumber": "QH-M-1",
        })
        self.assertEqual(qinghai_type, "qinghai_topup")
        self.assertNotIn("进货价", qinghai_record)
        with self.assertRaisesRegex(ValueError, "留存月份必须"):
            _manual_entry_record({
                "businessType": "rights_retention", "cohortMonth": "2026-08", "retentionMonth": "2026-08",
                "product": "产品A", "retainedCount": 10,
            })


    def test_rights_dashboard_daily_by_distributor_monthly_by_product(self):
        rows = [
            {"日期": "2026-08-01", "产品名称": "产品A", "分销商": "甲"},
            {"日期": "2026-08-02", "产品名称": "产品A", "分销商": "甲"},
            {"日期": "2026-08-02", "产品名称": "产品B", "分销商": "乙"},
        ]
        mapping = infer_business_mapping(rows, "rights_product")
        result = _fixed_dashboard({"id": "x", "fileName": "权益产品.csv", "rowCount": 3, "records": rows}, mapping)
        self.assertEqual(result["entityDailyLabel"], "分销商")
        self.assertEqual(result["entityLabel"], "产品类型")
        self.assertEqual({row["entity"] for row in result["entityDailyRows"]}, {"甲", "乙"})
        self.assertEqual({row["entity"] for row in result["entityYearlyRows"]}, {"产品A", "产品B"})
        self.assertEqual(result["rightsDailyDistributors"], ["乙", "甲"])
        self.assertEqual(result["rightsDailyProducts"], ["产品A", "产品B"])
        self.assertEqual(result["currentMonthDailyPeriod"], "2026-08")
        self.assertEqual(
            [(row["period"], row["count"], row["cumulativeCount"]) for row in result["currentMonthDailyRows"]],
            [("2026-08-01", 1, 1), ("2026-08-02", 2, 3)],
        )
        self.assertEqual(
            {(row["period"], row["distributor"], row["product"], row["count"]) for row in result["rightsDailyFilterRows"]},
            {("2026-08-01", "甲", "产品A", 1), ("2026-08-02", "甲", "产品A", 1), ("2026-08-02", "乙", "产品B", 1)},
        )
        self.assertEqual(
            result["rightsProductKpis"],
            [
                {"product": "产品A", "dailyCount": 1, "monthlyCount": 2},
                {"product": "产品B", "dailyCount": 1, "monthlyCount": 1},
            ],
        )

    def test_rights_product_kpis_do_not_require_a_distributor_column(self):
        rows = [
            {"日期": "2026-08-01", "产品名称": "产品A"},
            {"日期": "2026-08-02", "产品名称": "产品A"},
            {"日期": "2026-08-02", "产品名称": "产品B"},
        ]
        mapping = infer_business_mapping(rows, "rights_product")
        result = _fixed_dashboard({"id": "x", "fileName": "权益产品.csv", "rowCount": 3, "records": rows}, mapping)
        self.assertEqual(
            result["rightsProductKpis"],
            [
                {"product": "产品A", "dailyCount": 1, "monthlyCount": 2},
                {"product": "产品B", "dailyCount": 1, "monthlyCount": 1},
            ],
        )

    def test_xlsx_import_without_openpyxl_dependency(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("xl/workbook.xml", '''<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="Sheet1" sheetId="1" r:id="rId1"/></sheets></workbook>''')
            archive.writestr("xl/_rels/workbook.xml.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/></Relationships>''')
            archive.writestr("xl/worksheets/sheet1.xml", '''<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData><row r="1"><c r="A1" t="inlineStr"><is><t>日期</t></is></c><c r="B1" t="inlineStr"><is><t>金额</t></is></c></row><row r="2"><c r="A2" t="inlineStr"><is><t>2025-08-25</t></is></c><c r="B2"><v>100</v></c></row></sheetData></worksheet>''')
        rows = read_xlsx_bytes(payload.getvalue())
        self.assertEqual(rows, [{"日期": "2025-08-25", "金额": 100}])

    def test_xlsx_import_reads_every_visible_worksheet(self):
        payload = io.BytesIO()
        with zipfile.ZipFile(payload, "w") as archive:
            archive.writestr("xl/workbook.xml", '''<workbook xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main" xmlns:r="http://schemas.openxmlformats.org/officeDocument/2006/relationships"><sheets><sheet name="产品甲" sheetId="1" r:id="rId1"/><sheet name="产品乙" sheetId="2" r:id="rId2"/><sheet name="隐藏表" sheetId="3" state="hidden" r:id="rId3"/></sheets></workbook>''')
            archive.writestr("xl/_rels/workbook.xml.rels", '''<Relationships xmlns="http://schemas.openxmlformats.org/package/2006/relationships"><Relationship Id="rId1" Target="worksheets/sheet1.xml"/><Relationship Id="rId2" Target="worksheets/sheet2.xml"/><Relationship Id="rId3" Target="worksheets/sheet3.xml"/></Relationships>''')
            header = '''<row r="1"><c r="A1" t="inlineStr"><is><t>用户手机号</t></is></c><c r="B1" t="inlineStr"><is><t>下发日期</t></is></c></row>'''
            archive.writestr("xl/worksheets/sheet1.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+header+'''<row r="2"><c r="A2" t="inlineStr"><is><t>13800000001</t></is></c><c r="B2" t="inlineStr"><is><t>2026-09-01</t></is></c></row></sheetData></worksheet>''')
            archive.writestr("xl/worksheets/sheet2.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+header+'''<row r="2"><c r="A2" t="inlineStr"><is><t>13800000002</t></is></c><c r="B2" t="inlineStr"><is><t>2026-09-02</t></is></c></row></sheetData></worksheet>''')
            archive.writestr("xl/worksheets/sheet3.xml", '<worksheet xmlns="http://schemas.openxmlformats.org/spreadsheetml/2006/main"><sheetData>'+header+'''<row r="2"><c r="A2" t="inlineStr"><is><t>13800000003</t></is></c></row></sheetData></worksheet>''')
        rows = read_xlsx_bytes(payload.getvalue())
        self.assertEqual([row["__工作表__"] for row in rows], ["产品甲", "产品乙"])
        self.assertEqual([row["用户手机号"] for row in rows], ["13800000001", "13800000002"])

    def test_manager_and_rights_year_reports(self):
        manager_rows = [
            {"日期": "2024-01-01", "地市": "石家庄", "客户经理": "张三", "充值金额": 100},
            {"日期": "2025-01-01", "地市": "石家庄", "客户经理": "张三", "充值金额": 150},
        ]
        manager = business_report(
            manager_rows,
            business_type="manager_topup",
            date_column="日期",
            fields={"city": "地市", "manager": "客户经理", "amount": "充值金额"},
            grain="year",
        )
        self.assertEqual(manager["summary"]["amount"], 150)
        self.assertAlmostEqual(manager["summary"]["amountYoyRate"], 0.5)

        rights = business_report(
            [{"日期": "2025-01-01", "产品": "A"}, {"日期": "2025-02-01", "产品": "A"}],
            business_type="rights_product",
            date_column="日期",
            fields={"product": "产品"},
            grain="year",
        )
        self.assertEqual(rights["summary"]["count"], 2)


if __name__ == "__main__":
    unittest.main()
