from __future__ import annotations

import calendar
import hashlib
import json
import os
import re
import threading
import uuid
import settlement
import account_store
from account_http import AccountAccess, PUBLIC_WRITES
import configuration
import profile_settings
import upload_progress
from web_next import serve_next, embed_module_html
import rights_profit
import rights_penalties
from voucher_recognition import recognize_voucher
from collections import Counter, defaultdict
from datetime import date, datetime, timedelta
from http.server import BaseHTTPRequestHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, unquote, urlencode, urlparse
from zoneinfo import ZoneInfo

from analytics import ROW_COUNT_METRIC, TOPUP_BUSINESS_TYPES, business_report, infer_business_mapping, infer_schema, parse_date, parse_number, read_table
from channel_filter import FILTERED_TYPES, MIXED_TOPUP_TYPE, WHITELIST_PATH, filter_channels
from refund_sync import PRODUCT_NAMES, build_cohort_overview, build_refund_summary, phone_key
from storage import delete_dataset, find_dataset_by_hash, get_dataset, get_dataset_revision, init_storage, list_datasets, list_history, save_dataset, update_dataset_hashes
from storage import delete_datasets, list_deletion_backups, restore_deletion_backup
from storage import list_refund_reviews, save_refund_review
from business_rules import load_rules
from web_security import page_csp
from xlsx_export import build_manager_monthly_xlsx, build_micro_topup_monthly_xlsx


from app_paths import resource_root, web_root, source_revision
RUNTIME_SOURCE_REVISION = source_revision()
ROOT = resource_root()
WEB_ROOT = web_root()
MAX_UPLOAD_BYTES = 100 * 1024 * 1024
DASHBOARD_TYPES = ("rights_product", "micro_topup", "qinghai_topup", "manager_topup")
UPLOAD_BUSINESS_TYPES = {
    "rights_product", "rights_retention", "rights_refund",
    "micro_topup", "qinghai_topup", "manager_topup", MIXED_TOPUP_TYPE,
}
UPLOAD_SLOT = threading.BoundedSemaphore(1)



from dashboards import (
    MAPPING_VERSION,
    _aggregate_standardized_rows,
    _build_rights_retention,
    _cached_business_analysis,
    _cached_latest_dashboard,
    _combine_business_datasets,
    _dataset_response,
    _detect_upload_business_type,
    _distributor_period_tables,
    _embedded_rights_retention,
    _entity_tables,
    _filename_business_type,
    _fixed_dashboard,
    _latest_dashboard,
    _manual_entry_record,
    _monthly_dataset_groups,
    _monthly_distributor_faces,
    _records_content_hash,
    _split_qinghai_changchuan,
    _standardize_analysis_rows,
    _standardize_business_rows,
    _statistics_records,
    _topup_distribution,
)


class DashboardHandler(AccountAccess, BaseHTTPRequestHandler):
    server_version = "GrowthDashboard/1.0"

    def setup(self):
        super().setup()
        self.connection.settimeout(60)

    def _trusted_request(self, write=False):
        host = self.headers.get("Host", "")
        port = self.server.server_port
        allowed = {f"127.0.0.1:{port}", f"localhost:{port}", f"[::1]:{port}"}
        address = self.server.server_address[0]
        if address not in {"0.0.0.0", "::"}:
            allowed.add(f"{address}:{port}")
        origin = self.headers.get("Origin")
        valid = host in allowed and (origin is None or origin == "http://" + host)
        if write:
            valid = valid and self.headers.get("X-Dashboard-Request") == "1"
        if not valid:
            self.close_connection = True
            self._error(403, "请求来源无效，请刷新本地平台页面后重试")
        return valid

    def log_message(self, format: str, *args) -> None:
        print(f"[{self.log_date_time_string()}] {format % args}")

    def _send(self, status: int, payload: bytes, content_type: str, headers: dict[str, str] | None = None) -> None:
        if content_type.startswith("text/html") and status == 200 and not (headers or {}).get("Content-Security-Policy"):
            payload = embed_module_html(payload, self.path)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(payload)))
        self.send_header("X-Content-Type-Options", "nosniff")
        self.send_header("Referrer-Policy", "no-referrer")
        self.send_header("Cache-Control", "no-store, no-cache, must-revalidate, max-age=0")
        if content_type.startswith('text/html') and 'Content-Security-Policy' not in (headers or {}):
            csp = page_csp(payload)
            self.send_header('Content-Security-Policy', csp)
        for name, value in (headers or {}).items():
            self.send_header(name, value)
        self.end_headers()
        self.wfile.write(payload)

    def _json(self, status: int, value: dict) -> None:
        self._send(status, json.dumps(value, ensure_ascii=False).encode("utf-8"), "application/json; charset=utf-8")

    def _error(self, status: int, message: str) -> None:
        if self.path == "/api/upload":
            upload_progress.update(self.headers.get("X-Upload-Id"), "error")
        self._json(status, {"error": message})

    def do_GET(self) -> None:
        if not self._trusted_request():
            return
        try:
            parsed = urlparse(self.path)
            if parsed.path == '/api/auth/status':
                self._auth_status()
                return
            if parsed.path == '/api/health':
                self._json(200, {"ok": True, "storage": "sqlite", "sectionPermissions": True, "sourceRevision": RUNTIME_SOURCE_REVISION})
                return
            embedded_root = parsed.path in {'/', '/index.html'} and parse_qs(parsed.query).get('next') == ['1']
            if embedded_root and not self._authorize('GET', '/rights-workspace'):
                return
            if serve_next(self, parsed.path):
                return
            if parsed.path == '/favicon.ico':
                self._send(302, b'', 'text/plain', {'Location': '/next/platform-icon.svg'})
                return
            assets = {
                '/icons.svg': 'image/svg+xml; charset=utf-8',
                '/theme.css': 'text/css; charset=utf-8',
                '/ui-tokens.css': 'text/css; charset=utf-8',
                '/finance-center.css': 'text/css; charset=utf-8',
                '/finance-center.js': 'text/javascript; charset=utf-8',
                '/settlement.css': 'text/css; charset=utf-8',
                '/dashboard.js': 'text/javascript; charset=utf-8',
                '/dashboard.css': 'text/css; charset=utf-8',
                '/settlement-hooks.js': 'text/javascript; charset=utf-8',
                '/settlement-core.js': 'text/javascript; charset=utf-8',
                '/settlement-start.js': 'text/javascript; charset=utf-8',
                '/settlement-views.js': 'text/javascript; charset=utf-8',
                '/download.js': 'text/javascript; charset=utf-8',
                '/configuration.js': 'text/javascript; charset=utf-8',
                '/configuration.css': 'text/css; charset=utf-8',
                '/workspace.js': 'text/javascript; charset=utf-8',
                '/workspace.css': 'text/css; charset=utf-8',
                '/penalties.js': 'text/javascript; charset=utf-8',
                '/settlement-penalty-hooks.js': 'text/javascript; charset=utf-8',
                '/settlement-preview.js': 'text/javascript; charset=utf-8',
            }
            if parsed.path in assets:
                self._send(200, (WEB_ROOT / parsed.path[1:]).read_bytes(), assets[parsed.path])
                return
            if not self._authorize('GET', parsed.path):
                return
            if parsed.path == '/api/auth/accounts':
                self._json(200, {'accounts': account_store.list_accounts()})
                return
            if parsed.path == '/configuration':
                self._send(200, (WEB_ROOT / 'configuration.html').read_bytes(), 'text/html; charset=utf-8')
                return
            if parsed.path == '/api/ui-info':
                from owner_assignments import options as owner_options
                self._json(200, {'preview': False, 'migratedRoutes': ['home', 'qinghai', 'micro', 'manager', 'rights', 'configuration', 'upload', 'history', 'business'], 'businessTypes': list(DASHBOARD_TYPES), 'ownerOptions': owner_options()})
                return
            if parsed.path == '/api/profile':
                self._json(200, profile_settings.view())
                return
            if parsed.path == '/api/rights-profit':
                self._json(200, rights_profit.view(parse_qs(parsed.query).get('year', [''])[0]))
                return
            if parsed.path == '/api/configuration':
                self._json(200, configuration.view(parse_qs(parsed.query).get('month', [None])[0]))
                return
            if parsed.path == '/finance-center':
                query = parse_qs(parsed.query)
                if query.get('next') == ['1']:
                    self._send(200, (WEB_ROOT / 'finance-center.html').read_bytes(), 'text/html; charset=utf-8')
                else:
                    search = urlencode({key: query[key][0] for key in ('month', 'tab') if key in query})
                    location = '/next/#/finance' + ('?' + search if search else '')
                    self._send(302, b'', 'text/plain', {'Location': location})
                return
            if parsed.path.startswith('/api/finance/'):
                import finance_center
                q = parse_qs(parsed.query)
                if parsed.path == '/api/finance/overview':
                    self._json(200, finance_center.overview())
                elif parsed.path == '/api/finance/history':
                    self._json(200, finance_center.history(q.get('month',[''])[0]))
                elif parsed.path == '/api/finance/version':
                    self._json(200, finance_center.version(q.get('month',[''])[0], q.get('version',[''])[0]))
                else:
                    self._error(404, '未找到财务接口')
                return
            if parsed.path == '/settlement':
                self._send(200, (WEB_ROOT / 'settlement.html').read_bytes(), 'text/html; charset=utf-8')
                return
            if parsed.path == '/settlement-enhancements.js':
                self._send(200, (WEB_ROOT / 'settlement-enhancements.js').read_bytes(), 'application/javascript; charset=utf-8')
                return
            if parsed.path == '/settlement-layout.js':
                self._send(200, (WEB_ROOT / 'settlement-layout.js').read_bytes(), 'application/javascript; charset=utf-8')
                return
            if parsed.path == '/settlement-statements':
                self._send(200, (WEB_ROOT / 'settlement-statements.html').read_bytes(), 'text/html; charset=utf-8')
                return
            if parsed.path == '/settlement-preview':
                self._send(200, (WEB_ROOT / 'settlement-preview.html').read_bytes(), 'text/html; charset=utf-8')
                return
            if parsed.path == '/api/settlement/statements':
                selected = settlement.valid_month(parse_qs(parsed.query).get('month', [date.today().strftime('%Y-%m')])[0])
                dashboard = _cached_latest_dashboard('rights_product', int(selected[:4])) or {}
                base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
                self._json(200, settlement.statement_list(base))
                return
            if parsed.path == '/api/settlement/statement-export':
                from statement_export import build_statement_xlsx, prepare_statement, statement_filename
                query = parse_qs(parsed.query)
                try:
                    month = settlement.valid_month(query.get('month',[''])[0])
                    dashboard = _cached_latest_dashboard('rights_product', int(month[:4])) or {}
                    base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
                    data = settlement.statement_data(month, query.get('channel',[''])[0], base)
                    if query.get('preview') == ['1']:
                        self._json(200, prepare_statement(data))
                        return
                    content = build_statement_xlsx(data)
                except ValueError as exc:
                    self._error(400, str(exc))
                    return
                self._send(200, content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                           {'Content-Disposition': "attachment; filename=statement.xlsx; filename*=UTF-8''"+quote(statement_filename(month, query.get('channel',[''])[0]), safe='')})
                return
            if parsed.path == '/api/settlement/upstream-statement':
                query = parse_qs(parsed.query)
                try:
                    month = settlement.valid_month(query.get('month',[''])[0])
                    dashboard = _cached_latest_dashboard('rights_product', int(month[:4])) or {}
                    base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
                    data = settlement.upstream_statement_data(month, base)
                except ValueError as exc:
                    self._error(400, str(exc))
                    return
                self._json(200, data)
                return
            if parsed.path == '/api/settlement/upstream-statement-export':
                from statement_export import build_upstream_statement_xlsx, upstream_statement_filename
                query = parse_qs(parsed.query)
                try:
                    month = settlement.valid_month(query.get('month',[''])[0])
                    dashboard = _cached_latest_dashboard('rights_product', int(month[:4])) or {}
                    base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
                    data = settlement.upstream_statement_data(month, base)
                    content = build_upstream_statement_xlsx(data)
                except ValueError as exc:
                    self._error(400, str(exc))
                    return
                self._send(200, content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                           {'Content-Disposition': "attachment; filename=upstream_statement.xlsx; filename*=UTF-8''"+quote(upstream_statement_filename(month), safe='')})
                return
            if parsed.path == '/settlement-prices':
                self._send(200, (WEB_ROOT / 'settlement-prices.html').read_bytes(), 'text/html; charset=utf-8')
                return
            if parsed.path == '/settlement-penalties':
                self._send(200, (WEB_ROOT / 'settlement-penalties.html').read_bytes(), 'text/html; charset=utf-8')
                return
            if parsed.path == '/api/settlement/prices':
                year = int(parse_qs(parsed.query).get('year', [str(date.today().year)])[0])
                dashboard = _cached_latest_dashboard('rights_product', year) or {}
                pairs = sorted({(r['distributor'], r['product']) for r in dashboard.get('rightsDailyFilterRows', []) if r['distributor'] != '其他'})
                self._json(200, {'prices': settlement.list_prices(), 'deletedPrices': settlement.deleted_prices(), 'pairs': pairs})
                return
            if parsed.path == '/api/settlement/penalties':
                records = rights_penalties.list_records()
                year = int(parse_qs(parsed.query).get('year', [str(date.today().year)])[0])
                dashboard = _cached_latest_dashboard('rights_product', year) or {}
                rows = dashboard.get('rightsDailyFilterRows', [])
                self._json(200, {'records': records, 'products': sorted(set(PRODUCT_NAMES.values()) | {r['product'] for r in records} | {r['product'] for r in rows} | {r['product'] for r in settlement.list_prices()}),
                                 'channels': sorted({r['distributor'] for r in rows if r['distributor'] != '其他'} | {r['channel'] for r in settlement.list_prices()})})
                return
            if parsed.path == '/api/settlement':
                month = settlement.valid_month(parse_qs(parsed.query).get('month', [''])[0])
                result = settlement.load_ledger(month)
                result['upstreamPrices'] = load_rules(month+'-01')['upstreamPrices']
                dashboard = _cached_latest_dashboard('rights_product', int(month[:4])) or {}
                result['base'] = [r for r in dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', [])) if r['period'].startswith(month)]
                from rights_retention import rights_billing_counts
                cohorts = list(dashboard.get('retention', {}).get('rows', []))
                previous_year = str(int(month[:4]) - 1)
                if previous_year in dashboard.get('availableYears', []):
                    previous = _cached_latest_dashboard('rights_product', int(previous_year)) or {}
                    cohorts.extend(previous.get('retention', {}).get('rows', []))
                result['billingCounts'] = rights_billing_counts(cohorts, month)
                before_costs = len(result['data'].get('costs') or [])
                settlement.generate_costs(month, result['data'], result['base'], parse_qs(parsed.query).get('reprice') == ['1'])
                result['autoCostsAdded'] = max(0, len(result['data'].get('costs') or []) - before_costs)
                current_penalties = [r for r in rights_penalties.list_records(month) if not r['deleted']]
                if not result['version'] or parse_qs(parsed.query).get('syncPenalties') == ['1']:
                    result['data']['penalties'] = current_penalties
                result['hasPenaltyChanges'] = sorted((r['id'], r['version']) for r in current_penalties) != sorted((r['id'], r['version']) for r in result['data'].get('penalties', []))
                rights_penalties.apply_snapshot(result['data'], month)
                result['products'] = sorted({r['entity'] for r in dashboard.get('entityMonthlyRows', [])})
                result['vouchers'] = settlement.list_vouchers()
                self._json(200, result)
                return
            if parsed.path == '/api/settlement/payouts':
                self._json(200, settlement.payout_overview())
                return
            if parsed.path == '/api/settlement/preview':
                self._json(200, settlement.preview())
                return
            if parsed.path == '/api/settlement/voucher':
                voucher = settlement.get_voucher(parse_qs(parsed.query).get('id', [''])[0])
                if not voucher:
                    self._error(404, '找不到凭证')
                    return
                self._send(200, voucher['content'], voucher['mime'], {
                    'Content-Disposition': "inline; filename*=UTF-8''" + quote(voucher['name']),
                    'Content-Security-Policy': "sandbox; default-src 'none'; style-src 'unsafe-inline'",
                })
                return
            if parsed.path == "/rights-workspace":
                if parse_qs(parsed.query).get("next") != ["1"]:
                    self._send(302, b"", "text/plain", {"Location": "/next/#/rights"})
                    return
                self._send(200, (WEB_ROOT / "rights-workspace.html").read_bytes(), "text/html; charset=utf-8")
                return
            if parsed.path == "/api/datasets":
                self._json(200, {"datasets": list_datasets()})
                return
            if parsed.path == "/api/monthly-datasets":
                self._json(200, {"groups": _monthly_dataset_groups(), "archiveAfterDays": 90})
                return
            if parsed.path == "/api/dataset":
                dataset_id = parse_qs(parsed.query).get("id", [""])[0]
                dataset = get_dataset(dataset_id)
                if dataset is None:
                    self._error(404, "找不到已保存的数据")
                    return
                self._json(200, _dataset_response(dataset_id, dataset))
                return
            if parsed.path == "/api/history":
                self._json(200, {"history": list_history()})
                return
            if parsed.path == "/api/deletion-backups":
                self._json(200, {"backups": list_deletion_backups()})
                return
            if parsed.path == "/api/upload-progress":
                token = parse_qs(parsed.query).get("id", [""])[0]
                self._json(200, upload_progress.status(token))
                return
            if parsed.path == "/api/fixed-dashboards":
                query = parse_qs(parsed.query)
                year_text = query.get("year", [""])[0]
                target_year = int(year_text) if year_text.isdigit() and len(year_text) == 4 else None
                month_text = query.get("month", [""])[0]
                if month_text:
                    settlement.valid_month(month_text)
                    if target_year and month_text[:4] != str(target_year):
                        raise ValueError("月份与看板年度不一致")
                    target_year = int(month_text[:4])
                business_type = query.get("businessType", [""])[0]
                if business_type and business_type not in DASHBOARD_TYPES:
                    self._error(400, "未知业务分类")
                    return
                dashboards = {}
                for kind in ((business_type,) if business_type else DASHBOARD_TYPES):
                    if account_store.BUSINESS_SECTIONS[kind] not in self.account['sections']:
                        continue
                    owner = query.get('owner', [''])[0]
                    dashboard = (_cached_latest_dashboard(kind, target_year, month_text or None, owner)
                                 if owner else _cached_latest_dashboard(kind, target_year, month_text) if month_text else _cached_latest_dashboard(kind, target_year))
                    if dashboard is not None:
                        dashboards[kind] = dashboard
                self._json(200, {"dashboards": {kind: _browser_dashboard(value) for kind, value in dashboards.items()}})
                return
            if parsed.path == '/api/calculation-details':
                import calculation_trace
                query = parse_qs(parsed.query)
                year_text = query.get('year',[''])[0]
                if year_text and (not year_text.isdigit() or len(year_text) != 4):
                    raise ValueError('年度无效')
                search = query.get('search',[''])[0]
                if len(search) > 200: raise ValueError('搜索内容过长')
                self._json(200,calculation_trace.details(query.get('businessType',[''])[0],int(year_text) if year_text else None,
                    query.get('month',[''])[0],search,int(query.get('page',['1'])[0]),int(query.get('pageSize',['20'])[0]),owner=query.get('owner',[''])[0]))
                return
            if parsed.path == "/api/business-analysis":
                business_type = parse_qs(parsed.query).get("businessType", [""])[0]
                if business_type and business_type not in DASHBOARD_TYPES:
                    self._error(400, "未知业务分类")
                    return
                dashboards = {}
                for kind in ((business_type,) if business_type else DASHBOARD_TYPES):
                    if account_store.BUSINESS_SECTIONS[kind] not in self.account['sections']:
                        continue
                    dashboard = _cached_business_analysis(kind)
                    if dashboard is not None:
                        dashboards[kind] = dashboard
                self._json(200, {"dashboards": {kind: _browser_dashboard(value) for kind, value in dashboards.items()}})
                return
            if parsed.path == "/api/export-summary":
                query = parse_qs(parsed.query)
                business_type = query.get("businessType", [""])[0]
                year_text = query.get("year", [""])[0]
                if business_type not in {"micro_topup", "qinghai_topup", "manager_topup"}:
                    self._error(400, "当前业务暂不支持月度 Excel 摘要")
                    return
                target_year = int(year_text) if year_text.isdigit() and len(year_text) == 4 else None
                selected_month = query.get("month", [""])[0]
                if selected_month:
                    settlement.valid_month(selected_month)
                    if target_year and selected_month[:4] != str(target_year):
                        raise ValueError("月份与导出年度不一致")
                    target_year = int(selected_month[:4])
                owner = query.get('owner', [''])[0]
                dashboard = (_cached_latest_dashboard(business_type, target_year, None, owner)
                             if owner else _cached_latest_dashboard(business_type, target_year))
                if selected_month and dashboard:
                    if selected_month not in dashboard.get("availableMonths", []):
                        raise ValueError("所选月份没有可导出的业务数据")
                    dashboard = {**dashboard, "exportMonth": selected_month,
                        "distributorMonthlyRows": [r for r in dashboard.get("distributorMonthlyRows", []) if r["period"] == selected_month],
                        "entityMonthlyRows": [r for r in dashboard.get("entityMonthlyRows", []) if r["period"] == selected_month]}
                if dashboard is None:
                    self._error(404, "当前业务尚未导入数据")
                    return
                workbook = (build_micro_topup_monthly_xlsx(dashboard)
                            if business_type in {"micro_topup", "qinghai_topup"}
                            else build_manager_monthly_xlsx(dashboard))
                export_year = str(dashboard.get("displayYear") or "")
                self._send(200, workbook,
                           "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                           {"Content-Disposition": f'attachment; filename="{business_type}_{export_year}.xlsx"'})
                return
            self._error(404, "页面不存在")
        except ValueError as exc:
            self._error(400, str(exc))
        except Exception as exc:
            self._error(500, str(exc))

    def do_DELETE(self) -> None:
        if not self._trusted_request(write=True):
            return
        try:
            parsed = urlparse(self.path)
            if not self._authorize("DELETE", parsed.path):
                return
            if parsed.path != "/api/dataset":
                self._error(404, "页面不存在")
                return
            dataset_id = parse_qs(parsed.query).get("id", [""])[0]
            if not dataset_id:
                self._error(400, "缺少要删除的数据编号")
                return
            existing = get_dataset(dataset_id)
            if existing is None:
                self._error(404, "找不到要删除的数据，可能已被删除")
                return
            result = delete_datasets([dataset_id])
            self._json(200, {"deleted": {"datasetId": dataset_id}, **result})
        except Exception as exc:
            self._error(500, str(exc))

    def do_POST(self) -> None:
        if not self._trusted_request(write=True):
            return
        if self.path not in PUBLIC_WRITES and not self._authorize("POST", self.path):
            return
        uploading = self.path == "/api/upload"
        if uploading and not UPLOAD_SLOT.acquire(blocking=False):
            self.close_connection = True
            self._error(429, "已有文件正在导入，请完成后再上传")
            return
        try:
            self._handle_post()
        finally:
            if uploading:
                UPLOAD_SLOT.release()

    def _handle_post(self) -> None:
        try:
            content_length = int(self.headers.get("Content-Length", "0"))
            if content_length <= 0:
                self._error(400, "请求内容为空")
                return
            limit = (20 * 1024 * 1024 if self.path == '/api/settlement/voucher' else
                     MAX_UPLOAD_BYTES if self.path == "/api/upload" else
                     4096 if self.path.startswith("/api/auth/") else 1024 * 1024)
            if content_length > limit:
                self.close_connection = True
                self._error(413, '凭证超过20MB限制' if self.path == '/api/settlement/voucher' else
                            "文件超过 100MB 限制" if self.path == "/api/upload" else "请求内容超过 1MB 限制")
                return
            payload = self.rfile.read(content_length)
            if self.path == '/api/refund-review':
                request = json.loads(payload)
                self._json(200, save_refund_review(request.get('auditKey'), request.get('resolved'), request.get('note')))
                return
            if len(payload) != content_length:
                raise ValueError("上传中断，文件未接收完整，请重试")
            if self.path.startswith('/api/auth/'):
                self._handle_auth_post(self.path, payload)
                return
            if self.path == '/api/profile':
                self._json(200, profile_settings.save(json.loads(payload)))
                return
            if self.path == '/api/rights-profit':
                self._json(200, rights_profit.save(json.loads(payload)))
                return
            if self.path == '/api/configuration':
                self._json(200, configuration.save(json.loads(payload)))
                threading.Thread(target=dashboards.prewarm, kwargs={'reason': '配置保存'}, daemon=True).start()
                return
            if self.path == '/api/settlement/channel-company':
                self._json(200, settlement.save_channel_company(json.loads(payload)))
                return
            if self.path == '/api/settlement/prices':
                self._json(200, settlement.save_price(json.loads(payload)))
                return
            if self.path == '/api/settlement/prices/delete':
                self._json(200, settlement.delete_price(json.loads(payload)))
                return
            if self.path == '/api/settlement/prices/restore':
                self._json(200, settlement.restore_price(json.loads(payload)))
                return
            if self.path == '/api/settlement/penalties':
                self._json(200, rights_penalties.save(json.loads(payload)))
                return
            if self.path == '/api/settlement':
                self._json(200, settlement.save_ledger(json.loads(payload)))
                return
            if self.path == '/api/settlement/payouts':
                self._json(200, settlement.save_payout(json.loads(payload)))
                return
            if self.path == '/api/settlement/recognize':
                voucher = settlement.get_voucher(json.loads(payload).get('id', ''))
                if not voucher:
                    raise ValueError('凭证不存在')
                self._json(200, recognize_voucher(voucher))
                return
            if self.path == '/api/settlement/voucher':
                self._json(200, settlement.save_voucher(unquote(self.headers.get('X-Filename', '凭证')), payload))
                return
            if self.path == "/api/datasets/delete":
                request = json.loads(payload)
                ids = request.get("datasetIds")
                if not isinstance(ids, list):
                    raise ValueError("缺少文件列表")
                self._json(200, delete_datasets(ids))
                return
            if self.path == "/api/deletion-backups/restore":
                request = json.loads(payload)
                restore_deletion_backup(request.get("backupId", ""))
                self._json(200, {"restored": True})
                return
            if self.path == "/api/manual-entry":
                request = json.loads(payload.decode("utf-8"))
                business_type, record = _manual_entry_record(request)
                labels = {
                    "rights_product": "权益产品",
                    "rights_retention": "权益产品留存",
                    "micro_topup": "小额话费",
                    "qinghai_topup": "青海话费",
                    "manager_topup": "客户经理话费",
                }
                dataset_id = uuid.uuid4().hex
                filename = f"手动录入-{labels[business_type]}-{datetime.now().strftime('%Y%m%d-%H%M%S')}.json"
                records = [record]
                schema = infer_schema(records)
                schema.update({"businessType": business_type, "entryMode": "manual"})
                mapping = infer_business_mapping(records, business_type)
                if mapping is None:
                    raise ValueError("手动录入字段不完整，请检查后重试")
                schema["mapping"] = mapping
                schema["mappingVersion"] = MAPPING_VERSION
                dataset = {"fileName": filename, "records": records, "schema": schema}
                upload_progress.update(self.headers.get("X-Upload-Id"), "saving")
                save_dataset(dataset_id, filename, records, schema)
                response = _dataset_response(dataset_id, dataset)
                upload_progress.update(self.headers.get("X-Upload-Id"), "done")
                self._json(200, response)
                threading.Thread(target=dashboards.prewarm,
                                 kwargs={'business_types': _prewarm_targets(response.get('businessType')),
                                         'reason': '上传完成'}, daemon=True).start()
                return
            if self.path == "/api/upload":
                filename = unquote(self.headers.get("X-Filename", "upload.csv"))
                content_hash = hashlib.sha256(payload).hexdigest()
                duplicate = find_dataset_by_hash(content_hash=content_hash)
                if duplicate:
                    self._json(409, {"error": "文件已存在，请勿重复上传：" + duplicate["fileName"], "duplicate": duplicate})
                    return
                upload_progress.update(self.headers.get("X-Upload-Id"), "reading")
                records = read_table(payload, filename)
                upload_progress.update(self.headers.get("X-Upload-Id"), "checking")
                record_hash = _records_content_hash(records)
                duplicate = find_dataset_by_hash(record_hash=record_hash)
                if duplicate:
                    self._json(409, {"error": "数据内容已存在，请勿重复上传：" + duplicate["fileName"], "duplicate": duplicate})
                    return
                for item in (item for item in list_datasets(limit=None) if not item.get("recordHash")):
                    stored = get_dataset(item["datasetId"])
                    existing_hash = _records_content_hash(stored.get("records", [])) if stored else ""
                    if existing_hash == record_hash:
                        self._json(409, {"error": "数据内容已存在，请勿重复上传：" + item["fileName"], "duplicate": item})
                        return
                    if existing_hash:
                        try:
                            update_dataset_hashes(item["datasetId"], record_hash=existing_hash)
                        except ValueError:
                            pass
                requested_type = self.headers.get("X-Business-Type", "auto").strip() or "auto"
                if requested_type == "auto":
                    business_type, mapping = _detect_upload_business_type(records, filename)
                    classification_mode = "auto"
                else:
                    if requested_type not in UPLOAD_BUSINESS_TYPES:
                        raise ValueError("未知的导入业务分类")
                    business_type = requested_type
                    preferred = "micro_topup" if business_type == MIXED_TOPUP_TYPE else business_type
                    mapping = infer_business_mapping(records, preferred)
                    if mapping is None:
                        raise ValueError("所选业务分类与数据表头不匹配，请检查分类或表头")
                    classification_mode = "manual"
                dataset_id = uuid.uuid4().hex
                schema = infer_schema(records)
                if business_type == "rights_product" and not mapping["fields"].get("distributor"):
                    raise ValueError("权益产品数据缺少分销商字段，无法生成分销商办理统计")
                schema["businessType"] = business_type
                schema["classificationMode"] = classification_mode
                if business_type in {'rights_product', 'rights_retention'} and self.headers.get('X-Retention-Month'):
                    schema['retentionMonth'] = settlement.valid_month(self.headers['X-Retention-Month'])
                import_mode = self.headers.get('X-Rights-Import-Mode', 'normal')
                if import_mode not in {'normal', 'supplement_other'}:
                    raise ValueError('未知的权益导入方式')
                if import_mode == 'supplement_other':
                    from dashboards import validate_rights_supplement
                    validate_rights_supplement(records, mapping)
                    schema['rightsImportMode'] = import_mode
                schema["mapping"] = mapping
                schema["mappingVersion"] = MAPPING_VERSION
                if business_type == "rights_refund":
                    schema["sourceProvince"] = "山西"
                    schema["productAliases"] = PRODUCT_NAMES
                suffix = Path(filename).suffix.lower() or ".data"
                schema["contentHash"] = content_hash
                schema["recordHash"] = record_hash
                schema["fileSize"] = len(payload)
                schema["storageName"] = f"{business_type}_{datetime.now().strftime('%Y%m%d%H%M%S')}_{uuid.uuid4().hex[:8]}{suffix}"
                dataset = {"fileName": filename, "records": records, "schema": schema}
                if business_type == 'rights_product':
                    observations = _embedded_rights_retention(dataset, mapping, strict=False)
                    if observations:
                        schema['retentionImportIssues'] = observations['schema']['retentionImportIssues']
                save_dataset(dataset_id, filename, records, schema)
                from dashboards import preprocess_upload
                try:
                    preparation = preprocess_upload(get_dataset(dataset_id))
                except Exception as exc:
                    preparation = {'status':'pending','message':'原始文件已保存，标准化缓存将在读取统计时重新生成'}
                self._json(200, {**_dataset_response(dataset_id, dataset), 'calculationPreparation':preparation})
                return
            self._error(404, "接口不存在")
        except (ValueError, json.JSONDecodeError) as exc:
            self._error(400, str(exc))
        except Exception as exc:
            self._error(500, str(exc))


def _prewarm_targets(business_type):
    """上传后只预热会被这次数据影响的看板。"""
    kind = str(business_type or '')
    if kind.startswith('rights'):
        return ('rights_product',)
    if kind in {'micro_topup', 'qinghai_topup', 'manager_topup'}:
        return (kind,)
    return dashboards.PREWARM_TYPES

def _browser_dashboard(dashboard):
    """浏览器只需要看板展示数据；rightsSettlementRows 达数 MB，仅服务端导出与利润页使用。"""
    if not isinstance(dashboard, dict) or 'rightsSettlementRows' not in dashboard:
        return dashboard
    return {key: value for key, value in dashboard.items() if key != 'rightsSettlementRows'}

