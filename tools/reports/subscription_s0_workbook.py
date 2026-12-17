"""Render the declared journey matrix without inventing acceptance evidence.

Run with the QA environment: python tools/reports/subscription_s0_workbook.py
"""
import json
from pathlib import Path
from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill

ROOT = Path(__file__).resolve().parents[2]

def main():
    data = json.loads((ROOT / 'ops/s0/subscription-journeys.json').read_text())
    rows = data['journeys']
    columns = list(dict.fromkeys(key for row in rows for key in row))
    workbook = Workbook()
    sheet = workbook.active
    sheet.title = 'الرحلات والأدلة'
    sheet.append(columns)
    for row in rows:
        sheet.append([json.dumps(row.get(key), ensure_ascii=False) if isinstance(row.get(key), (dict, list)) else row.get(key, '') for key in columns])
    meta = workbook.create_sheet('النطاق والجاهزية')
    meta.append(['المعيار', 'القيمة'])
    for key, value in data.items():
        if key != 'journeys':
            meta.append([key, json.dumps(value, ensure_ascii=False) if isinstance(value, (dict, list)) else value])
    inventory = json.loads((ROOT / 'ops/plusx-readiness.json').read_text())
    broader = workbook.create_sheet('جرد المنصة الأوسع')
    inventory_keys = ('id', 'title', 'scope', 'status', 'trial_required', 'remaining', 'configuration', 'evidence', 'source_update')
    broader.append(['المعرف', 'المتطلب', 'النطاق', 'الحالة المعلنة', 'شرط تجربة المصدر', 'المتبقي', 'التهيئة', 'الدليل', 'التقدم المرحلي'])
    for item in inventory['criteria']:
        broader.append([json.dumps(item.get(key), ensure_ascii=False) if isinstance(item.get(key), (dict, list)) else item.get(key, '') for key in inventory_keys])
    batch = workbook.create_sheet('القبول المرحلي')
    records = json.loads((ROOT / 'qa/financial-previews/journeys.json').read_text())
    records.extend(json.loads((ROOT / 'qa/tenant-continuation/journeys.json').read_text()))
    records.extend(json.loads((ROOT / 'qa/schedule-recovery/journeys.json').read_text()))
    records.extend(json.loads((ROOT / 'qa/proration-rehearsal/journeys.json').read_text()))
    decisions = json.loads((ROOT / 'qa/tenant-decisions/journeys.json').read_text())
    current = {r['id']:r for r in inventory['criteria']}
    identifiers = ['tenant_identity_context','proration','consumption_quotas','provider_payment',
                   'final_erasure','historical_analytics','chat_moderation','tax_invoice_policy']
    for record, ident in zip(decisions, identifiers, strict=True):
        item = current[ident]
        record['البيانات'] = item['source_update']
        record['الفجوة'] = item['remaining']
    records.extend(decisions)
    records.extend(json.loads((ROOT / 'qa/local-controls/journeys.json').read_text()))
    records.extend(json.loads((ROOT / 'qa/decision-controls/journeys.json').read_text()))
    for folder, title in [('backup-planner','قبول مخطط النسخ'),
                          ('legacy-media','قبول الوسائط القديمة'),
                          ('proration-review','قبول مطابقة الفروقات'),
                          ('invoice-review','قبول مطابقة الفاتورة'),
                          ('link-planner','قبول توزيع الروابط'),
                          ('analytics-timing','قبول قياس الإحالات'),
                          ('alert-window','قبول هدف الإحالات'),
                          ('guest-loss','قبول بلاغ الفقد'),
                          ('chat-deadlines','قبول مدة الموافقة'),
                          ('retention-plan','قبول تمديد الاحتفاظ'),
                          ('tax-window','قبول حركات المسودة'),
                          ('chat-objections','قبول اعتراضات الأرشيف'),
                          ('combined-review','قبول النسخة المجمعة'),
                          ('tax-draft-controls','قبول نطاق الضريبة'),
                          ('credit-distribution','قبول توزيع الرصيد')]:
        source = ROOT / 'qa' / folder
        if (source / 'journeys.json').exists():
            records.extend(json.loads((source / 'journeys.json').read_text()))
        else:
            records.append(json.loads((source / 'journey.json').read_text()))
        page = workbook.create_sheet(title)
        page.append(['البيئة','الحالة المختبرة','النتيجة','شجرة الاختبار'])
        coverage = json.loads((source / 'acceptance.json').read_text())
        for group, tests in coverage['passed'].items():
            alternate = {'final_local':'final_tree', 'Chromium':'browser_tree'}.get(group)
            if group.endswith('_retry'):
                alternate = 'final_tree'
            tree = coverage.get(alternate,coverage['tree'])
            for case in tests:
                page.append([group,case,'نجح',tree])
    latest = workbook.create_sheet('المسارات الثمانية', 0)
    latest.append(list(decisions[0]))
    for record in decisions:
        latest.append([record[key] for key in decisions[0]])
    results = workbook.create_sheet('قبول سياسات المستأجر')
    results.append(['البيئة', 'الاختبار', 'النتيجة', 'شجرة الاختبار'])
    snapshot = json.loads((ROOT / 'qa/tenant-decisions/acceptance.json').read_text())
    for environment, group in snapshot['groups'].items():
        for state, tests in [('نجح', group['tests']), ('متخطى في هذه البيئة', group['skipped'])]:
            for test in tests:
                results.append([environment, test, state, group['tree']])
    for test in snapshot['chromium_156_sqlite']:
        results.append(['Chromium 156', test, 'نجح', snapshot['initial_tree']])
    for test in json.loads((ROOT / 'qa/tenant-decisions/restore.json').read_text())['checks']:
        results.append(['PostgreSQL restore', test, 'نجح', snapshot['initial_tree']])
    for folder, title in [('portable-inventory','قبول التخزين والتوافق'), ('relay-platform','قبول الإيصالات والتكامل'), ('local-controls','قبول الأدوات المحلية'), ('decision-controls','قبول الضوابط الثمانية')]:
        page = workbook.create_sheet(title)
        page.append(['البيئة', 'اسم الاختبار', 'الحالة', 'شجرة الاختبار'])
        bundle = json.loads((ROOT / 'qa' / folder / 'acceptance.json').read_text())
        for environment, group in bundle['groups'].items():
            for state, tests in [('نجح',group['tests']), ('متخطى في هذه البيئة',group['skipped'])]:
                for test in tests:
                    page.append([environment,test,state,group['tree']])
        for test in bundle['chromium_156_sqlite']:
            page.append(['Chromium',test,'نجح',bundle['tested_tree' if folder == 'local-controls' or (folder == 'decision-controls' and test.endswith('guest_reuse.py')) else 'initial_tree']])
        restore_data = json.loads((ROOT / 'qa' / folder / 'restore.json').read_text())
        for test in restore_data['checks']:
            page.append(['PostgreSQL restore',test,restore_data['status'],bundle['initial_tree']])
    batch.append(list(records[0]))
    for record in records:
        batch.append([record[key] for key in records[0]])
    checks = workbook.create_sheet('اختبارات الفروقات والأرشيف')
    checks.append(['البيئة', 'الاختبار', 'النتيجة في هذه البيئة', 'شجرة الاختبار'])
    evidence = json.loads((ROOT / 'qa/proration-rehearsal/acceptance.json').read_text())
    for environment, group in evidence['groups'].items():
        tree = (evidence['gate_fix_tree'] if environment in ('gate-local','native-gates') else
                evidence['pressure_tree'] if environment == 'pressure' else
                evidence['lock_fix_tree'] if environment.startswith('lock_') else evidence['tested_tree'])
        for state, tests in [('نجح', group['tests']), ('تخطٍّ يتطلب PostgreSQL', group['skipped'])]:
            for test in tests:
                checks.append([environment, test, state, tree])
    for browser in evidence['chromium_156_sqlite']:
        checks.append(['Chromium 156 / SQLite', browser, 'نجح', evidence['tested_tree']])
    restore = json.loads((ROOT / 'qa/proration-rehearsal/restore.json').read_text())
    for check in restore['checks']:
        checks.append(['PostgreSQL / restore', check, restore['status'], evidence['tested_tree']])
    pressure = workbook.create_sheet('تزامن القيود')
    pressure.append(['المعاينة', 'العملية', 'الطلبات', 'قيود جديدة', 'إعادة نتيجة', 'تعارض متوقع', 'الصافي التجريبي بالوحدات الصغرى KWD'])
    for row in json.loads((ROOT / 'qa/proration-rehearsal/races.json').read_text()):
        pressure.append([row['case'], 'تسجيل' if row['action']=='simulate' else 'عكس',
                         row['requests'], row['new'], row['replays'], row['conflicts'], row['net']])
    ledger = json.loads((ROOT / 'qa/ledger-operations/acceptance.json').read_text())
    history = workbook.create_sheet('قبول دفعة السجلات')
    history.append(['البيئة', 'الاختيار', 'نجح', 'أخطاء التنظيف', 'المصدر'])
    for run in ledger['suites']:
        history.append([run['profile'], run['selection'], run['passed'], run['teardown_errors'],
                        'qa/ledger-operations/acceptance.json'])
    for script in ledger['browser_passed']:
        history.append(['Chromium', script, 1, None, 'qa/ledger-operations/acceptance.json'])
    progress = workbook.create_sheet('تقدم المنصة', 0)
    progress.append(['المقياس', 'القيمة', 'طريقة القراءة'])
    source = [row for row in inventory['criteria'] if row['scope']=='source']
    trial = [row for row in source if row['trial_required']]
    ops = [row for row in inventory['criteria'] if row['scope']=='operational']
    done = sum(row['status']=='implemented' for row in source)
    progress.append(['تاريخ الجرد', inventory['as_of'], 'تصف ورقة الرحلات أدلة الاشتراكات في تاريخ كل دفعة'])
    progress.append(['تنفيذ المصدر', f'{done}/{len(source)} ({100*done/len(source):.1f}%)', 'وزن متساو لكل بند مكتمل'])
    progress.append(['متطلبات التجربة في المصدر', f"{sum(row['status']=='implemented' for row in trial)}/{len(trial)}", 'وجود التنفيذ لا يثبت تشغيله على المضيف'])
    progress.append(['القبول التشغيلي', f"{sum(row['status']=='verified' for row in ops)}/{len(ops)}", 'يتطلب كل بند دليلًا من البيئة المستهدفة'])
    progress.append(['رحلات الاشتراك S0', '18/20 حسب جرد 13 ديسمبر', 'الاحتساب المالي والدفع الخارجي ما زالا مفتوحين. أرقام ورقة النطاق والجاهزية تاريخية.'])
    progress.append(['MVP وإنتاج', 'غير مثبتين', 'تُظهر ورقة القبول المرحلي الأدلة المحددة لكل دفعة ولا تحل محل القبول التشغيلي.'])
    for item in source:
        if item['status']!='implemented':
            progress.append([item['title'], 'جزئي' if item['status']=='partial' else 'مفتوح', item['remaining']])
    progress.column_dimensions['C'].width = 95
    for page in workbook:
        page.sheet_view.rightToLeft = True
        page.freeze_panes = 'A2'
        page.auto_filter.ref = page.dimensions
        for cell in page[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='17365D')
        for column in page.columns:
            page.column_dimensions[column[0].column_letter].width = 95 if page==progress and column[0].column_letter=="C" else 34
            for cell in column:
                cell.alignment = Alignment(wrap_text=True, vertical='top')
        for number in range(2, page.max_row + 1):
            page.row_dimensions[number].height = 85
    history.column_dimensions['B'].width = 96
    for number in range(2, 2 + len(ledger['suites'])):
        history.row_dimensions[number].height = 120
    checks.column_dimensions['B'].width = 85
    checks.column_dimensions['D'].width = 48
    results.column_dimensions['B'].width = 85
    results.column_dimensions['D'].width = 48
    for title in ('قبول مخطط النسخ','قبول الوسائط القديمة','قبول مطابقة الفروقات','قبول مطابقة الفاتورة','قبول توزيع الروابط','قبول قياس الإحالات','قبول هدف الإحالات','قبول بلاغ الفقد','قبول مدة الموافقة','قبول تمديد الاحتفاظ','قبول حركات المسودة','قبول اعتراضات الأرشيف','قبول النسخة المجمعة','قبول نطاق الضريبة','قبول توزيع الرصيد'):
        workbook[title].column_dimensions['B'].width = 85
    latest.column_dimensions['J'].width = 60
    for title in ['قبول التخزين والتوافق','قبول الإيصالات والتكامل','قبول الأدوات المحلية','قبول الضوابط الثمانية']:
        workbook[title].column_dimensions['B'].width = 92
        workbook[title].column_dimensions['D'].width = 50
    latest.column_dimensions['D'].width = 58
    for row in range(2, latest.max_row + 1):
        latest.row_dimensions[row].height = 136
    output = ROOT / 'docs/s0/PLUSX_SUBSCRIPTIONS_S0_20261210.xlsx'
    workbook.save(output)
    assert load_workbook(output)["الرحلات والأدلة"].max_row == len(rows) + 1
    print(f'Saved and reopened {len(rows)} journey rows: {output}')

if __name__ == '__main__':
    main()
