"""HTTP 路由：结算/配置/财务/价格/扣罚/凭证 与 数据接口。

从 app.py 拆出。每个函数接收 handler 实例（提供 _json/_send/_error/_authorize），
处理成功返回 True，未命中返回 False。对 app 内常量与函数的访问统一通过 app. 前缀，
避免循环导入。
"""
from __future__ import annotations

import json
from urllib.parse import parse_qs, quote, unquote, urlencode

import app  # 延迟属性访问，避免循环导入；仅在函数调用时读取属性
from statement_export import build_statement_xlsx
from statement_export import build_upstream_statement_xlsx
import calculation_trace
import finance_center
from owner_assignments import options
from statement_export import prepare_statement
from rights_retention import rights_billing_counts
from statement_export import statement_filename
from statement_export import upstream_statement_filename


def handle_settlement_get(handler, parsed) -> bool:
    if parsed.path == '/configuration':
        handler._send(200, (app.WEB_ROOT / 'configuration.html').read_bytes(), 'text/html; charset=utf-8')
        return True
    if parsed.path == '/api/ui-info':
        from owner_assignments import options as owner_options
        handler._json(200, {'preview': False, 'migratedRoutes': ['home', 'qinghai', 'micro', 'manager', 'rights', 'configuration', 'upload', 'history', 'business'], 'businessTypes': list(app.DASHBOARD_TYPES), 'ownerOptions': owner_options()})
        return True
    if parsed.path == '/api/profile':
        handler._json(200, app.profile_settings.view())
        return True
    if parsed.path == '/api/rights-profit':
        handler._json(200, app.rights_profit.view(app.parse_qs(parsed.query).get('year', [''])[0]))
        return True
    if parsed.path == '/api/rights-forecast':
        handler._json(200, app.rights_forecast.view())
        return True
    if parsed.path == '/api/configuration':
        handler._json(200, app.configuration.view(app.parse_qs(parsed.query).get('month', [None])[0]))
        return True
    if parsed.path == '/finance-center':
        query = app.parse_qs(parsed.query)
        if query.get('next') == ['1']:
            handler._send(200, (app.WEB_ROOT / 'finance-center.html').read_bytes(), 'text/html; charset=utf-8')
        else:
            search = app.urlencode({key: query[key][0] for key in ('month', 'tab') if key in query})
            location = '/next/#/finance' + ('?' + search if search else '')
            handler._send(302, b'', 'text/plain', {'Location': location})
        return True
    if parsed.path.startswith('/api/finance/'):
        import finance_center
        q = app.parse_qs(parsed.query)
        if parsed.path == '/api/finance/overview':
            handler._json(200, finance_center.overview())
        elif parsed.path == '/api/finance/history':
            handler._json(200, finance_center.history(q.get('month',[''])[0]))
        elif parsed.path == '/api/finance/version':
            handler._json(200, finance_center.version(q.get('month',[''])[0], q.get('version',[''])[0]))
        else:
            handler._error(404, '未找到财务接口')
        return True
    if parsed.path == '/settlement':
        handler._send(200, (app.WEB_ROOT / 'settlement.html').read_bytes(), 'text/html; charset=utf-8')
        return True
    if parsed.path == '/settlement-enhancements.js':
        handler._send(200, (app.WEB_ROOT / 'settlement-enhancements.js').read_bytes(), 'application/javascript; charset=utf-8')
        return True
    if parsed.path == '/settlement-layout.js':
        handler._send(200, (app.WEB_ROOT / 'settlement-layout.js').read_bytes(), 'application/javascript; charset=utf-8')
        return True
    if parsed.path == '/settlement-statements':
        handler._send(200, (app.WEB_ROOT / 'settlement-statements.html').read_bytes(), 'text/html; charset=utf-8')
        return True
    if parsed.path == '/settlement-preview':
        handler._send(200, (app.WEB_ROOT / 'settlement-preview.html').read_bytes(), 'text/html; charset=utf-8')
        return True
    if parsed.path == '/api/settlement/statements':
        selected = app.settlement.valid_month(app.parse_qs(parsed.query).get('month', [app.date.today().strftime('%Y-%m')])[0])
        dashboard = app._cached_latest_dashboard('rights_product', int(selected[:4])) or {}
        base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
        handler._json(200, app.settlement.statement_list(base))
        return True
    if parsed.path == '/api/settlement/statement-export':
        from statement_export import build_statement_xlsx, prepare_statement, statement_filename
        query = app.parse_qs(parsed.query)
        try:
            month = app.settlement.valid_month(query.get('month',[''])[0])
            dashboard = app._cached_latest_dashboard('rights_product', int(month[:4])) or {}
            base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
            data = app.settlement.statement_data(month, query.get('channel',[''])[0], base)
            if query.get('preview') == ['1']:
                handler._json(200, prepare_statement(data))
                return True
            content = build_statement_xlsx(data)
        except ValueError as exc:
            handler._error(400, str(exc))
            return True
        handler._send(200, content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                   {'Content-Disposition': "attachment; filename=statement.xlsx; filename*=UTF-8''"+app.quote(statement_filename(month, query.get('channel',[''])[0]), safe='')})
        return True
    if parsed.path == '/api/settlement/upstream-statement':
        query = app.parse_qs(parsed.query)
        try:
            month = app.settlement.valid_month(query.get('month',[''])[0])
            dashboard = app._cached_latest_dashboard('rights_product', int(month[:4])) or {}
            base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
            data = app.settlement.upstream_statement_data(month, base)
        except ValueError as exc:
            handler._error(400, str(exc))
            return True
        handler._json(200, data)
        return True
    if parsed.path == '/api/settlement/upstream-statement-export':
        from statement_export import build_upstream_statement_xlsx, upstream_statement_filename
        query = app.parse_qs(parsed.query)
        try:
            month = app.settlement.valid_month(query.get('month',[''])[0])
            dashboard = app._cached_latest_dashboard('rights_product', int(month[:4])) or {}
            base = dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', []))
            data = app.settlement.upstream_statement_data(month, base)
            content = build_upstream_statement_xlsx(data)
        except ValueError as exc:
            handler._error(400, str(exc))
            return True
        handler._send(200, content, 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
                   {'Content-Disposition': "attachment; filename=upstream_statement.xlsx; filename*=UTF-8''"+app.quote(upstream_statement_filename(month), safe='')})
        return True
    if parsed.path == '/settlement-prices':
        handler._send(200, (app.WEB_ROOT / 'settlement-prices.html').read_bytes(), 'text/html; charset=utf-8')
        return True
    if parsed.path == '/settlement-penalties':
        handler._send(200, (app.WEB_ROOT / 'settlement-penalties.html').read_bytes(), 'text/html; charset=utf-8')
        return True
    if parsed.path == '/api/settlement/prices':
        year = int(app.parse_qs(parsed.query).get('year', [str(app.date.today().year)])[0])
        # pairs 需要重算当年看板（毫秒级缓存命中、冷缓存十几秒）；调用方不需要时用 pairs=0 跳过
        want_pairs = app.parse_qs(parsed.query).get('pairs', ['1'])[0] != '0'
        pairs = []
        if want_pairs:
            dashboard = app._cached_latest_dashboard('rights_product', year) or {}
            pairs = sorted({(r['distributor'], r['product']) for r in dashboard.get('rightsDailyFilterRows', []) if r['distributor'] != '其他'})
        handler._json(200, {'prices': app.settlement.list_prices(), 'deletedPrices': app.settlement.deleted_prices(), 'pairs': pairs})
        return True
    if parsed.path == '/api/settlement/penalties':
        records = app.rights_penalties.list_records()
        year = int(app.parse_qs(parsed.query).get('year', [str(app.date.today().year)])[0])
        # lists=0 时不重算看板，产品/渠道仅来自已有记录与价格表（毫秒级）
        want_lists = app.parse_qs(parsed.query).get('lists', ['1'])[0] != '0'
        dashboard = (app._cached_latest_dashboard('rights_product', year) or {}) if want_lists else {}
        rows = dashboard.get('rightsDailyFilterRows', [])
        handler._json(200, {'records': records, 'products': sorted(set(app.product_names().values()) | {r['product'] for r in records} | {r['product'] for r in rows} | {r['product'] for r in app.settlement.list_prices()}),
                         'channels': sorted({r['distributor'] for r in rows if r['distributor'] != '其他'} | {r['channel'] for r in app.settlement.list_prices()})})
        return True
    if parsed.path == '/api/settlement':
        month = app.settlement.valid_month(app.parse_qs(parsed.query).get('month', [''])[0])
        result = app.settlement.load_ledger(month)
        result['upstreamPrices'] = app.load_rules(month+'-01')['upstreamPrices']
        dashboard = app._cached_latest_dashboard('rights_product', int(month[:4])) or {}
        result['base'] = [r for r in dashboard.get('rightsSettlementRows', dashboard.get('rightsDailyFilterRows', [])) if r['period'].startswith(month)]
        from rights_retention import rights_billing_counts
        cohorts = list(dashboard.get('retention', {}).get('rows', []))
        previous_year = str(int(month[:4]) - 1)
        if previous_year in dashboard.get('availableYears', []):
            previous = app._cached_latest_dashboard('rights_product', int(previous_year)) or {}
            cohorts.extend(previous.get('retention', {}).get('rows', []))
        result['billingCounts'] = rights_billing_counts(cohorts, month)
        before_costs = len(result['data'].get('costs') or [])
        app.settlement.generate_costs(month, result['data'], result['base'], app.parse_qs(parsed.query).get('reprice') == ['1'])
        result['autoCostsAdded'] = max(0, len(result['data'].get('costs') or []) - before_costs)
        current_penalties = [r for r in app.rights_penalties.list_records(month) if not r['deleted']]
        if not result['version'] or app.parse_qs(parsed.query).get('syncPenalties') == ['1']:
            result['data']['penalties'] = current_penalties
        result['hasPenaltyChanges'] = sorted((r['id'], r['version']) for r in current_penalties) != sorted((r['id'], r['version']) for r in result['data'].get('penalties', []))
        app.rights_penalties.apply_snapshot(result['data'], month)
        result['products'] = sorted({r['entity'] for r in dashboard.get('entityMonthlyRows', [])})
        result['vouchers'] = app.settlement.list_vouchers()
        handler._json(200, result)
        return True
    if parsed.path == '/api/settlement/payouts':
        handler._json(200, app.settlement.payout_overview())
        return True
    if parsed.path == '/api/settlement/preview':
        handler._json(200, app.settlement.preview())
        return True
    if parsed.path == '/api/settlement/voucher':
        voucher = app.settlement.get_voucher(app.parse_qs(parsed.query).get('id', [''])[0])
        if not voucher:
            handler._error(404, '找不到凭证')
            return True
        handler._send(200, voucher['content'], voucher['mime'], {
            'Content-Disposition': "inline; filename*=UTF-8''" + app.quote(voucher['name']),
            'Content-Security-Policy': "sandbox; default-src 'none'; style-src 'unsafe-inline'",
        })
        return True
    return False


def handle_data_get(handler, parsed) -> bool:
    if parsed.path == "/rights-workspace":
        if app.parse_qs(parsed.query).get("next") != ["1"]:
            handler._send(302, b"", "text/plain", {"Location": "/next/#/rights"})
            return True
        handler._send(200, (app.WEB_ROOT / "rights-workspace.html").read_bytes(), "text/html; charset=utf-8")
        return True
    if parsed.path == "/api/datasets":
        handler._json(200, {"datasets": app.list_datasets()})
        return True
    if parsed.path == "/api/monthly-datasets":
        handler._json(200, {"groups": app._monthly_dataset_groups(), "archiveAfterDays": 90})
        return True
    if parsed.path == "/api/dataset":
        dataset_id = app.parse_qs(parsed.query).get("id", [""])[0]
        dataset = app.get_dataset(dataset_id)
        if dataset is None:
            handler._error(404, "找不到已保存的数据")
            return True
        handler._json(200, app._dataset_response(dataset_id, dataset))
        return True
    if parsed.path == "/api/deletion-backups":
        handler._json(200, {"backups": app.list_deletion_backups()})
        return True
    if parsed.path == "/api/upload-progress":
        token = app.parse_qs(parsed.query).get("id", [""])[0]
        handler._json(200, app.upload_progress.status(token))
        return True
    if parsed.path == "/api/fixed-dashboards":
        query = app.parse_qs(parsed.query)
        year_text = query.get("year", [""])[0]
        target_year = int(year_text) if year_text.isdigit() and len(year_text) == 4 else None
        month_text = query.get("month", [""])[0]
        if month_text:
            app.settlement.valid_month(month_text)
            if target_year and month_text[:4] != str(target_year):
                raise ValueError("月份与看板年度不一致")
            target_year = int(month_text[:4])
        business_type = query.get("businessType", [""])[0]
        if business_type and business_type not in app.DASHBOARD_TYPES:
            handler._error(400, "未知业务分类")
            return True
        dashboards = {}
        for kind in ((business_type,) if business_type else app.DASHBOARD_TYPES):
            if app.account_store.BUSINESS_SECTIONS[kind] not in handler.account['sections']:
                continue
            owner = query.get('owner', [''])[0]
            dashboard = (app._cached_latest_dashboard(kind, target_year, month_text or None, owner)
                         if owner else app._cached_latest_dashboard(kind, target_year, month_text) if month_text else app._cached_latest_dashboard(kind, target_year))
            if dashboard is not None:
                dashboards[kind] = dashboard
        handler._json(200, {"dashboards": {kind: app._browser_dashboard(value) for kind, value in dashboards.items()}})
        return True
    if parsed.path == '/api/calculation-details':
        import calculation_trace
        query = app.parse_qs(parsed.query)
        year_text = query.get('year',[''])[0]
        if year_text and (not year_text.isdigit() or len(year_text) != 4):
            raise ValueError('年度无效')
        search = query.get('search',[''])[0]
        if len(search) > 200: raise ValueError('搜索内容过长')
        handler._json(200,calculation_trace.details(query.get('businessType',[''])[0],int(year_text) if year_text else None,
            query.get('month',[''])[0],search,int(query.get('page',['1'])[0]),int(query.get('pageSize',['20'])[0]),owner=query.get('owner',[''])[0]))
        return True
    if parsed.path == "/api/business-analysis":
        business_type = app.parse_qs(parsed.query).get("businessType", [""])[0]
        if business_type and business_type not in app.DASHBOARD_TYPES:
            handler._error(400, "未知业务分类")
            return True
        dashboards = {}
        for kind in ((business_type,) if business_type else app.DASHBOARD_TYPES):
            if app.account_store.BUSINESS_SECTIONS[kind] not in handler.account['sections']:
                continue
            dashboard = app._cached_business_analysis(kind)
            if dashboard is not None:
                dashboards[kind] = dashboard
        handler._json(200, {"dashboards": {kind: app._browser_dashboard(value) for kind, value in dashboards.items()}})
        return True
    if parsed.path == "/api/export-summary":
        query = app.parse_qs(parsed.query)
        business_type = query.get("businessType", [""])[0]
        year_text = query.get("year", [""])[0]
        if business_type not in {"micro_topup", "qinghai_topup", "manager_topup"}:
            handler._error(400, "当前业务暂不支持月度 Excel 摘要")
            return True
        target_year = int(year_text) if year_text.isdigit() and len(year_text) == 4 else None
        selected_month = query.get("month", [""])[0]
        if selected_month:
            app.settlement.valid_month(selected_month)
            if target_year and selected_month[:4] != str(target_year):
                raise ValueError("月份与导出年度不一致")
            target_year = int(selected_month[:4])
        owner = query.get('owner', [''])[0]
        dashboard = (app._cached_latest_dashboard(business_type, target_year, None, owner)
                     if owner else app._cached_latest_dashboard(business_type, target_year))
        if selected_month and dashboard:
            if selected_month not in dashboard.get("availableMonths", []):
                raise ValueError("所选月份没有可导出的业务数据")
            dashboard = {**dashboard, "exportMonth": selected_month,
                "distributorMonthlyRows": [r for r in dashboard.get("distributorMonthlyRows", []) if r["period"] == selected_month],
                "entityMonthlyRows": [r for r in dashboard.get("entityMonthlyRows", []) if r["period"] == selected_month]}
        if dashboard is None:
            handler._error(404, "当前业务尚未导入数据")
            return True
        workbook = (app.build_micro_topup_monthly_xlsx(dashboard)
                    if business_type in {"micro_topup", "qinghai_topup"}
                    else app.build_manager_monthly_xlsx(dashboard))
        export_year = str(dashboard.get("displayYear") or "")
        handler._send(200, workbook,
                   "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
                   {"Content-Disposition": f'attachment; filename="{business_type}_{export_year}.xlsx"'})
        return True
    return False


def handle_settlement_post(handler, payload, content_length=None) -> bool:
    if handler.path == '/api/refund-review':
        request = json.loads(payload)
        handler._json(200, app.save_refund_review(request.get('auditKey'), request.get('resolved'), request.get('note')))
        return True
    if len(payload) != content_length:
        raise ValueError("上传中断，文件未接收完整，请重试")
    if handler.path.startswith('/api/auth/'):
        handler._handle_auth_post(handler.path, payload)
        return True
    if handler.path == '/api/profile':
        handler._json(200, app.profile_settings.save(json.loads(payload)))
        return True
    if handler.path == '/api/rights-profit':
        handler._json(200, app.rights_profit.save(json.loads(payload)))
        return True
    if handler.path == '/api/rights-forecast':
        handler._json(200, app.rights_forecast.save(json.loads(payload)))
        return True
    if handler.path == '/api/configuration':
        handler._json(200, app.configuration.save(json.loads(payload)))
        threading.Thread(target=dashboards.prewarm, kwargs={'reason': '配置保存'}, daemon=True).start()
        return True
    if handler.path == '/api/settlement/channel-company':
        handler._json(200, app.settlement.save_channel_company(json.loads(payload)))
        return True
    if handler.path == '/api/settlement/prices':
        handler._json(200, app.settlement.save_price(json.loads(payload)))
        return True
    if handler.path == '/api/settlement/prices/delete':
        handler._json(200, app.settlement.delete_price(json.loads(payload)))
        return True
    if handler.path == '/api/settlement/prices/restore':
        handler._json(200, app.settlement.restore_price(json.loads(payload)))
        return True
    if handler.path == '/api/settlement/penalties':
        handler._json(200, app.rights_penalties.save(json.loads(payload)))
        return True
    if handler.path == '/api/settlement':
        handler._json(200, app.settlement.save_ledger(json.loads(payload)))
        return True
    if handler.path == '/api/settlement/payouts':
        handler._json(200, app.settlement.save_payout(json.loads(payload)))
        return True
    if handler.path == '/api/settlement/recognize':
        voucher = app.settlement.get_voucher(json.loads(payload).get('id', ''))
        if not voucher:
            raise ValueError('凭证不存在')
        handler._json(200, app.recognize_voucher(voucher))
        return True
    if handler.path == '/api/settlement/voucher':
        handler._json(200, app.settlement.save_voucher(app.unquote(handler.headers.get('X-Filename', '凭证')), payload))
        return True
    return False
