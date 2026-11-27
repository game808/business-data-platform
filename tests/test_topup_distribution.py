from types import SimpleNamespace
import copy
import hashlib
import io
import json
import tempfile
import unittest
from datetime import datetime
from pathlib import Path
from unittest.mock import patch

from app import (DashboardHandler, _detect_upload_business_type, _latest_dashboard,
                 _split_qinghai_changchuan, _statistics_records, _topup_distribution)
from storage import init_storage, save_dataset, delete_dataset
from auth_helpers import authenticated


def row(channel, amount, order, day="2026-09-01"):
    return {"日期": day, "分销商": channel, "充值金额": amount, "面值": amount,
            "订单号": order, "销售价": amount, "进货价": amount - 1, "进货渠道": "青海移动(文航)"}


def dataset(records):
    return {"fileName": "话费总表.csv", "schema": {"businessType": "topup_total"}, "records": records}


class TopupDistributionTests(unittest.TestCase):
    def setUp(self):
        self.rows = [row("广州白驹话费", 100, "m"), row("内部测试账号", 200, "q"),
                     row("江苏中核英科", 30, "shared"), row("新渠道", 999, "x"), row("", 999, "blank")]

    def dashboards(self, datasets):
        with patch("dashboards.list_datasets", return_value=[{"datasetId": str(i)} for i in range(len(datasets))]), \
                patch("dashboards.get_dataset", side_effect=lambda key: datasets[int(key)]):
            return {kind: _latest_dashboard(kind) for kind in
                    ("micro_topup", "qinghai_topup", "rights_product", "manager_topup")}

    def test_union_and_shared_assignment_without_raw_mutation(self):
        data = dataset(self.rows)
        original = copy.deepcopy(data)
        self.assertEqual(_topup_distribution(data), {
            "micro_topup": 4, "qinghai_topup": 5, "sharedRows": 4, "includedRows": 5, "excludedRows": 0})
        union, scope = _statistics_records(data)
        self.assertEqual(len(union), 3)
        self.assertEqual(scope["channelCount"], 48)
        self.assertEqual(len(_statistics_records(data, "micro_topup")[0]), 4)
        self.assertEqual(len(_statistics_records(data, "qinghai_topup")[0]), 5)
        with self.assertRaises(ValueError):
            _statistics_records(data, "rights_product")
        dashboards = self.dashboards([data])
        self.assertEqual(dashboards["micro_topup"]["monthly"]["amount"], 999)
        self.assertEqual(dashboards["qinghai_topup"]["monthly"]["amount"], 2328)
        self.assertIsNone(dashboards["rights_product"])
        self.assertIsNone(dashboards["manager_topup"])
        self.assertEqual(data, original)

    def test_confirmed_aliases_route_and_group_under_canonical_names(self):
        rows = [row("成都快快收青海话费B", 10, "a"), row("快快收", 20, "b"),
                row(" 四川千行你我B ", 30, "c"), row("青海享瑞杰网络科技有限公司", 40, "d"),
                row("四川千行你我A", 50, "e"), row("四川千行你我C", 60, "f")]
        data = dataset(rows)
        original = copy.deepcopy(data)
        self.assertEqual(_topup_distribution(data), {
            "micro_topup": 3, "qinghai_topup": 6, "sharedRows": 3, "includedRows": 6, "excludedRows": 0})
        kept, _ = _statistics_records(data, "qinghai_topup")
        self.assertEqual([r["分销商"] for r in kept],
                         ["快快收", "快快收", "四川千行", "青海享瑞杰", "四川千行你我A", "四川千行你我C"])
        dashboards = self.dashboards([data])
        self.assertIsNone(dashboards["micro_topup"])
        self.assertEqual(dashboards["qinghai_topup"]["monthly"]["amount"], 210)
        self.assertEqual(data, original)

    def test_alias_and_short_name_orders_deduplicate_across_uploads(self):
        old = dataset([row("成都快快收青海话费B", 10, "same")])
        new = dataset([row("快快收", 20, "same"), row("四川千行你我B", 30, "new")])
        dashboard = self.dashboards([new, old])["qinghai_topup"]
        self.assertEqual(dashboard["monthly"]["amount"], 50)
        self.assertEqual(dashboard["skippedDuplicateRowCount"], 1)

    def test_new_qinghai_channels_are_isolated_and_hebei_meicheng_is_canonicalized(self):
        qinghai_names = [
            "河北美成", "河北美成青海大额话费B", "美成", "南京灵壳", "杭州祖玛",
            "广州翼游2", "摘星社信息科技", "湖南幻之城", "广州瑞弘", "杭州斯凯",
            "河北美成四川联通.成都电信.江西电信", "河北美成青海话费B(客户经理)",
        ]
        data = dataset([row(name, index + 1, f"qh-{index}") for index, name in enumerate(qinghai_names)])
        qinghai_rows, _ = _statistics_records(data, "qinghai_topup")
        micro_rows, _ = _statistics_records(data, "micro_topup")
        self.assertEqual(len(qinghai_rows), len(qinghai_names))
        self.assertEqual(len(micro_rows), len(qinghai_names) - 3)
        self.assertEqual([item["分销商"] for item in qinghai_rows[:3]], ["河北美成"] * 3)
        self.assertEqual(qinghai_rows[5]["分销商"], "广州翼游")
        self.assertEqual(qinghai_rows[-2]["分销商"], "河北美成")
        self.assertEqual(qinghai_rows[-1]["分销商"], "客户经理")

    def test_qinghai_requires_wenhang_purchase_channel(self):
        wenhang = row("河北美成", 100, "qh-wenhang")
        national = row("河北美成", 200, "qh-national")
        national["进货渠道"] = "全国移动小额"
        future_channel = row("未来新增青海渠道", 300, "qh-future")
        data = dataset([wenhang, national, future_channel])
        kept, scope = _statistics_records(data, "qinghai_topup")
        self.assertEqual([item["订单号"] for item in kept], ["qh-wenhang", "qh-future"])
        self.assertEqual(scope["purchaseChannelExcludedRows"], 1)
        self.assertEqual(scope["unlistedIncludedRows"], 1)
        self.assertEqual(scope["purchaseChannelScope"], "仅统计同时包含“青海、文航”的进货渠道")

    def test_qinghai_changchuan_is_split_by_manager_order(self):
        topup = dataset([
            row("青海畅传", 10, "o1"), row("青海畅传", 20, "o2"),
            row("青海畅传", 30, "o3"), row("青海畅传", 40, "o4"),
            row("青海畅传", 50, "missing"),
        ])
        index = {
            "o1": {"city": "圆方", "manager": "甲"},
            "o2": {"city": "中益", "manager": "乙"},
            "o3": {"city": "化隆", "manager": "绿叶"},
            "o4": {"city": "海西", "manager": "丙"},
        }
        original = copy.deepcopy(topup)
        enriched, quality = _split_qinghai_changchuan(topup, index)
        kept, _ = _statistics_records({**enriched, "schema": {"businessType": "qinghai_topup"}})
        self.assertEqual([r["分销商"] for r in kept], ["圆方", "中益", "绿叶", "客户经理", "客户经理"])
        self.assertEqual(quality, {"changchuanRows": 5, "changchuanMatchedRows": 5,
                                   "changchuanUnmatchedRows": 0,
                                   "changchuanOrderMatchedRows": 4,
                                   "changchuanPhoneMatchedRows": 0,
                                   "changchuanFallbackMatchedRows": 0,
                                   "changchuanAmbiguousRows": 0,
                                   "changchuanDefaultedRows": 1})
        self.assertEqual(topup, original)

    def test_qinghai_changchuan_historical_fallback_requires_a_unique_time_and_amount_match(self):
        topup = dataset([row("青海畅传", 30, "rounded-order", "2026-08-31 22:55:03")])
        topup["records"][0]["充值账号"] = "'13800000000'"
        manager = {"orders": {}, "phoneTimeAmount": {
            ("13800000000", "2026-08-31", 30.0): [(datetime.fromisoformat("2026-08-31 22:55:02.999997"), "客户经理")]
        }, "timeAmount": {}}
        enriched, quality = _split_qinghai_changchuan(topup, manager)
        self.assertEqual(enriched["records"][0]["分销商"], "客户经理")
        self.assertEqual(quality["changchuanPhoneMatchedRows"], 1)

        manager["phoneTimeAmount"][("13800000000", "2026-08-31", 30.0)].append(
            (datetime.fromisoformat("2026-08-31 22:55:02.999997"), "绿叶"))
        unresolved, quality = _split_qinghai_changchuan(topup, manager)
        self.assertEqual(unresolved["records"][0]["分销商"], "客户经理")
        self.assertEqual(quality["changchuanAmbiguousRows"], 1)
        self.assertEqual(quality["changchuanDefaultedRows"], 1)

    def test_qinghai_changchuan_matches_special_channels_one_to_one(self):
        topup = dataset([
            row("青海畅传", 10, "p1", "2026-08-10 10:00:00"),
            row("青海畅传", 20, "p2", "2026-08-10 10:01:00"),
            row("青海畅传", 30, "p3", "2026-08-10 10:02:00"),
        ])
        for item, phone in zip(topup["records"], ["13800000001", "13800000002", "13800000003"]):
            item["充值账号"] = phone
        manager = {"orders": {}, "phoneTimeAmount": {
            ("13800000001", "2026-08-10", 10.0): [
                (datetime.fromisoformat("2026-08-10 10:00:00"), "中益", ("m1",))],
            ("13800000002", "2026-08-10", 20.0): [
                (datetime.fromisoformat("2026-08-10 10:01:00"), "绿叶", ("m2",))],
            ("13800000003", "2026-08-10", 30.0): [
                (datetime.fromisoformat("2026-08-10 10:02:00"), "圆方", ("m3",)),
                (datetime.fromisoformat("2026-08-10 10:02:00"), "中益", ("m4",))],
        }, "timeAmount": {}, "consumed": set()}
        enriched, quality = _split_qinghai_changchuan(topup, manager)
        self.assertEqual([item["分销商"] for item in enriched["records"]], ["中益", "绿叶", "客户经理"])
        self.assertEqual(quality["changchuanPhoneMatchedRows"], 2)
        self.assertEqual(quality["changchuanDefaultedRows"], 1)

        repeated = dataset([
            row("青海畅传", 10, "r1", "2026-08-10 10:00:00"),
            row("青海畅传", 10, "r2", "2026-08-10 10:00:00"),
        ])
        for item in repeated["records"]:
            item["充值账号"] = "13800000001"
        manager["consumed"].clear()
        enriched, quality = _split_qinghai_changchuan(repeated, manager)
        self.assertEqual([item["分销商"] for item in enriched["records"]], ["中益", "客户经理"])
        self.assertEqual(quality["changchuanPhoneMatchedRows"], 1)

    def test_direct_special_channels_never_fall_back_to_manager(self):
        topup = dataset([
            row("中益", 10, "direct-1"),
            row("圆方", 20, "direct-2"),
            row("绿叶", 30, "direct-3"),
        ])
        enriched, quality = _split_qinghai_changchuan(
            topup, {"orders": {}, "phoneTimeAmount": {}, "timeAmount": {}, "consumed": set()}
        )
        self.assertEqual([item["分销商"] for item in enriched["records"]], ["中益", "圆方", "绿叶"])
        self.assertEqual(quality["changchuanRows"], 0)
        self.assertEqual(quality["changchuanDefaultedRows"], 0)

    def test_each_dashboard_deduplicates_shared_orders_and_accumulates_history(self):
        old = dataset(self.rows + [row("江苏中核英科", 10, "previous-year", "2025-09-01")])
        shared = row("江苏中核英科", 40, "shared", "2026-09-02")
        new = dataset([shared, copy.deepcopy(shared), row("江苏中核英科", 20, "next", "2026-09-02")])
        dashboards = self.dashboards([new, old])
        self.assertEqual(dashboards["micro_topup"]["monthly"]["amount"], 999)
        self.assertEqual(dashboards["micro_topup"]["daily"]["latestPeriod"], "2026-09-01")
        for kind, amount in [("qinghai_topup", 2358)]:
            dashboard = dashboards[kind]
            self.assertEqual(dashboard["daily"]["amount"], 60)
            self.assertEqual(dashboard["monthly"]["amount"], amount)
            self.assertEqual(dashboard["yearly"]["amount"], amount)
            self.assertEqual(dashboard["monthly"]["yoyAmount"], 10)
            self.assertEqual(dashboard["daily"]["latestPeriod"], "2026-09-02")
            self.assertEqual(dashboard["skippedDuplicateRowCount"], 2)

    def test_existing_single_category_upload_remains_isolated_and_deduplicates(self):
        single = dataset([row("江苏中核英科", 50, "shared")])
        single["schema"]["businessType"] = "micro_topup"
        only = self.dashboards([single])
        self.assertIsNone(only["qinghai_topup"])
        mixed = self.dashboards([single, dataset(self.rows)])
        self.assertEqual(mixed["micro_topup"]["monthly"]["amount"], 999)
        self.assertEqual(mixed["qinghai_topup"]["monthly"]["amount"], 2328)

    def test_deleting_original_removes_contributions_from_both_dashboards(self):
        with tempfile.TemporaryDirectory() as directory, patch("storage.DB_PATH", Path(directory) / "test.db"):
            init_storage()
            data = dataset(self.rows)
            save_dataset("total", data["fileName"], data["records"], data["schema"])
            self.assertIsNotNone(_latest_dashboard("micro_topup"))
            self.assertIsNotNone(_latest_dashboard("qinghai_topup"))
            delete_dataset("total")
            self.assertIsNone(_latest_dashboard("micro_topup"))
            self.assertIsNone(_latest_dashboard("qinghai_topup"))

    def handler(self, path, payload, headers=None):
        handler = DashboardHandler.__new__(DashboardHandler)
        handler.path = path
        handler.server = SimpleNamespace(server_port=8765, server_address=("127.0.0.1", 8765))
        handler.headers = {"Host": "127.0.0.1:8765", "X-Dashboard-Request": "1", "Content-Length": str(len(payload)), **(headers or {})}
        handler.rfile = io.BytesIO(payload)
        replies = []
        handler._json = lambda status, result: replies.append((status, result))
        handler._error = lambda status, message: replies.append((status, message))
        return handler, replies

    def test_micro_excludes_only_distributors_exclusively_using_qinghai_wenhang(self):
        qinghai_only = row("青海专营", 10, "qh-only")
        mixed_qinghai = row("混合渠道", 20, "mixed-qh")
        mixed_other = row("混合渠道", 30, "mixed-other", "2026-08-01")
        mixed_other["进货渠道"] = "全国移动小额"
        other = row("普通渠道", 40, "other")
        other["进货渠道"] = "全国移动小额"
        source = [dataset([qinghai_only, mixed_qinghai, other]), dataset([mixed_other])]
        before = copy.deepcopy(source)
        data = self.dashboards(source)["micro_topup"]
        self.assertEqual(data["monthly"]["amount"], 60)
        self.assertEqual(data["yearly"]["amount"], 90)
        self.assertEqual(data["channelScope"]["qinghaiOnlyDistributors"], ["青海专营"])
        self.assertEqual(data["channelScope"]["qinghaiOnlyExcludedRows"], 1)
        self.assertEqual(source, before)

    def test_micro_missing_purchase_channel_is_kept_for_review(self):
        known = row("资料不完整", 10, "known")
        missing = row("资料不完整", 20, "missing")
        missing["进货渠道"] = ""
        data = self.dashboards([dataset([known, missing])])["micro_topup"]
        self.assertEqual(data["monthly"]["amount"], 30)
        self.assertEqual(data["channelScope"]["qinghaiOnlyDistributors"], [])

    def test_special_manager_rows_are_only_in_qinghai_with_canonical_channels(self):
        import dashboards
        topup = dataset([row('青海畅传', amount, str(index), '2026-11-01')
                         for index, amount in enumerate([10, 20, 30, 50])])
        manager = {'fileName': '客户经理.csv', 'schema': {'businessType': 'manager_topup'},
                   'records': [{'日期': '2026-11-01', '地市': city, '客户经理': name,
                                '充值金额': amount, '订单号': str(index)}
                               for index, (city, name, amount) in enumerate([
                                   ('铁通果洛', '铁通果洛', 10), ('海西', '刘述伟', 20),
                                   ('青海', '金拇指', 30), ('终端公司', '马成君', 50), ('海东', '正常经理', 40)])]}
        manager['records'][3]['订单号'] = "'3',微信订单号123"
        manager['records'].append({'日期': '2026-11-01', '地市': '终端公司', '客户经理': '另一经理',
                                   '充值金额': 60, '订单号': 'terminal-only'})
        before = copy.deepcopy([topup, manager])
        items = [{'datasetId': 'topup', 'businessType': 'topup_total'},
                 {'datasetId': 'manager', 'businessType': 'manager_topup'}]
        with patch.object(dashboards, 'list_datasets', return_value=items), \
             patch.object(dashboards, 'get_dataset', side_effect=lambda key: {'topup': topup, 'manager': manager}[key]):
            qinghai = dashboards._latest_dashboard('qinghai_topup', 2026)
            managers = dashboards._latest_dashboard('manager_topup', 2026)
        names = {group['distributor'] for group in qinghai['distributorMonthlyFaces']}
        self.assertEqual(names, {'铁通', '刘述伟', '青海金拇指', '终端公司'})
        self.assertEqual(qinghai['monthly']['amount'], 170)
        terminal = next(group for group in qinghai['distributorMonthlyFaces'] if group['distributor'] == '终端公司')
        self.assertEqual(terminal['amount'], 110)
        self.assertEqual(terminal['count'], 2)
        self.assertEqual(managers['monthly']['amount'], 40)
        self.assertEqual([topup, manager], before)

    def test_upload_saves_total_once_and_reports_distribution(self):
        payload = b"test"
        handler, replies = self.handler("/api/upload", payload, {"X-Filename": "total.csv", "X-Business-Type": "topup_total"})
        with patch("app.find_dataset_by_hash", return_value=None), patch("app.list_datasets", return_value=[]), patch("app.read_table", return_value=self.rows), patch("app.save_dataset") as save, authenticated():
            handler.do_POST()
        self.assertEqual(replies[0][0], 200, replies)
        self.assertEqual(replies[0][1]["businessType"], "topup_total")
        self.assertEqual(replies[0][1]["distribution"]["sharedRows"], 4)
        save.assert_called_once()
        self.assertEqual(save.call_args.args[2], self.rows)
        self.assertEqual(save.call_args.args[3]["businessType"], "topup_total")

    def test_upload_without_category_auto_detects_and_saves_topup_total(self):
        payload = b"test"
        handler, replies = self.handler("/api/upload", payload, {"X-Filename": "每日总数据.csv"})
        with patch("app.find_dataset_by_hash", return_value=None), patch("app.list_datasets", return_value=[]), patch("app.read_table", return_value=self.rows), patch("app.save_dataset") as save, authenticated():
            handler.do_POST()
        self.assertEqual(replies[0][0], 200, replies)
        self.assertEqual(replies[0][1]["businessType"], "topup_total")
        self.assertEqual(replies[0][1]["classificationMode"], "auto")
        self.assertEqual(replies[0][1]["distribution"]["includedRows"], 5)
        self.assertEqual(save.call_args.args[3]["classificationMode"], "auto")

    def test_duplicate_upload_is_rejected_before_parsing(self):
        payload = b"same-file-content"
        handler, replies = self.handler("/api/upload", payload, {"X-Filename": "重复.xlsx"})
        existing = {"datasetId": "old", "fileName": "原文件.xlsx", "contentHash": hashlib.sha256(payload).hexdigest()}
        with patch("app.find_dataset_by_hash", return_value=existing), patch("app.read_table") as read, authenticated():
            handler.do_POST()
        self.assertEqual(replies[0][0], 409)
        self.assertIn("文件已存在", replies[0][1]["error"])
        read.assert_not_called()

    def test_auto_detection_covers_each_supported_table_shape(self):
        examples = [
            ("rights_product", [{"接单时间": "2026-09-01", "产品名称": "会员", "分销商": "广州白驹", "手机号": "13800000000"}]),
            ("rights_retention", [{"办理月份": "2026-08", "留存月份": "2026-09", "产品名称": "会员", "留存量": 8}]),
            ("manager_topup", [{"日期": "2026-09-01", "地市": "海西", "客户经理": "张三", "充值金额": 100, "订单号": "m1"}]),
            ("rights_refund", [{"统计日期": "2026-09-02", "办理时间": "2026-08-01", "办理业务名称": "会员", "受理号码": "13800000000", "退费金额": 30}]),
        ]
        for expected, records in examples:
            with self.subTest(expected=expected):
                detected, mapping = _detect_upload_business_type(records, "数据.xlsx")
                self.assertEqual(detected, expected)
                self.assertEqual(mapping["businessType"], expected)
        with self.assertRaisesRegex(ValueError, "无法根据表头识别"):
            _detect_upload_business_type([{"备注": "没有业务字段"}], "未知.xlsx")

    def test_phone_only_retention_auto_detects_without_stealing_rights_uploads(self):
        rows = [{"手机号": "13800000001"}]
        detected, mapping = _detect_upload_business_type(rows, "2026年9月次月留存.xlsx")
        self.assertEqual(detected, "rights_retention")
        self.assertEqual(mapping["retentionInputMode"], "phone_detail")
        self.assertEqual(mapping["fields"]["phone"], "手机号")
        self.assertEqual(_detect_upload_business_type(rows, "普通数据.xlsx")[0], "rights_retention")

    def test_refund_with_acceptance_date_is_not_misclassified_as_retention(self):
        rows = [{"受理日期": "2026-09-12", "受理号码（业务号码）": "13800000000",
                 "办理业务名称": "龙腾出行机场随心行联合会员", "充值金额": 30,
                 "办理时间": "2026-08-01"}]
        detected, mapping = _detect_upload_business_type(rows, "退费数据.xlsx")
        self.assertEqual(detected, "rights_refund")
        self.assertEqual(mapping["fields"]["registered_date"], "受理日期")
        rights = [{"接单时间": "2026-09-01", "手机号": "13800000001", "产品名称": "会员", "分销商": "广州白驹"}]
        self.assertEqual(_detect_upload_business_type(rights, "普通数据.xlsx")[0], "rights_product")

if __name__ == "__main__":
    unittest.main()
