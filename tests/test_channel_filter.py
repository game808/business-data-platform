import copy
import json
import unittest
from datetime import date
from unittest.mock import patch

from channel_filter import WHITELIST_PATH, MICRO_EXCLUDED_DISTRIBUTORS, MICRO_EXCLUSION_ADDITIONS, filter_channels, micro_exclusion_names
from app import _latest_dashboard, _statistics_records


class ChannelFilterTests(unittest.TestCase):
    def test_explicit_channel_exclusion_keeps_raw_records_and_similar_names(self):
        rows=[{'分销商':'长沙今溪文化'},{'分销商':'长沙今溪文化分公司'},{'分销商':'其他'}]
        original=copy.deepcopy(rows)
        kept,scope=filter_channels(rows,{'businessType':'rights_product','fields':{'distributor':'分销商'}})
        self.assertEqual([r['分销商'] for r in kept],['长沙今溪文化分公司','其他'])
        self.assertEqual(scope['excludedRows'],1)
        self.assertEqual(rows,original)


    def test_rights_channels_are_all_included_while_other_businesses_keep_filters(self):
        rows=[{'分销商':'成都匠心慧巨'},{'分销商':'新渠道'},{'分销商':'其他'}]
        kept,scope=filter_channels(rows,{'businessType':'rights_product','fields':{'distributor':'分销商'}})
        self.assertEqual(kept,rows)
        self.assertEqual(scope['excludedRows'],0)
        self.assertTrue(scope['includesAllChannels'])
        micro,_=filter_channels(rows,{'businessType':'micro_topup','fields':{'distributor':'分销商'}})
        self.assertEqual(micro,rows)

    def test_micro_named_exclusions_match_exactly_and_preserve_other_businesses(self):
        names = list(MICRO_EXCLUDED_DISTRIBUTORS)
        rows = [{'分销商': name} for name in [*names, '北京中益分公司', '普通渠道']]
        before = copy.deepcopy(rows)
        mapping = {'businessType': 'micro_topup', 'fields': {'distributor': '分销商'}}
        kept, scope = filter_channels(rows, mapping)
        self.assertEqual([r['分销商'] for r in kept], ['北京中益分公司', '普通渠道'])
        self.assertEqual(scope['excludedRows'], len(names))
        other, _ = filter_channels(rows, {**mapping, 'businessType': 'qinghai_topup'})
        self.assertEqual(len(other), len(rows))
        self.assertEqual(rows, before)

    def test_new_exclusions_upgrade_existing_saved_lists(self):
        saved = {'microExcludedDistributors': ['已有排除渠道']}
        self.assertEqual(micro_exclusion_names(saved), ['已有排除渠道', *MICRO_EXCLUSION_ADDITIONS])
        rows = [{'分销商': name} for name in [*MICRO_EXCLUSION_ADDITIONS, '普通渠道']]
        kept, _ = filter_channels(rows, {'businessType': 'micro_topup', 'fields': {'distributor': '分销商'}})
        self.assertEqual(kept, [{'分销商': '普通渠道'}])
        self.assertEqual(micro_exclusion_names({'microExcludedDistributors': [], 'microExclusionVersion': 2}), [])

    def test_manager_excludes_special_cities_and_managers_by_exact_name(self):
        rows = [
            {'地市': '中益', '客户经理': '甲'},
            {'地市': '圆方', '客户经理': '乙'},
            {'地市': '终端公司', '客户经理': '丙'},
            {'地市': '城中', '客户经理': '绿叶'},
            {'地市': '海西', '客户经理': '正常经理'},
            {'地市': '城中', '客户经理': '绿叶分公司'},
        ]
        before = copy.deepcopy(rows)
        kept, scope = filter_channels(rows, {'businessType': 'manager_topup',
                                             'fields': {'city': '地市', 'manager': '客户经理'}})
        self.assertEqual(kept, rows[4:])
        self.assertEqual(scope['excludedRows'], 4)
        self.assertEqual(rows, before)

    def test_confirmed_snapshot_and_special_names(self):
        config = json.loads(WHITELIST_PATH.read_text(encoding="utf-8"))
        for kind, count in [("rights_product", 12), ("micro_topup", 20), ("qinghai_topup", 29), ("manager_topup", 6)]:
            self.assertEqual(len(set(config[kind])), count)
        self.assertIn("其他", config["rights_product"])
        self.assertIn("内部测试账号", config["qinghai_topup"])
        self.assertIn("客户经理", config["qinghai_topup"])
        self.assertIn("河北美成", config["qinghai_topup"])
        self.assertNotIn("河北美成", config["micro_topup"])
        self.assertEqual(config["micro_topup"], [
            "江苏中核", "广州易尊", "成都云盛恒达", "成都盛川", "南京红泉", "广州白驹",
            "万兴瑞和", "成都佩森", "合肥哲林", "广州咕叮", "浙江三合", "众视广联", "枣米糖",
            "音联互动", "昆明拓润", "成都天众诚", "杭州致柔", "南京铭达", "河南开心连连",
            "四川千行你我A",
        ])

    def test_exact_names_and_business_isolation_without_mutation(self):
        rows = [{"分 销 商": name} for name in [" 广州白驹话费 ", "广州白驹", "新渠道", "", None]]
        before = copy.deepcopy(rows)
        kept, scope = filter_channels(rows, {"businessType": "micro_topup", "fields": {"distributor": "分 销 商"}})
        self.assertEqual(kept, [{"分 销 商": "广州白驹"}, *rows[1:]])
        self.assertEqual(scope["excludedRows"], 0)
        self.assertEqual(rows, before)
        manager_rows = [{"地市": name} for name in ["海西", " 海东市 ", "张旭腾", "西宁", ""]]
        manager_before = copy.deepcopy(manager_rows)
        kept, scope = filter_channels(manager_rows, {"businessType": "manager_topup", "fields": {"city": "地市"}})
        self.assertEqual(kept, [manager_rows[0], {"地市": "海东"}, *manager_rows[2:]])
        self.assertEqual(scope["scopeLabel"], "全部地市")
        self.assertEqual(scope["excludedRows"], 0)
        self.assertEqual(manager_rows, manager_before)

    def test_missing_column_and_missing_config_do_not_allow_all(self):
        with self.assertRaises(ValueError):
            filter_channels([{}], {"businessType": "rights_product", "fields": {}})
        with patch("channel_filter.WHITELIST_PATH") as path:
            path.read_text.return_value = '{}'
            with self.assertRaises(ValueError):
                filter_channels([{}], {"businessType": "micro_topup", "fields": {"distributor": "分销商"}})

    def test_incremental_filter_precedes_dedup_dates_and_comparisons(self):
        def row(day, name, amount, order):
            return {"日期": day, "分销商": name, "充值金额": amount, "面值": amount,
                    "进货渠道": "全国移动小额", "销售价": amount, "进货价": amount - 1, "订单号": order}
        old = {"id": "old", "fileName": "历史.xlsx", "schema": {"businessType": "micro_topup"},
               "records": [row("2025-08-01", "广州白驹话费", 10, "old"), row("2026-08-01", "广州白驹话费", 20, "same")]}
        new = {"id": "new", "fileName": "每日.xlsx", "schema": {"businessType": "micro_topup"},
               "records": [row("2026-08-02", "广州白驹话费", 30, "new"), row("2026-12-31", "新渠道", 900, "same")]}
        original = copy.deepcopy([new, old])
        with patch("dashboards.list_datasets", return_value=[{"datasetId": "new"}, {"datasetId": "old"}]), patch("dashboards.get_dataset", side_effect=lambda key: {"new": new, "old": old}[key]):
            dashboard = _latest_dashboard("micro_topup")
        self.assertEqual(dashboard["daily"]["latestPeriod"], "2026-08-02")
        self.assertEqual(dashboard["monthly"]["amount"], 50)
        self.assertEqual(dashboard["yearly"]["amount"], 50)
        self.assertEqual(dashboard["monthly"]["yoyAmount"], 10)
        self.assertEqual(dashboard["channelScope"]["excludedRows"], 0)
        self.assertEqual([new, old], original)
        records, scope = _statistics_records(new)
        self.assertEqual(len(records), 1)
        self.assertEqual(scope["excludedRows"], 0)

    def test_dashboard_keeps_today_raw_but_only_counts_through_yesterday(self):
        def row(day, amount, order):
            return {"日期": day, "分销商": "广州白驹话费", "充值金额": amount, "面值": amount,
                    "进货渠道": "全国移动小额", "销售价": amount, "进货价": amount - 1, "订单号": order}
        data = {"id": "cutoff", "fileName": "每日总表.xlsx", "schema": {"businessType": "micro_topup"},
                "records": [row("2026-09-05", 10, "old"), row("2026-09-06", 20, "yesterday"),
                            row("2026-09-07", 30, "today"), row("2026-09-08", 40, "future")]}
        original = copy.deepcopy(data)
        with patch("dashboards._reporting_cutoff_date", return_value=date(2026, 9, 6)), \
                patch("dashboards.list_datasets", return_value=[{"datasetId": "cutoff", "businessType": "micro_topup"}]), \
                patch("dashboards.get_dataset", return_value=data):
            dashboard = _latest_dashboard("micro_topup")
        self.assertEqual(dashboard["daily"]["latestPeriod"], "2026-09-06")
        self.assertEqual(dashboard["monthly"]["amount"], 30)
        self.assertEqual(dashboard["cutoffExcludedRows"], 2)
        self.assertEqual(data, original)

    def test_unlisted_only_does_not_create_a_dashboard(self):
        data = {"fileName": "权益.xlsx", "schema": {"businessType": "rights_product"},
                "records": [{"日期": "2030-01-01", "产品名称": "产品A", "分销商": "新渠道"}]}
        with patch("dashboards.list_datasets", return_value=[{"datasetId": "x"}]), patch("dashboards.get_dataset", return_value=data):
            self.assertIsNone(_latest_dashboard("rights_product"))


if __name__ == "__main__":
    unittest.main()
