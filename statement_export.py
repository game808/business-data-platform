"""Render the approved simple statement from unchanged settlement amounts."""
import copy
import io
import re
import zipfile
from datetime import datetime, timedelta
from decimal import Decimal
from xml.etree import ElementTree as ET

NS = 'http://schemas.openxmlformats.org/spreadsheetml/2006/main'
ET.register_namespace('', NS)


def q(name):
    return '{'+NS+'}'+name


def format_period(item):
    start, end = item['start'], item['end']
    try:
        a, b = datetime.fromisoformat(start), datetime.fromisoformat(end)
        boundary = b + timedelta(seconds=1) if len(end)>10 and b.second==59 else b
        midnight = not (a.hour or a.minute or a.second or boundary.hour or boundary.minute or boundary.second)
        if (len(start)>10 or len(end)>10) and not midnight:
            def time_text(value):
                return value.strftime('%H:%M:%S' if value.second else '%H:%M')
            return f'{a.month}.{a.day} {time_text(a)}\n至 {b.month}.{b.day} {time_text(b)}'
        return f'{a.month}.{a.day}-{b.month}.{b.day}'
    except ValueError:
        return start+' 至 '+end


def statement_filename(month, channel):
    year, month_number = month.split("-")
    channel = re.sub(r'[<>:"/\\|?*\x00-\x1f]', "_", channel).strip().rstrip(". ")
    return f"{year}.{int(month_number)}月权益对账单（{channel}）.xlsx"


def prepare_statement(data):
    if not data['details']:
        raise ValueError('无可生成的结算明细')
    rows = [dict(row, periodLabel=format_period(row)) for row in data['details']]
    rows.sort(key=lambda row: Decimal(row['total']) < 0)
    if sum((Decimal(r['total']) for r in rows), Decimal(0)) != Decimal(data['total']):
        raise ValueError('账单明细与合计不一致，请重新核对核算数据')
    return {**data, 'details': rows, 'quantityTotal': sum(r['quantity'] or 0 for r in rows)}


def build_statement_xlsx(data):
    from app_paths import resource_path
    data = prepare_statement(data)
    with zipfile.ZipFile(resource_path('statement-template.xlsx')) as source:
        root = ET.fromstring(source.read('xl/worksheets/sheet1.xml'))
        sheet = root.find(q('sheetData'))
        original = {int(row.get('r')): copy.deepcopy(row) for row in sheet}
        sheet.clear()

        def row_at(source_row, target):
            row = copy.deepcopy(original[source_row])
            row.set('r', str(target))
            for cell in row:
                cell.set('r', re.sub(r'\d+$', str(target), cell.get('r', '')))
            return row

        def set_cell(row, col, value, formula=None):
            ref = col + row.get('r')
            cell = next((c for c in row if c.get('r') == ref), None)
            if cell is None:
                cell = ET.SubElement(row, q('c'), {'r': ref})
            for child in list(cell):
                cell.remove(child)
            cell.attrib.pop('t', None)
            if formula:
                ET.SubElement(cell, q('f')).text = formula
                ET.SubElement(cell, q('v')).text = str(value)
            elif isinstance(value, (int, Decimal)):
                ET.SubElement(cell, q('v')).text = str(value)
            else:
                cell.set('t', 'inlineStr')
                text = ET.SubElement(ET.SubElement(cell, q('is')), q('t'))
                text.set('{http://www.w3.org/XML/1998/namespace}space', 'preserve')
                text.text = str(value)

        row = row_at(2, 1); set_cell(row, 'A', data['issuer']+'对账单'); sheet.append(row)
        row = row_at(5, 2); set_cell(row, 'A', '致：'+data['company']); sheet.append(row)
        row = row_at(6, 3); set_cell(row, 'A', f"结算期间：{data['month']}-01 至 {data['end']}"); set_cell(row, 'D', '单位：人民币元'); sheet.append(row)
        sheet.append(row_at(7, 4))
        sheet.append(row_at(8, 5))
        for index, item in enumerate(data['details'], 6):
            row = row_at(9, index)
            values = [item['periodLabel'], item['product'], item['quantity'] if item['quantity'] is not None else '—',
                      Decimal(item['price']) if item['price'] is not None else '—', Decimal(item['total'])]
            for col, value in zip('ABCDE', values):
                set_cell(row, col, value, f'ROUND(C{index}*D{index},2)' if col=='E' and item['price'] is not None else None)
            row.set('ht', '32' if '\n' in item['periodLabel'] or len(item['product'])>25 else '24')
            row.set('customHeight', '1')
            sheet.append(row)
        total_row = 6 + len(data['details'])
        row = row_at(16, total_row)
        set_cell(row, 'C', data['quantityTotal'], f'SUM(C6:C{total_row-1})')
        set_cell(row, 'E', Decimal(data['total']), f'SUM(E6:E{total_row-1})')
        sheet.append(row)
        for source_row, offset in [(18, 2), (20, 4), (21, 5), (22, 6)]:
            sheet.append(row_at(source_row, total_row+offset))
        last_row = total_row+6
        dimension = root.find(q('dimension'))
        if dimension is None:
            dimension = ET.Element(q('dimension'))
            props = root.find(q('sheetPr'))
            root.insert(1 if props is not None else 0, dimension)
        dimension.set('ref', f'A1:E{last_row}')
        view = root.find(q('sheetViews')).find(q('sheetView'))
        view.set('zoomScale', '100'); view.set('zoomScaleNormal', '100')
        merges = root.find(q('mergeCells')); merges.clear()
        refs = ['A1:E1', 'A2:E2', 'A3:C3', 'D3:E3', f'A{total_row}:B{total_row}', f'A{total_row+2}:E{total_row+2}']
        for offset in (4, 5, 6):
            refs += [f'A{total_row+offset}:B{total_row+offset}', f'C{total_row+offset}:E{total_row+offset}']
        for ref in refs:
            ET.SubElement(merges, q('mergeCell'), {'ref': ref})
        merges.set('count', str(len(refs)))
        result = io.BytesIO()
        with zipfile.ZipFile(result, 'w', zipfile.ZIP_DEFLATED) as output:
            for entry in source.infolist():
                content = source.read(entry.filename)
                if entry.filename == 'xl/worksheets/sheet1.xml':
                    content = ET.tostring(root, encoding='utf-8', xml_declaration=True)
                elif entry.filename == 'xl/workbook.xml':
                    workbook = ET.fromstring(content)
                    for name in workbook.findall('.//'+q('definedName')):
                        if name.get('name') == '_xlnm.Print_Area':
                            title = workbook.find(q('sheets'))[0].get('name').replace("'", "''")
                            name.text = f"'{title}'!$A$1:$E${last_row}"
                    content = ET.tostring(workbook, encoding='utf-8', xml_declaration=True)
                output.writestr(entry, content)
        return result.getvalue()
