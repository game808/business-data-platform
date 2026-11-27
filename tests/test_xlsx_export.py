import io
import unittest
import zipfile
from xml.etree import ElementTree

from xlsx_export import build_manager_monthly_xlsx, build_micro_topup_monthly_xlsx


NS = {"x": "http://schemas.openxmlformats.org/spreadsheetml/2006/main"}


class XlsxExportTests(unittest.TestCase):
    def test_micro_topup_summary_is_grouped_by_month_with_totals(self):
        dashboard = {
            "businessType": "micro_topup", "displayYear": "2026",
            "distributorMonthlyRows": [
                {"period": "2026-01", "distributor": "渠道甲", "amount": 100.5, "profit": 10.25, "count": 2},
                {"period": "2026-01", "distributor": "渠道乙", "amount": 50, "profit": 3, "count": 1},
                {"period": "2026-02", "distributor": "渠道甲", "amount": 80, "profit": 6, "count": 1},
                {"period": "2026-03", "distributor": "空渠道", "amount": 0, "profit": None, "count": 0},
            ],
        }
        payload = build_micro_topup_monthly_xlsx(dashboard)
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            styles = archive.read("xl/styles.xml").decode("utf-8")
        merges = [item.attrib["ref"] for item in sheet.findall(".//x:mergeCell", NS)]
        self.assertEqual(merges, ["A2:A3"])
        self.assertIn("充值金额", ElementTree.tostring(sheet, encoding="unicode"))
        self.assertIn("渠道甲", ElementTree.tostring(sheet, encoding="unicode"))
        values = {cell.attrib["r"]: cell.findtext("x:v", namespaces=NS)
                  for cell in sheet.findall(".//x:c", NS) if cell.find("x:v", NS) is not None}
        self.assertEqual(float(values["C4"]), 150.5)
        self.assertEqual(float(values["D4"]), 13.25)
        self.assertEqual(float(values["C6"]), 80)
        self.assertIn('rgb="FF3F9DD3"', styles)

    def test_qinghai_exports_all_channels_and_exact_totals(self):
        rows = [{"period": "2026-11", "distributor": f"渠道{i}", "amount": 100.25 + i,
                 "count": i + 1, "profit": -999} for i in range(45)]
        payload = build_micro_topup_monthly_xlsx({
            "businessType": "qinghai_topup", "displayYear": "2026",
            "distributorMonthlyRows": rows,
        })
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
        text = ElementTree.tostring(sheet, encoding="unicode")
        self.assertIn("充值笔数", text)
        self.assertNotIn("利润", text)
        self.assertIn("渠道44", text)
        values = {cell.attrib["r"]: float(cell.findtext("x:v", namespaces=NS))
                  for cell in sheet.findall(".//x:c", NS) if cell.find("x:v", NS) is not None}
        self.assertEqual(values["C47"], sum(row["amount"] for row in rows))
        self.assertEqual(values["D47"], sum(row["count"] for row in rows))

    def test_manager_summary_has_month_pairs_and_future_zeroes(self):
        dashboard = {
            "businessType": "manager_topup", "displayYear": "2026",
            "entityMonthlyRows": [
                {"period": "2026-04", "city": "海西", "manager": "甲", "primary": 100, "count": 2},
                {"period": "2026-05", "city": "海西", "manager": "甲", "primary": 200, "count": 3},
                {"period": "2026-04", "city": "黄南", "manager": "乙", "primary": 50, "count": 1},
                {"period": "2026-05", "city": "黄南", "manager": "乙", "primary": 0, "count": 0},
            ],
        }
        payload = build_manager_monthly_xlsx(dashboard)
        with zipfile.ZipFile(io.BytesIO(payload)) as archive:
            sheet = ElementTree.fromstring(archive.read("xl/worksheets/sheet1.xml"))
            styles = archive.read("xl/styles.xml").decode("utf-8")
        text = ElementTree.tostring(sheet, encoding="unicode")
        self.assertIn("2026-04", text)
        self.assertIn("2026-12", text)
        self.assertIn("充值金额(元)", text)
        self.assertIn("充值笔数", text)
        merges = [item.attrib["ref"] for item in sheet.findall(".//x:mergeCell", NS)]
        self.assertIn("A1:A2", merges)
        self.assertIn("C1:D1", merges)
        values = {cell.attrib["r"]: cell.findtext("x:v", namespaces=NS)
                  for cell in sheet.findall(".//x:c", NS) if cell.find("x:v", NS) is not None}
        self.assertEqual(float(values["C3"]), 100)
        self.assertEqual(float(values["D3"]), 2)
        self.assertEqual(float(values["T3"]), 0)
        self.assertIn('rgb="FFB7D8EA"', styles)


if __name__ == "__main__":
    unittest.main()
