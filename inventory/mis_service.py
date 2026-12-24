"""
MIS report builders and Excel export for Inventory -> MIS.

Four reports matching the user's Excel templates:
1. stock_statement: Item Wise Stock Statement (RM and PM)
2. grn: Goods Receipt Note (GRN)
3. rm_dispensing: RM Dispensing Report
4. logsheet: Tablet / Capsule Logsheet
"""

from __future__ import annotations

from datetime import date
from decimal import Decimal
import io

from django.db.models import Q


MIS_TABS = [
    ('stock_statement', 'Item Wise Stock Statement (RM & PM)'),
    ('grn', 'GRN Report'),
    ('rm_dispensing', 'RM Dispensing'),
    ('logsheet', 'Logsheet'),
]


def _fmt_dt(d) -> str:
    if not d:
        return '—'
    if hasattr(d, 'strftime'):
        return d.strftime('%d-%m-%Y')
    return str(d)


def _fmt_qty(v) -> str:
    if v is None or v == '':
        return '—'
    try:
        return f'{Decimal(str(v)):.3f}'
    except Exception:
        return str(v)


def _fmt_money(v) -> str:
    if v is None or v == '':
        return '—'
    try:
        return f'{Decimal(str(v)):.2f}'
    except Exception:
        return str(v)


def build_stock_statement_report(
    *,
    customer_id: int | None = None,
    item_id: int | None = None,
    from_dt: date | None = None,
    to_dt: date | None = None,
) -> tuple[list[str], list[list[str]]]:
    """Item Wise Stock Statement (RM and PM) combining receipts, openings, and issues."""
    from inventory.models import TrnStkAdjDtl1
    from transactions.models import TrnInwDtl1, TrnlssDtl

    headers = [
        'L.F. No',
        'Received Date',
        'Inv. No. / Date',
        'GRN NO. / Date',
        'Supply / Make By',
        'Batch No',
        'MFG / EXP. Date',
        'Received Quantity',
        'A.R.No',
        'Date',
        'Name Of Product',
        'Batch No (Prod)',
        'Batch Size',
        'A.R.No. (Issue)',
        'Issued Quantity',
        'Balance Quantity',
    ]

    events: list[tuple[date, int, list[str], Decimal]] = []

    # Opening balances from Stock Adjustment (type 'O')
    opn_qs = TrnStkAdjDtl1.objects.filter(
        header__stk_adj_type='O',
        item__isnull=False,
    ).select_related('header__customer', 'item')
    if customer_id:
        opn_qs = opn_qs.filter(header__customer_id=customer_id)
    if item_id:
        opn_qs = opn_qs.filter(item_id=item_id)
    if from_dt:
        opn_qs = opn_qs.filter(header__stk_adj_dt__gte=from_dt)
    if to_dt:
        opn_qs = opn_qs.filter(header__stk_adj_dt__lte=to_dt)

    for ln in opn_qs.prefetch_related('batches'):
        dt = ln.header.stk_adj_dt
        lf = ln.header.customer.short_name or ln.header.customer.cust_name
        batches = list(ln.batches.all())
        if batches:
            for b in batches:
                qty = Decimal(str(b.batch_qty or 0))
                mfg_exp = f'{_fmt_dt(b.mfg_date)} / {_fmt_dt(b.exp_date)}'
                row = [
                    lf, _fmt_dt(dt), '—', 'Opening', '—', b.batch_no or '—', mfg_exp,
                    _fmt_qty(qty), '—', _fmt_dt(dt), f'Opening Balance ({ln.item.item_name})',
                    '—', '—', '—', '—', '',
                ]
                events.append((dt, 0, row, qty))
        else:
            qty = Decimal(str(ln.quantity or 0))
            row = [
                lf, _fmt_dt(dt), '—', 'Opening', '—', '—', '—',
                _fmt_qty(qty), '—', _fmt_dt(dt), f'Opening Balance ({ln.item.item_name})',
                '—', '—', '—', '—', '',
            ]
            events.append((dt, 0, row, qty))

    # Inward Receipts
    inw_qs = TrnInwDtl1.objects.select_related(
        'inward__customer', 'inward__supplier', 'inward__grn_category', 'item',
    ).prefetch_related('batch_lines')
    if customer_id:
        inw_qs = inw_qs.filter(inward__customer_id=customer_id)
    if item_id:
        inw_qs = inw_qs.filter(item_id=item_id)
    if from_dt:
        inw_qs = inw_qs.filter(inward__inward_dt__gte=from_dt)
    if to_dt:
        inw_qs = inw_qs.filter(inward__inward_dt__lte=to_dt)

    for d1 in inw_qs:
        hed = d1.inward
        dt = hed.inward_dt
        lf = hed.customer.short_name or hed.customer.cust_name
        inv_str = f'{hed.inv_no} / {_fmt_dt(hed.inv_dt)}' if hed.inv_no else '—'
        grn_str = f'{hed.grn_no} / {_fmt_dt(dt)}' if hed.grn_no else '—'
        supl = hed.supplier.supl_name if hed.supplier else '—'
        batches = list(d1.batch_lines.all())
        if batches:
            for b in batches:
                qty = Decimal(str(b.batch_qty or 0))
                make = f'{supl} / {b.brand_name}' if b.brand_name else supl
                mfg_exp = f'{_fmt_dt(b.mfg_dt)} / {_fmt_dt(b.exp_dt)}'
                row = [
                    lf, _fmt_dt(dt), inv_str, grn_str, make, b.batch_no or '—', mfg_exp,
                    _fmt_qty(qty), b.arn_no or '—', '—', d1.item.item_name,
                    '—', '—', '—', '—', '',
                ]
                events.append((dt, 1, row, qty))
        else:
            qty = Decimal(str(d1.quantity or 0))
            row = [
                lf, _fmt_dt(dt), inv_str, grn_str, supl, '—', '—',
                _fmt_qty(qty), '—', '—', d1.item.item_name,
                '—', '—', '—', '—', '',
            ]
            events.append((dt, 1, row, qty))

    # RM Dispensing Issues
    disp_qs = TrnlssDtl.objects.select_related(
        'dispensing__customer',
        'dispensing__product',
        'dispensing__batch_line__batch_line',
        'item',
    )
    if customer_id:
        disp_qs = disp_qs.filter(dispensing__customer_id=customer_id)
    if item_id:
        disp_qs = disp_qs.filter(item_id=item_id)
    if from_dt:
        disp_qs = disp_qs.filter(dispensing__dispensing_dt__gte=from_dt)
    if to_dt:
        disp_qs = disp_qs.filter(dispensing__dispensing_dt__lte=to_dt)

    for ln in disp_qs:
        hed = ln.dispensing
        dt = ln.issue_date or hed.dispensing_dt
        lf = hed.customer.short_name or hed.customer.cust_name
        tot = Decimal(str(ln.issue_qty or 0)) + Decimal(str(ln.issue_add_qty or 0))
        if tot <= 0:
            continue
        bd = hed.batch_line.batch_line if hed.batch_line_id else None
        bno = bd.batch_no if bd else '—'
        bsize = f'{bd.batch_qty_l}' if bd else '—'
        row = [
            lf, '—', '—', '—', '—', '—', '—',
            '—', '—', _fmt_dt(dt), hed.product.prod_name if hed.product_id else ln.item.item_name,
            bno, bsize, '—', _fmt_qty(tot), '',
        ]
        events.append((dt, 2, row, -tot))

    events.sort(key=lambda e: (e[0], e[2][0], e[1]))
    running = Decimal('0.000')
    out_rows: list[list[str]] = []
    prev_lf_date = None
    for dt, _ord, row, delta in events:
        running += delta
        row[-1] = _fmt_qty(running)
        key = (row[0], dt)
        if prev_lf_date == key:
            row[0] = ''
        else:
            prev_lf_date = key
        out_rows.append(row)

    return headers, out_rows


def build_grn_report(
    *,
    customer_id: int | None = None,
    from_dt: date | None = None,
    to_dt: date | None = None,
) -> tuple[list[str], list[list[str]]]:
    """GRN report matching 1052 Vrushika Pharma Chem.xlsx columns."""
    from transactions.models import TrnInwDtl1

    headers = [
        'On A/C of',
        'M/s (Supplier)',
        'GSTIN',
        'Type',
        'GRN No.',
        'GRN Date',
        'PO/Ref No.',
        'Invoice No.',
        'Invoice Date',
        'Challan No.',
        'Challan Date',
        'Transporter',
        'Vehicle No.',
        'Inward No.',
        'Material Code',
        'HSN/SAC Code',
        'Description',
        'Manufacturer',
        'Batch',
        'Unit',
        'Mfg. Dt.',
        'Exp. Dt.',
        'Reval Dt.',
        'Control No.',
        'AR No.',
        'Storage Location',
        'Tot. Packs',
        'Qty/Pack',
        'Challan Qty.',
        'Rec. Qty',
        'Rej. Qty.',
        'Acc. Qty.',
        'Smp. Qty.',
        'Rate',
        'Tax',
        'Tax %',
        'Amount',
    ]

    qs = TrnInwDtl1.objects.select_related(
        'inward__customer',
        'inward__supplier',
        'inward__grn_category',
        'inward__transporter',
        'item__uom',
    ).prefetch_related('batch_lines').order_by(
        '-inward__inward_dt',
        'inward__customer__short_name',
        'inward__customer__cust_name',
        '-inward_id',
        'dtl1_id',
    )
    if customer_id:
        qs = qs.filter(inward__customer_id=customer_id)
    if from_dt:
        qs = qs.filter(inward__inward_dt__gte=from_dt)
    if to_dt:
        qs = qs.filter(inward__inward_dt__lte=to_dt)

    out_rows: list[list[str]] = []
    prev_cust_date = None
    for d1 in qs[:500]:
        h = d1.inward
        it = d1.item
        remaining_smp = Decimal(str(it.sample_qty or 0))
        rate = Decimal(str(d1.rate or 0))
        unit = it.uom.short_name if it.uom_id else '—'
        supl_name = h.supplier.supl_name if h.supplier_id else '—'
        supl_gst = getattr(h.supplier, 'gst_no', '') or '—'
        trans = h.transporter.transport_name if h.transporter_id else '—'
        cust_lbl = h.customer.short_name or h.customer.cust_name
        grn_dt_lbl = _fmt_dt(h.inward_dt)
        batches = list(d1.batch_lines.all())
        if batches:
            for b in batches:
                rec = Decimal(str(b.batch_qty or 0))
                batch_smp = min(remaining_smp, rec)
                remaining_smp -= batch_smp
                acc = max(Decimal('0'), rec - batch_smp)
                amt = rec * rate
                key = (cust_lbl, grn_dt_lbl)
                disp_cust = '' if prev_cust_date == key else cust_lbl
                prev_cust_date = key
                out_rows.append([
                    disp_cust, supl_name, supl_gst,
                    h.grn_category.prod_cat_name if h.grn_category_id else '—',
                    h.grn_no or '—', grn_dt_lbl, '—',
                    h.inv_no or '—', _fmt_dt(h.inv_dt), '—', '—',
                    trans, h.vehicle_no or '—', h.register_no or '—',
                    str(it.item_id), it.hsn_code or '—', it.item_name,
                    b.brand_name or '—', b.batch_no or '—', unit,
                    _fmt_dt(b.mfg_dt), _fmt_dt(b.exp_dt), '—', '—', b.arn_no or '—', '—',
                    '—', b.pack_style or d1.pkg_style or '—', '—',
                    _fmt_qty(rec), '—', _fmt_qty(acc), _fmt_qty(batch_smp),
                    _fmt_money(rate), '—', '—', _fmt_money(amt),
                ])
        else:
            rec = Decimal(str(d1.quantity or 0))
            line_smp = min(remaining_smp, rec)
            acc = max(Decimal('0'), rec - line_smp)
            amt = rec * rate
            key = (cust_lbl, grn_dt_lbl)
            disp_cust = '' if prev_cust_date == key else cust_lbl
            prev_cust_date = key
            out_rows.append([
                disp_cust, supl_name, supl_gst,
                h.grn_category.prod_cat_name if h.grn_category_id else '—',
                h.grn_no or '—', grn_dt_lbl, '—',
                h.inv_no or '—', _fmt_dt(h.inv_dt), '—', '—',
                trans, h.vehicle_no or '—', h.register_no or '—',
                str(it.item_id), it.hsn_code or '—', it.item_name,
                '—', '—', unit,
                '—', '—', '—', '—', '—', '—',
                '—', d1.pkg_style or '—', '—',
                _fmt_qty(rec), '—', _fmt_qty(acc), _fmt_qty(line_smp),
                _fmt_money(rate), '—', '—', _fmt_money(amt),
            ])
    return headers, out_rows


def build_rm_dispensing_report(
    *,
    customer_id: int | None = None,
    item_id: int | None = None,
    from_dt: date | None = None,
    to_dt: date | None = None,
) -> tuple[list[str], list[list[str]]]:
    """RM Dispensing report matching RM dispensing.xlsx columns."""
    from transactions.models import TrnlssDtl

    headers = [
        'Date',
        'Material Name',
        'No. of Lots',
        'Lot Quantity',
        'Quantity',
        'Party',
        'Product Name',
        'Batch Size',
        'Batch No.',
        'Granulation / Stage',
        'Helper Name',
        'Staff Name',
    ]

    qs = TrnlssDtl.objects.select_related(
        'dispensing__customer',
        'dispensing__product',
        'dispensing__specification',
        'dispensing__batch_line__batch_line',
        'stage',
        'item',
    ).order_by('-dispensing__dispensing_dt', '-dtl_id')
    if customer_id:
        qs = qs.filter(dispensing__customer_id=customer_id)
    if item_id:
        qs = qs.filter(item_id=item_id)
    if from_dt:
        qs = qs.filter(dispensing__dispensing_dt__gte=from_dt)
    if to_dt:
        qs = qs.filter(dispensing__dispensing_dt__lte=to_dt)

    out_rows: list[list[str]] = []
    for ln in qs[:500]:
        h = ln.dispensing
        bd = h.batch_line.batch_line if h.batch_line_id else None
        qty = Decimal(str(ln.issue_qty or 0)) + Decimal(str(ln.issue_add_qty or 0))
        out_rows.append([
            _fmt_dt(ln.issue_date or h.dispensing_dt),
            ln.item.item_name,
            str(h.lot_no or (h.specification.no_of_lots if h.specification_id else 0)),
            _fmt_qty(ln.qty_per_lakh),
            _fmt_qty(qty),
            h.customer.short_name or h.customer.cust_name,
            h.product.prod_name if h.product_id else '—',
            f'{bd.batch_qty_l} Lac' if bd else '—',
            bd.batch_no if bd else '—',
            ln.stage.stage_name if ln.stage_id else '—',
            h.worker_name or '—',
            h.dispensed_by or '—',
        ])
    return headers, out_rows


def _shift_short(shift_id: str | None) -> str:
    s = (shift_id or '').strip()
    return {
        'Day': 'D',
        'Night': 'N',
        'Day+Night': 'D+N',
        'General': 'G',
    }.get(s, s or '—')


def build_logsheet_report(
    *,
    customer_id: int | None = None,
    from_dt: date | None = None,
    to_dt: date | None = None,
) -> tuple[list[str], list[list[str]]]:
    """Logsheet report matching Logsheet.xlsx columns."""
    from transactions.models import DPR_MACHINE_WORKING, TrnDpr, TrnLogSheet

    headers = [
        'Shift',
        'M/C',
        'Product Name',
        'B.No.',
        'B.Size',
        'In.No',
        'Mfg',
        'Exp',
        'Granuln',
        'Blend',
        'G.S.',
        'G.En',
        'P.W.A.R.No',
        'Compression (Uncoated)',
        'Compression M/C',
        'Party Name',
        'Coating',
        'Pan No.',
        'Finished',
        'Remark',
    ]

    qs = TrnLogSheet.objects.select_related(
        'section', 'product', 'batch_line', 'customer',
    ).order_by('-gran_dt', '-logsheet_id')
    if customer_id:
        qs = qs.filter(customer_id=customer_id)
    if from_dt:
        qs = qs.filter(gran_dt__gte=from_dt)
    if to_dt:
        qs = qs.filter(gran_dt__lte=to_dt)

    logs = list(qs[:400])
    ls_ids = [ls.pk for ls in logs]
    ls_id_set = set(ls_ids)
    bl_id_set = {ls.batch_line_id for ls in logs if ls.batch_line_id}
    dpr_by_ls: dict[int, list] = {}
    dpr_by_bl: dict[int, list] = {}
    if ls_ids:
        for d in (
            TrnDpr.objects.filter(machine_working=DPR_MACHINE_WORKING)
            .filter(
                Q(log_sheet_id__in=ls_ids)
                | Q(input_batches__log_sheet_id__in=ls_ids)
                | Q(batch_line_id__in=bl_id_set)
            )
            .select_related('section', 'machine')
            .prefetch_related('input_batches')
            .distinct()
            .order_by('trn_dpr_dt', 'trn_dpr_id')
        ):
            linked_ids = set()
            if d.log_sheet_id and d.log_sheet_id in ls_id_set:
                linked_ids.add(d.log_sheet_id)
            for ib in d.input_batches.all():
                if ib.log_sheet_id in ls_id_set:
                    linked_ids.add(ib.log_sheet_id)
            for ls_id in linked_ids:
                dpr_by_ls.setdefault(ls_id, []).append(d)
            if d.batch_line_id and d.batch_line_id in bl_id_set:
                dpr_by_bl.setdefault(d.batch_line_id, []).append(d)

    out_rows: list[list[str]] = []
    for idx, ls in enumerate(logs, start=1):
        dprs = dpr_by_ls.get(ls.pk, [])
        bl_dprs = dpr_by_bl.get(ls.batch_line_id, [])

        gran_dpr = next((d for d in dprs if 'gran' in (d.section.section_name or '').lower()), None)
        comp_dprs = [d for d in dprs if 'comp' in (d.section.section_name or '').lower()]
        if not comp_dprs and bl_dprs:
            comp_dprs = [d for d in bl_dprs if 'comp' in (d.section.section_name or '').lower()]
        coat_dprs = [d for d in dprs if 'coat' in (d.section.section_name or '').lower()]
        if not coat_dprs and bl_dprs:
            coat_dprs = [d for d in bl_dprs if 'coat' in (d.section.section_name or '').lower()]

        mc = gran_dpr.machine.machine_name if (gran_dpr and gran_dpr.machine_id) else '—'
        gs = gran_dpr.start_time.strftime('%H:%M') if (gran_dpr and gran_dpr.start_time) else '—'
        ge = gran_dpr.end_time.strftime('%H:%M') if (gran_dpr and gran_dpr.end_time) else '—'
        comp_dt = (
            ', '.join(f'{_fmt_dt(d.trn_dpr_dt)}({_shift_short(d.shift_id)})' for d in comp_dprs)
            if comp_dprs else '—'
        )
        comp_mc = (
            ', '.join(dict.fromkeys(d.machine.machine_name for d in comp_dprs if d.machine_id))
            or '—'
        )
        coat_dt = (
            ', '.join(f'{_fmt_dt(d.trn_dpr_dt)}({_shift_short(d.shift_id)})' for d in coat_dprs)
            if coat_dprs else '—'
        )
        coat_pan = (
            ', '.join(dict.fromkeys(d.machine.machine_name for d in coat_dprs if d.machine_id))
            or '—'
        )
        rem_candidates = [gran_dpr, *comp_dprs, *coat_dprs]
        rem = next((d.remarks for d in rem_candidates if d and d.remarks), '') or '—'

        out_rows.append([
            ls.shift_id or '—',
            mc,
            ls.product.prod_name if ls.product_id else '—',
            ls.batch_line.batch_no if ls.batch_line_id else '—',
            str(ls.batch_line.batch_qty_l) if ls.batch_line_id else '—',
            str(idx),
            ls.batch_line.mfg_dt if ls.batch_line_id else '—',
            ls.batch_line.exp_dt if ls.batch_line_id else '—',
            _fmt_dt(ls.gran_dt),
            _fmt_dt(ls.blend_dt),
            gs,
            ge,
            '—',
            comp_dt,
            comp_mc,
            ls.customer.short_name or ls.customer.cust_name,
            coat_dt,
            coat_pan,
            'Done' if ls.dpr_flg == 'Y' else 'Pending',
            rem,
        ])
    return headers, out_rows


def export_mis_to_xlsx_bytes(title: str, headers: list[str], rows: list[list[str]]) -> bytes:
    import re
    import openpyxl
    from openpyxl.styles import Alignment, Border, Font, PatternFill, Side
    from openpyxl.utils import get_column_letter

    wb = openpyxl.Workbook()
    ws = wb.active
    ws.title = re.sub(r'[\\/*?:\[\]]', '_', title)[:31]

    thin_side = Side(border_style='thin', color='CBD5E1')
    cell_border = Border(left=thin_side, right=thin_side, top=thin_side, bottom=thin_side)

    # Row 1: Company / Report Title Banner
    col_count = max(len(headers), 1)
    ws.append([f'RENUMED Pharmaceutical Labs. — {title}'])
    if col_count > 1:
        ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=col_count)
    title_cell = ws.cell(row=1, column=1)
    title_cell.font = Font(name='Calibri', size=13, bold=True, color='0F4C5C')
    title_cell.alignment = Alignment(horizontal='left', vertical='center')
    title_cell.fill = PatternFill(start_color='E0F2FE', end_color='E0F2FE', fill_type='solid')
    ws.row_dimensions[1].height = 26

    # Row 2: Column Headers
    ws.append(headers)
    header_fill = PatternFill(start_color='0F4C5C', end_color='0F4C5C', fill_type='solid')
    header_font = Font(name='Calibri', size=11, bold=True, color='FFFFFF')
    ws.row_dimensions[2].height = 24
    for cell in ws[2]:
        cell.fill = header_fill
        cell.font = header_font
        cell.alignment = Alignment(horizontal='center', vertical='center')
        cell.border = cell_border

    zebra_fill = PatternFill(start_color='F8FAFC', end_color='F8FAFC', fill_type='solid')
    body_font = Font(name='Calibri', size=10.5, color='0F172A')
    num_re = re.compile(r'^-?\d+(?:\.\d+)?$')
    numeric_col_re = re.compile(r'(?:qty|quantity|rate|amount|tax|size|lots|packs|balance|in\.no)', re.IGNORECASE)
    is_numeric_col = [bool(numeric_col_re.search(str(h))) for h in headers]

    # Data rows starting at Row 3
    col_widths = [len(str(h)) for h in headers]
    for r_idx, r in enumerate(rows, start=3):
        out_row = []
        num_formats = []
        for c_idx, val in enumerate(r):
            s = '' if val is None else str(val)
            if len(s) > col_widths[c_idx]:
                col_widths[c_idx] = len(s)
            if (
                c_idx < len(is_numeric_col)
                and is_numeric_col[c_idx]
                and num_re.match(s)
                and not (len(s) > 1 and s.startswith('0') and '.' not in s)
            ):
                if '.' in s:
                    out_row.append(float(s))
                    dec_len = len(s.split('.', 1)[1])
                    num_formats.append('0.' + ('0' * min(dec_len, 4)))
                else:
                    out_row.append(int(s))
                    num_formats.append('#,##0')
            else:
                out_row.append(s)
                num_formats.append(None)

        ws.append(out_row)
        ws.row_dimensions[r_idx].height = 20
        is_zebra = (r_idx % 2 == 0)
        for c_idx, cell in enumerate(ws[r_idx]):
            cell.font = body_font
            cell.border = cell_border
            if is_zebra:
                cell.fill = zebra_fill
            fmt = num_formats[c_idx]
            if fmt:
                cell.number_format = fmt
                cell.alignment = Alignment(horizontal='right', vertical='center')
            elif out_row[c_idx] == '—':
                cell.alignment = Alignment(horizontal='center', vertical='center')
            else:
                wrap = isinstance(out_row[c_idx], str) and len(out_row[c_idx]) > 42
                cell.alignment = Alignment(horizontal='left', vertical='center', wrap_text=wrap)

    # Auto-fit column widths with generous padding so no text or header is clipped
    for c_idx, w in enumerate(col_widths, start=1):
        col_letter = get_column_letter(c_idx)
        ws.column_dimensions[col_letter].width = min(max(w + 5, 12), 48)

    ws.freeze_panes = 'A3'
    ws.auto_filter.ref = f'A2:{get_column_letter(col_count)}{max(len(rows) + 2, 2)}'

    buf = io.BytesIO()
    wb.save(buf)
    return buf.getvalue()
