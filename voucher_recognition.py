"""On-device PDF text / image recognition. No document leaves this machine."""
import json
import re
import subprocess
import tempfile
from pathlib import Path


def parse_fields(raw):
    raw = raw.replace('￥', '¥').replace('，', ',')
    amount = None
    invoice_totals = re.findall(r'价税合计[^\n]{0,100}?¥\s*([\d,]+\.\d{2})(?!\d)', raw)
    if len(set(invoice_totals)) == 1:
        amount = invoice_totals[0].replace(',', '')
    for label in [r'价税合计[\s\S]{0,80}?小写', r'小写', r'交易金额|付款金额|转账金额|汇款金额|实付金额', r'金额']:
        if amount is not None:
            break
        candidates = re.findall(r'(?:' + label + r')[^\d\n¥]{0,16}\s*¥?\s*([\d,]+\.\d{2})(?!\d)', raw)
        values = sorted(set(v.replace(',', '') for v in candidates))
        if len(values) == 1:
            amount = values[0]
            break
    if amount is None:
        values = sorted(set(v.replace(',', '') for v in re.findall(r'¥\s*([\d,]+\.\d{2})(?!\d)', raw)))
        if len(values) == 1:
            amount = values[0]
    date_match = re.search(r'(?:开票日期|交易日期|交易时间|到账日期|付款日期|记账日期|日期)\s*[:：]?\s*(20\d{2})[年/.-](\d{1,2})[月/.-](\d{1,2})', raw)
    if not date_match:
        dates = list(re.finditer(r'(20\d{2})[年/.-](\d{1,2})[月/.-](\d{1,2})', raw))
        if len({d[0] for d in dates}) == 1:
            date_match = dates[0]
    event_date = '-'.join([date_match[1], date_match[2].zfill(2), date_match[3].zfill(2)]) if date_match else None
    number = re.search(r'(?:发票号码|交易流水号|银行流水号|流水号|交易序号)\s*[:：]?\s*([A-Za-z0-9-]{6,50})', raw)
    if not number and '发票号码' in raw:
        number = re.search(r'(?m)^\s*(\d{20})\s*$', raw)
    payee = re.search(r'(?:收款人名称|收款户名|收款方名称|收款人)\s*[:：]?\s*([^\n]{2,100})', raw)
    return {'amount': amount, 'date': event_date, 'number': number[1] if number else None,
            'payee': payee[1].strip() if payee else None,
            'text': raw[:16000], 'warning': '识别结果需核对；识别金额是整张凭证金额，跨产品或月份请分配后登记。'}


def recognize_voucher(voucher):
    suffix = {'application/pdf': '.pdf', 'image/png': '.png', 'image/jpeg': '.jpg'}[voucher['mime']]
    with tempfile.TemporaryDirectory(prefix='rights-ocr-') as folder:
        path = Path(folder) / ('voucher' + suffix)
        path.write_bytes(voucher['content'])
        try:
            from app_paths import resource_path
            native = resource_path('voucher_ocr')
            command = ([str(native), str(path)] if native.is_file() else
                       ['/usr/bin/swift', '-module-cache-path', '/private/tmp/rights-swift-cache',
                        str(resource_path('voucher_ocr.swift')), str(path)])
            result = subprocess.run(command, capture_output=True, timeout=60)
            if result.returncode:
                raise ValueError('本机文字识别未能读取此凭证，请手动填写金额')
            return parse_fields(json.loads(result.stdout).get('text', ''))
        except (OSError, subprocess.TimeoutExpired, json.JSONDecodeError):
            raise ValueError('本机文字识别暂不可用，请手动填写金额')
