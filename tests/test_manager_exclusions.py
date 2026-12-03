"""客户经理看板排除门店/商家：关键字匹配 + 规则驱动。"""
import unittest
from datetime import date

import business_rules
import channel_filter
from business_derivation import _entity_tables


class ManagerExclusionRuleTests(unittest.TestCase):
    def test_keyword_matches_contained_name(self):
        rules = {'managerWhitelist': [], 'managerExclusions': [{'name': '中益', 'effective': '2026-01-01'}]}
        self.assertTrue(business_rules.manager_excluded('中益万雪茹', date(2026, 12, 1), rules))
        self.assertFalse(business_rules.manager_excluded('魏芳', date(2026, 12, 1), rules))

    def test_keyword_respects_effective_date(self):
        rules = {'managerWhitelist': [], 'managerExclusions': [{'name': '门店', 'effective': '2026-12-01'}]}
        self.assertFalse(business_rules.manager_excluded('西宁门店2', date(2026, 11, 30), rules))
        self.assertTrue(business_rules.manager_excluded('西宁门店2', date(2026, 12, 1), rules))

    def test_builtin_keywords_cover_stores_without_rules(self):
        rules = {'managerWhitelist': [], 'managerExclusions': []}
        for name in ('中益万雪茹', '西宁门店1', '绿叶', '圆方加盟店'):
            with self.subTest(name=name):
                self.assertTrue(
                    business_rules.manager_excluded(name, None, rules)
                    or any(keyword in name for keyword in channel_filter.MANAGER_EXCLUDED_ENTITIES | channel_filter.MANAGER_STORE_KEYWORDS))
        self.assertFalse(business_rules.manager_excluded('魏芳', None, rules))


class ManagerFilterTests(unittest.TestCase):
    def _mapping(self):
        return {'businessType': 'manager_topup', 'dateColumn': '日期',
                'fields': {'city': '地市', 'manager': '客户经理', 'amount': '金额'}}

    def test_filter_drops_store_rows_and_keeps_people(self):
        records = [
            {'日期': '2026-12-02', '地市': '西宁', '客户经理': '魏芳', '金额': 100},
            {'日期': '2026-12-02', '地市': '西宁', '客户经理': '中益万雪茹', '金额': 200},
            {'日期': '2026-12-02', '地市': '西宁门店3', '客户经理': '西宁门店3', '金额': 300},
        ]
        kept, stats = channel_filter.filter_channels(records, self._mapping())
        self.assertEqual([row['客户经理'] for row in kept], ['魏芳'])
        self.assertEqual(stats['excludedRows'], 2)


class ZeroEntityTests(unittest.TestCase):
    def test_entities_without_activity_are_dropped(self):
        tables = _entity_tables([], [], [
            {'period': '2026', 'entity': '魏芳', 'primary': 100.0, 'count': 1.0},
            {'period': '2026', 'entity': '西宁门店2', 'primary': 0.0, 'count': 0.0},
        ], '2026-12', entity_label='客户经理', primary_label='充值金额', count_mode=False)
        self.assertEqual([row['entity'] for row in tables['entityYearlyRows']], ['魏芳'])


if __name__ == '__main__':
    unittest.main()
