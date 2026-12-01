import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from refund_sync import (PRODUCT_NAMES, SOURCE_URL, build_cohort_overview,
                         build_refund_summary, normalize_refund_columns,
                         refund_amount, refund_date, sync_export)
from storage import init_storage, list_datasets
from analytics import infer_business_mapping


def refund(phone="13800000001", amount="30", status="失败"):
    return {"统计日期": "2026/9/3", "受理号码（业务号码）": phone,
            "办理业务名称": "龙腾出行机场随心行联合会员", "充值金额": amount,
            "退费号码": "13900000000", "办理时间": "2026/8/8 18:59:15", "充值结果": status}


def source(rows):
    return {"fileName": "退费.csv", "records": rows, "schema": {
        "businessType": "rights_refund", "sourceKey": SOURCE_URL,
        "sourceProvince": "山西", "productAliases": PRODUCT_NAMES}}


class RefundColumnTests(unittest.TestCase):
    def test_refund_number_is_kept_apart_from_booking_number(self):
        """退费号码与办理号码不一致时，两者都要保留：办理号用于匹配办理记录，退费号用于匹配充值凭证。"""
        rows = [{"办理时间": "2026-08-08", "办理号码": "13800000001", "产品名称": "龙腾出行机场随心行联合会员",
                 "退费时间": "2026-09-03", "退费金额": "30", "退费号码": "13900000000"}]
        normalized = normalize_refund_columns(rows)
        self.assertEqual(normalized[0]["受理号码（业务号码）"], "13800000001")
        self.assertEqual(normalized[0]["退费号码"], "13900000000")

    def test_refund_table_without_refund_number_still_works(self):
        rows = [{"办理时间": "2026-08-08", "办理号码": "13800000001", "产品名称": "龙腾出行机场随心行联合会员",
                 "退费时间": "2026-09-03", "退费金额": "30"}]
        normalized = normalize_refund_columns(rows)
        self.assertNotIn("退费号码", normalized[0])


class RefundTests(unittest.TestCase):
    def test_refund_time_and_refund_phone_headers(self):
        from app import _detect_upload_business_type
        row = {'退费时间': '2026-08-09', '退费号码': '13800000001',
               '办理业务名称': '龙腾出行机场随心行联合会员',
               '充值金额': 30, '办理时间': '2026-08-08'}
        kind, mapping = _detect_upload_business_type([row], '八月退费.xlsx')
        self.assertEqual(kind, 'rights_refund')
        self.assertEqual(mapping['fields']['phone'], '退费号码')
        self.assertEqual(mapping['dateColumn'], '退费时间')
        for column in ['办理号码', '手机号', '手机号码', '用户号码']:
            alternative = dict(row)
            alternative[column] = alternative.pop('退费号码')
            kind, compatible = _detect_upload_business_type([alternative], '9月退费.xlsx')
            self.assertEqual(kind, 'rights_refund')
            self.assertEqual(compatible['fields']['phone'], column)
            self.assertEqual(normalize_refund_columns([alternative])[0]['受理号码（业务号码）'], '13800000001')
        row['受理号码（业务号码）'] = '13900000000'
        self.assertEqual(infer_business_mapping([row], 'rights_refund')['fields']['phone'], '受理号码（业务号码）')

    def test_dates_and_amounts_without_guessing_supplements(self):
        self.assertEqual(refund_date("2026/8/8 18:59:15").isoformat(), "2026-08-08")
        self.assertIsNone(refund_date("2026/8/8、2026/9/8"))
        self.assertEqual(float(refund_amount("29.90元")), 30)
        self.assertEqual(float(refund_amount("59.8")), 60)
        self.assertIsNone(refund_amount("补30"))

    def test_acceptance_phone_matches_and_status_does_not_filter(self):
        booking = {"fileName": "办理.csv", "schema": {"businessType": "rights_product"},
                   "records": [{"日期": "2026-08-08", "充值账号": "13800000001",
                                "产品名称": PRODUCT_NAMES["龙腾出行机场随心行联合会员"]}]}
        rows = [refund(), refund(amount="补30"), refund("13800000002")]
        data = [source(rows), booking]
        before = copy.deepcopy(data)
        summary = build_refund_summary(data, 2026)
        self.assertEqual(summary["quality"]["sourceRows"], 3)
        self.assertEqual(summary["quality"]["matchedRows"], 2)
        self.assertEqual(summary["quality"]["unmatchedRows"], 1)
        self.assertEqual(summary["quality"]["invalidAmountRows"], 1)
        self.assertEqual(summary["quality"]["repeatedPhoneRows"], 1)
        self.assertEqual(summary["rows"][0]["amount"], 60)
        self.assertEqual(summary["cohortDailyRows"], [{
            "cohortMonth": "2026-08", "period": "2026-08-08",
            "product": PRODUCT_NAMES["龙腾出行机场随心行联合会员"], "refundCount": 2,
        }])
        self.assertEqual(summary["asOfDate"], "2026-09-03")
        self.assertEqual(data, before)

    def test_full_snapshots_do_not_accumulate_twice(self):
        summary = build_refund_summary([source([refund(amount="20")]), source([refund()])], 2026)
        self.assertEqual(summary["quality"]["sourceRows"], 1)
        self.assertEqual(summary["rows"][0]["amount"], 20)
        self.assertEqual(len(summary["sources"]), 1)
        self.assertEqual(build_refund_summary([source([refund()])], 2025)["rows"], [])

    def test_schema_identifies_refunds_separately(self):
        mapping = infer_business_mapping([refund()], "rights_refund")
        self.assertEqual(mapping["fields"]["phone"], "受理号码（业务号码）")
        self.assertEqual(mapping["dateColumn"], "统计日期")

    def test_current_tencent_header_aliases_are_normalized(self):
        row = refund()
        row["受理日期"] = row.pop("统计日期")
        normalized = normalize_refund_columns([row])
        self.assertEqual(normalized[0]["统计日期"], "2026/9/3")
        self.assertNotIn("受理日期", normalized[0])

    def test_uploaded_refund_aliases_are_used_without_pre_normalization(self):
        booking = {"fileName": "办理.csv", "schema": {"businessType": "rights_product"},
                   "records": [{"日期": "2026-08-08", "充值账号": "13800000001",
                                "产品名称": PRODUCT_NAMES["龙腾出行机场随心行联合会员"]}]}
        aliased = refund(amount="20")
        aliased["受理日期"] = aliased.pop("统计日期")
        summary = build_refund_summary([source([aliased]), booking], 2026)
        self.assertEqual(summary["quality"]["matchedRows"], 1)
        self.assertEqual(summary["cohortRows"][0]["refundCount"], 1)
        self.assertEqual(summary["cohortRows"][0]["amount"], 20)

    def test_cohort_rates_share_the_original_booking_denominator(self):
        dashboard = {"displayYear": 2026,
            "entityMonthlyRows": [{"period": "2026-08", "entity": "山西产品", "primary": 8000}],
            "refunds": {"cohortRows": [{"cohortMonth": "2026-08", "product": "山西产品",
                "refundCount": 1000, "amount": 30000, "asOf": "2026-09-03",
                "unmatchedCount": 0, "invalidAmountCount": 0, "repeatedCount": 0}]},
            "retention": {"rows": [{"cohortMonth": "2026-08", "product": "山西产品",
                "stages": {"T2": {"retainedCount": 4000, "retentionRate": .5,
                                     "retentionMonth": "2026-09"}}}]}}
        row = build_cohort_overview(dashboard)["rows"][0]
        self.assertEqual(row["refundRate"], .125)
        self.assertEqual(row["retentionRate"], .5)
        self.assertEqual(row["refundAmount"], 30000)

    def test_missing_follow_up_data_stays_missing(self):
        dashboard = {"displayYear": 2026,
            "entityMonthlyRows": [{"period": "2026-08", "entity": "河北产品", "primary": 20}],
            "refunds": {"cohortRows": []}, "retention": {"rows": []}}
        row = build_cohort_overview(dashboard)["rows"][0]
        self.assertIsNone(row["refundCount"])
        self.assertIsNone(row["retainedCount"])
        self.assertEqual(row["retentionMonth"], "2026-09")

    def test_refunds_are_bucketed_into_m1_to_m12_with_future_months_pending(self):
        booking = {"fileName": "办理.csv", "schema": {"businessType": "rights_product"},
                   "records": [{"日期": "2026-08-08", "充值账号": "13800000001",
                                "产品名称": PRODUCT_NAMES["龙腾出行机场随心行联合会员"]}]}
        m1 = refund(amount="10")
        m1["统计日期"] = "2026/8/20"
        m2 = refund(amount="20")
        m3 = refund(amount="30")
        m3["统计日期"] = "2026/10/3"
        summary = build_refund_summary([source([m1, m2, m3]), booking], 2026)
        cohort = summary["cohortRows"][0]
        self.assertEqual(summary["asOfMonth"], "2026-10")
        self.assertEqual(cohort["stages"]["M1"]["refundMonth"], "2026-08")
        self.assertEqual(cohort["stages"]["M1"]["refundCount"], 1)
        self.assertEqual(cohort["stages"]["M2"]["refundCount"], 1)
        self.assertEqual(cohort["stages"]["M2"]["cumulativeRefundCount"], 2)
        self.assertEqual(cohort["stages"]["M3"]["refundCount"], 1)
        self.assertEqual(cohort["refundCount"], 3)
        self.assertEqual(cohort["refundPhoneCount"], 1)
        self.assertEqual(cohort["supplementRegistrationCount"], 2)
        self.assertEqual(cohort["stages"]["M2"]["refundPhoneCount"], 1)
        self.assertEqual(cohort["stages"]["M2"]["repeatedCount"], 1)
        dashboard = {"displayYear": 2026,
            "entityMonthlyRows": [{"period": "2026-08", "entity": cohort["product"], "primary": 1}],
            "refunds": summary, "retention": {"rows": []}}
        overview = build_cohort_overview(dashboard)["rows"][0]
        stages = overview["refundStages"]
        self.assertEqual(overview["refundCount"], 3)
        self.assertEqual(overview["refundRate"], 3)
        self.assertEqual(stages[0]["status"], "observed")
        self.assertEqual(stages[1]["issues"], [])
        self.assertEqual(stages[1]["cumulativeRefundRate"], 2)
        self.assertEqual(stages[2]["cumulativeRefundRate"], 3)
        self.assertEqual(stages[3]["status"], "not_due")
        self.assertIsNone(stages[3]["refundCount"])

    def test_due_month_without_refund_is_zero_not_missing(self):
        dashboard = {"displayYear": 2026,
            "entityMonthlyRows": [{"period": "2026-08", "entity": "山西产品", "primary": 20}],
            "refunds": {"cohortRows": [], "asOfMonth": "2026-09"}, "retention": {"rows": []}}
        row = build_cohort_overview(dashboard)["rows"][0]
        self.assertEqual(row["refundCount"], 0)
        self.assertEqual(row["refundStages"][0]["refundCount"], 0)
        self.assertEqual(row["refundStages"][1]["refundCount"], 0)
        self.assertEqual(row["refundStages"][2]["status"], "not_due")

    def test_product_expansion_includes_refunds_grouped_by_booking_channel(self):
        product = PRODUCT_NAMES["龙腾出行机场随心行联合会员"]
        booking = {"fileName": "办理.csv", "schema": {"businessType": "rights_product"},
                   "records": [
                       {"日期": "2026-08-08", "充值账号": "13800000001",
                        "产品名称": product, "分销商": "渠道甲"},
                       {"日期": "2026-08-09", "充值账号": "13800000002",
                        "产品名称": product, "分销商": "渠道乙"},
                       {"日期": "2026-08-10", "充值账号": "13800000003",
                        "产品名称": product, "分销商": "渠道甲"},
                   ]}
        second_refund = refund("13800000002", amount="30")
        summary = build_refund_summary([source([refund(amount="20"), second_refund]), booking], 2026)
        dashboard = {"displayYear": 2026,
            "entityMonthlyRows": [{"period": "2026-08", "entity": product, "primary": 3}],
            "refunds": summary, "retention": {"rows": []}}
        channels = {row["channel"]: row for row in build_cohort_overview(dashboard)["rows"][0]["refundChannels"]}
        self.assertEqual(channels["渠道甲"]["bookingCount"], 2)
        self.assertEqual(channels["渠道甲"]["refundCount"], 1)
        self.assertEqual(channels["渠道甲"]["refundRate"], .5)
        self.assertEqual(channels["渠道甲"]["refundAmount"], 20)
        self.assertEqual(channels["渠道乙"]["bookingCount"], 1)
        self.assertEqual(channels["渠道乙"]["refundCount"], 1)
        self.assertEqual(channels["渠道乙"]["refundAmount"], 30)

    def test_sync_is_idempotent_and_supports_source_reversion(self):
        with tempfile.TemporaryDirectory() as folder, patch("storage.DB_PATH", Path(folder) / "test.db"), \
                patch("refund_sync.read_table", return_value=[refund()]), patch.object(Path, "read_bytes", return_value=b"version1"):
            init_storage()
            first = sync_export("source.csv")
            second = sync_export("source.csv")
            self.assertFalse(first["unchanged"])
            self.assertTrue(second["unchanged"])
            self.assertEqual(len(list_datasets()), 1)
            with patch.object(Path, "read_bytes", return_value=b"version2"):
                third = sync_export("source.csv")
                self.assertFalse(third["unchanged"])
            reverted = sync_export("source.csv")
            self.assertFalse(reverted["unchanged"])
            self.assertNotEqual(reverted["datasetId"], first["datasetId"])
            self.assertEqual(len(list_datasets()), 3)


if __name__ == "__main__":
    unittest.main()
