"""
PharmaERP Bulk Excel Importers for:
1. Sales Order (TrnSlsOrdHed + TrnSlsOrdDtl1 + TrnSlsOrdDtl2)
2. Batch Allocation (TrnBatchHed + TrnBatchDtl)
3. Log Sheet (TrnLogSheet)
"""

import datetime
import re
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP, ROUND_FLOOR
from collections import defaultdict

from django.db import models, transaction as db_transaction
from django.utils import timezone
from django.utils.dateparse import parse_date
from django.core.exceptions import ValidationError

import openpyxl

from masters.models import (
    MstCust,
    MstProd,
    MstPkgStyle,
    MstSection,
    MstCustProd,
    FinancialYear,
    MstMachine,
    MstPdnStage,
    MstBomRmHed,
    MstBomRmDtl,
    MstItem,
)
from .constants import (
    GST_TYPE_EXEMPTED,
    GST_TYPE_IGST,
    GST_TYPE_IDS,
    SO_QTY_DECIMAL_PLACES,
)
from .models import (
    TrnSlsOrdHed,
    TrnSlsOrdDtl1,
    TrnSlsOrdDtl2,
    TrnBatchHed,
    TrnBatchDtl,
    TrnLogSheet,
    TrnlssHed,
    TrnlssDtl,
    LOGSHEET_SHIFT_DAY,
    LOGSHEET_SHIFT_NIGHT,
    LOGSHEET_LAYER_SLOT_SINGLE,
    LOGSHEET_LAYER_SLOT_FIRST,
    LOGSHEET_LAYER_SLOT_SECOND,
    logsheet_split_batch_qty,
)
from inventory.transaction_posting import post_rm_dispensing_to_inventory
from .forms.shared_utils import (
    validate_transaction_in_open_fy,
    _granulation_section_key,
    _parse_month_any,
    _parse_mmm_yyyy,
    _ym_key,
)
from .forms.sales_order import _line_gst_amounts
from .forms.batch_allocation import batch_allocation_remaining_qty
from .forms._constants import (
    _MONEY_QUANTIZE,
    _SO_QTY_QUANTIZE,
    _BATCH_L_QUANTIZE,
    _BATCH_N_QUANTIZE,
)

_RM_QTY_QUANTIZE = Decimal('0.001')


def _is_row_blank(ws, row_idx, max_col):
    """Check if all cells in row up to max_col are blank/empty."""
    for col in range(1, max_col + 1):
        val = ws.cell(row=row_idx, column=col).value
        if val is not None and str(val).strip() != "":
            return False
    return True


def _coerce_date(val, field_name="Date"):
    """Coerce an openpyxl cell value into datetime.date."""
    if val is None or val == "":
        return None
    if isinstance(val, datetime.date) and not isinstance(val, datetime.datetime):
        return val
    if isinstance(val, datetime.datetime):
        return val.date()
    val_str = str(val).strip()
    d = parse_date(val_str)
    if d:
        return d
    # Try alternate format DD-MM-YYYY or DD/MM/YYYY
    for fmt in ('%d-%m-%Y', '%d/%m/%Y', '%Y/%m/%d'):
        try:
            return datetime.datetime.strptime(val_str, fmt).date()
        except ValueError:
            pass
    raise ValueError(f"Invalid date format for {field_name}: '{val}'. Expected YYYY-MM-DD.")


def _coerce_decimal(val, field_name="Amount", quant=_MONEY_QUANTIZE, min_val=None, max_val=None):
    """Coerce value to Decimal, optionally quantized and range checked."""
    if val is None or val == "":
        return Decimal('0').quantize(quant)
    try:
        d = Decimal(str(val).strip().replace(',', '')).quantize(quant, rounding=ROUND_HALF_UP)
    except (InvalidOperation, TypeError, ValueError):
        raise ValueError(f"Invalid numeric value for {field_name}: '{val}'.")
    if min_val is not None and d < min_val:
        raise ValueError(f"{field_name} must be >= {min_val}. Got: {d}.")
    if max_val is not None and d > max_val:
        raise ValueError(f"{field_name} must be <= {max_val}. Got: {d}.")
    return d


# =========================================================================
# 1. SALES ORDER EXCEL IMPORTER
# =========================================================================
class SalesOrderExcelImporter:
    """
    Parses and imports Sales Orders from Excel.
    Expected sheets:
      - Sales_Order_Header
      - Sales_Order_Products
      - Dispatch_Schedule
    """

    def __init__(self, file_obj):
        self.wb = openpyxl.load_workbook(file_obj, data_only=True)
        self.errors = []
        self.warnings = []
        self.imported_count = 0
        self.lines_count = 0
        self.dispatches_count = 0

    def run(self):
        # 1. Validate sheet presence
        sheet_names = self.wb.sheetnames
        for req_sheet in ['Sales_Order_Header', 'Sales_Order_Products', 'Dispatch_Schedule']:
            if req_sheet not in sheet_names:
                self.errors.append(f"Required sheet '{req_sheet}' not found in Excel workbook.")
        if self.errors:
            return False, self.errors

        # 2. Parse Headers
        ws_hed = self.wb['Sales_Order_Header']
        headers_by_ref = {}
        for row_idx in range(5, ws_hed.max_row + 1):
            ref_id = str(ws_hed.cell(row=row_idx, column=1).value or '').strip()
            if not ref_id:
                continue

            try:
                rec_dt = _coerce_date(ws_hed.cell(row=row_idx, column=2).value, "Order Record Date")
                if not rec_dt:
                    raise ValueError("Order Record Date is required.")
                
                # Financial year validation
                fy = validate_transaction_in_open_fy(rec_dt)

                cust_name = str(ws_hed.cell(row=row_idx, column=3).value or '').strip()
                if not cust_name:
                    raise ValueError("Customer Name is required.")
                cust = MstCust.objects.filter(cust_name__iexact=cust_name).first()
                if not cust:
                    # Try short_name
                    cust = MstCust.objects.filter(short_name__iexact=cust_name).first()
                if not cust:
                    raise ValueError(f"Customer '{cust_name}' not found in Customer Master.")

                po_no = str(ws_hed.cell(row=row_idx, column=4).value or '').strip()
                if not po_no:
                    raise ValueError("Customer Order No. is required.")
                if len(po_no) > 20:
                    raise ValueError(f"Customer Order No. '{po_no}' exceeds 20 characters.")

                # Check duplicate cust_ord_id
                if TrnSlsOrdHed.objects.filter(customer=cust, cust_ord_id=po_no).exists():
                    raise ValueError(f"Customer Order No. '{po_no}' already exists in database for {cust.cust_name}.")

                po_dt = _coerce_date(ws_hed.cell(row=row_idx, column=5).value, "Customer Order Date")
                if not po_dt:
                    raise ValueError("Customer Order Date is required.")
                if po_dt > rec_dt:
                    raise ValueError(f"Customer Order Date ({po_dt}) cannot be after Order Record Date ({rec_dt}).")

                delivery_add = str(ws_hed.cell(row=row_idx, column=6).value or '').strip() or None
                if delivery_add and len(delivery_add) > 200:
                    delivery_add = delivery_add[:200]

                pkg_fwd = _coerce_decimal(ws_hed.cell(row=row_idx, column=7).value, "Packing/Forwarding", min_val=Decimal('0'))
                freight = _coerce_decimal(ws_hed.cell(row=row_idx, column=8).value, "Freight", min_val=Decimal('0'))
                other_chg = _coerce_decimal(ws_hed.cell(row=row_idx, column=9).value, "Other Charges", min_val=Decimal('0'))
                round_off = _coerce_decimal(ws_hed.cell(row=row_idx, column=10).value, "Round Off", min_val=Decimal('-1.00'), max_val=Decimal('1.00'))

                terms = str(ws_hed.cell(row=row_idx, column=11).value or '').strip() or None
                remarks = str(ws_hed.cell(row=row_idx, column=12).value or '').strip() or None

                headers_by_ref[ref_id] = {
                    'row_idx': row_idx,
                    'rec_dt': rec_dt,
                    'customer': cust,
                    'cust_ord_id': po_no,
                    'cust_ord_date': po_dt,
                    'delivery_add': delivery_add,
                    'pkg_fwd_amt': pkg_fwd,
                    'frieght_amt': freight,
                    'oth_charges': other_chg,
                    'round_off': round_off,
                    'terms_cond': terms,
                    'remarks': remarks,
                    'financial_year': fy,
                    'working_year': fy.fy_display,
                    'lines': [],
                    'dispatches': defaultdict(list),
                }
            except Exception as e:
                self.errors.append(f"Header Sheet Row {row_idx} ({ref_id}): {str(e)}")

        if not headers_by_ref and not self.errors:
            self.errors.append("No sales order header records found in 'Sales_Order_Header' sheet.")

        # 3. Parse Products (Lines)
        ws_dtl1 = self.wb['Sales_Order_Products']
        seen_triplets = defaultdict(set)
        for row_idx in range(5, ws_dtl1.max_row + 1):
            ref_id = str(ws_dtl1.cell(row=row_idx, column=1).value or '').strip()
            if not ref_id:
                continue

            if ref_id not in headers_by_ref:
                self.errors.append(f"Products Sheet Row {row_idx}: Order_Reference_ID '{ref_id}' does not match any header in Sales_Order_Header.")
                continue

            try:
                prod_name = str(ws_dtl1.cell(row=row_idx, column=2).value or '').strip()
                if not prod_name:
                    raise ValueError("Product Name is required.")
                product = MstProd.objects.filter(prod_name__iexact=prod_name).first()
                if not product:
                    raise ValueError(f"Product '{prod_name}' not found in Product Master.")

                hsn = (product.hsn_code or '').strip()
                if not hsn:
                    excel_hsn = str(ws_dtl1.cell(row=row_idx, column=9).value or '').strip()
                    if excel_hsn:
                        hsn = excel_hsn
                    else:
                        raise ValueError(f"Product '{product.prod_name}' has no HSN code configured.")

                hed_ctx = headers_by_ref[ref_id]
                # Verify product is linked to customer
                if not MstCustProd.objects.filter(customer=hed_ctx['customer'], product=product).exists():
                    raise ValueError(f"Product '{product.prod_name}' is not linked to customer '{hed_ctx['customer'].cust_name}' in Customer-Product master.")

                pkg_name = str(ws_dtl1.cell(row=row_idx, column=3).value or '').strip()
                if not pkg_name:
                    raise ValueError("Packing Style is required.")
                packing = MstPkgStyle.objects.filter(pkg_style_name__iexact=pkg_name).first()
                if not packing:
                    raise ValueError(f"Packing Style '{pkg_name}' not found in Packing Style Master.")
                if packing.pkg_type_id != product.prod_type_id:
                    raise ValueError(f"Packing style '{packing.pkg_style_name}' does not match product type of '{product.prod_name}'.")

                oq = _coerce_decimal(ws_dtl1.cell(row=row_idx, column=4).value, "Order Quantity (Lakhs)", quant=_SO_QTY_QUANTIZE, min_val=Decimal('0.0001'))
                rate = _coerce_decimal(ws_dtl1.cell(row=row_idx, column=5).value, "Rate", quant=Decimal('0.01'), min_val=Decimal('0.01'))

                gst_type = str(ws_dtl1.cell(row=row_idx, column=6).value or '').strip().upper()
                if gst_type not in GST_TYPE_IDS:
                    raise ValueError(f"Invalid GST Type '{gst_type}'. Must be one of: {list(GST_TYPE_IDS)}.")

                gst_per = _coerce_decimal(ws_dtl1.cell(row=row_idx, column=7).value, "GST %", quant=Decimal('0.01'), min_val=Decimal('0'), max_val=Decimal('100'))
                export_type = str(ws_dtl1.cell(row=row_idx, column=8).value or 'DOMESTIC').strip().upper()

                # Uniqueness within order
                trip_key = (product.pk, packing.pk, str(rate))
                if trip_key in seen_triplets[ref_id]:
                    raise ValueError(f"Duplicate product entry in order '{ref_id}': same product, packing style, and rate.")
                seen_triplets[ref_id].add(trip_key)

                # Calculations
                pkg_val = int(packing.pkg_style_value)
                ord_qty_nos = (oq * Decimal('100000')).quantize(_BATCH_N_QUANTIZE, rounding=ROUND_HALF_UP)
                taxable = ((ord_qty_nos / Decimal(pkg_val)) * rate).quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)
                prod_amt = (rate * ord_qty_nos).quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)
                cgst, sgst, igst = _line_gst_amounts(prod_amt, gst_per, gst_type)

                hed_ctx['lines'].append({
                    'row_idx': row_idx,
                    'product': product,
                    'packing_style': packing,
                    'hsn_no': hsn,
                    'order_qty': oq,
                    'ord_qty_nos': ord_qty_nos,
                    'rate': rate,
                    'taxable_amt': taxable,
                    'gst_type': gst_type,
                    'gst_per': gst_per,
                    'cgst_amt': cgst,
                    'sgst_amt': sgst,
                    'igst_amt': igst,
                    'prod_amt': prod_amt,
                    'export_type': export_type,
                })
            except Exception as e:
                self.errors.append(f"Products Sheet Row {row_idx} ({ref_id}): {str(e)}")

        # 4. Parse Dispatches
        ws_dtl2 = self.wb['Dispatch_Schedule']
        for row_idx in range(5, ws_dtl2.max_row + 1):
            ref_id = str(ws_dtl2.cell(row=row_idx, column=1).value or '').strip()
            if not ref_id:
                continue

            if ref_id not in headers_by_ref:
                self.errors.append(f"Dispatch Sheet Row {row_idx}: Order_Reference_ID '{ref_id}' not found in Sales_Order_Header.")
                continue

            try:
                prod_name = str(ws_dtl2.cell(row=row_idx, column=2).value or '').strip()
                if not prod_name:
                    raise ValueError("Product Name is required.")
                product = MstProd.objects.filter(prod_name__iexact=prod_name).first()
                if not product:
                    raise ValueError(f"Product '{prod_name}' not found in Product Master.")

                hed_ctx = headers_by_ref[ref_id]
                disp_dt = _coerce_date(ws_dtl2.cell(row=row_idx, column=3).value, "Dispatch Schedule Date")
                if not disp_dt:
                    raise ValueError("Dispatch Schedule Date is required.")
                if disp_dt < hed_ctx['rec_dt']:
                    raise ValueError(f"Dispatch Schedule Date ({disp_dt}) cannot be before Order Record Date ({hed_ctx['rec_dt']}).")

                disp_qty = _coerce_decimal(ws_dtl2.cell(row=row_idx, column=4).value, "Dispatch Qty", quant=_SO_QTY_QUANTIZE, min_val=Decimal('0.0001'))
                remarks = str(ws_dtl2.cell(row=row_idx, column=6).value or '').strip() or None
                if remarks and len(remarks) > 20:
                    remarks = remarks[:20]

                hed_ctx['dispatches'][product.pk].append({
                    'disp_sche_dt': disp_dt,
                    'disp_qty': disp_qty,
                    'remarks': remarks,
                })
            except Exception as e:
                self.errors.append(f"Dispatch Sheet Row {row_idx} ({ref_id}): {str(e)}")

        # 5. Cross-Sheet Validation: Dispatches vs Order Qty
        for ref_id, ctx in headers_by_ref.items():
            if not ctx['lines']:
                self.errors.append(f"Order '{ref_id}': No product lines provided in Sales_Order_Products sheet.")
                continue

            for ln in ctx['lines']:
                prod_pk = ln['product'].pk
                disps = ctx['dispatches'].get(prod_pk, [])
                if not disps:
                    self.errors.append(f"Order '{ref_id}', Product '{ln['product'].prod_name}': At least one dispatch schedule entry is required in Dispatch_Schedule sheet.")
                    continue

                disp_sum = sum((d['disp_qty'] for d in disps), Decimal('0')).quantize(_SO_QTY_QUANTIZE, rounding=ROUND_HALF_UP)
                if disp_sum != ln['order_qty']:
                    self.errors.append(
                        f"Order '{ref_id}', Product '{ln['product'].prod_name}': Sum of dispatch quantities ({disp_sum} Lakhs) does not match order quantity ({ln['order_qty']} Lakhs)."
                    )

        if self.errors:
            return False, self.errors

        # 6. Save to Database in Atomic Transaction
        try:
            with db_transaction.atomic():
                for ref_id, ctx in headers_by_ref.items():
                    lines = ctx['lines']
                    prod_sum = sum((ln['prod_amt'] for ln in lines), Decimal('0'))
                    taxable_sum = sum((ln['taxable_amt'] for ln in lines), Decimal('0'))
                    cgst_sum = sum((ln['cgst_amt'] for ln in lines), Decimal('0'))
                    sgst_sum = sum((ln['sgst_amt'] for ln in lines), Decimal('0'))
                    igst_sum = sum((ln['igst_amt'] for ln in lines), Decimal('0'))

                    total = (
                        prod_sum + taxable_sum + ctx['pkg_fwd_amt'] + ctx['frieght_amt'] +
                        ctx['oth_charges'] + cgst_sum + sgst_sum + igst_sum + ctx['round_off']
                    ).quantize(_MONEY_QUANTIZE, rounding=ROUND_HALF_UP)

                    hed = TrnSlsOrdHed.objects.create(
                        ord_rec_dt=ctx['rec_dt'],
                        customer=ctx['customer'],
                        cust_ord_id=ctx['cust_ord_id'],
                        cust_ord_date=ctx['cust_ord_date'],
                        delivery_add=ctx['delivery_add'],
                        pkg_fwd_amt=ctx['pkg_fwd_amt'],
                        frieght_amt=ctx['frieght_amt'],
                        oth_charges=ctx['oth_charges'],
                        round_off=ctx['round_off'],
                        taxable_val=taxable_sum,
                        cgst_amt=cgst_sum,
                        sgst_amt=sgst_sum,
                        igst_amt=igst_sum,
                        total_amt=total,
                        terms_cond=ctx['terms_cond'],
                        remarks=ctx['remarks'],
                        financial_year=ctx['financial_year'],
                        working_year=ctx['working_year'],
                    )

                    for ln in lines:
                        TrnSlsOrdDtl1.objects.create(
                            order=hed,
                            product=ln['product'],
                            hsn_no=ln['hsn_no'],
                            packing_style=ln['packing_style'],
                            order_qty=ln['order_qty'],
                            remaining_qty=ln['order_qty'],
                            is_completed=False,
                            ord_qty_nos=ln['ord_qty_nos'],
                            rate=ln['rate'],
                            taxable_amt=ln['taxable_amt'],
                            gst_type=ln['gst_type'],
                            gst_per=ln['gst_per'],
                            cgst_amt=ln['cgst_amt'],
                            sgst_amt=ln['sgst_amt'],
                            igst_amt=ln['igst_amt'],
                            prod_amt=ln['prod_amt'],
                            export_type=ln['export_type'],
                        )
                        self.lines_count += 1

                        for dp in ctx['dispatches'][ln['product'].pk]:
                            TrnSlsOrdDtl2.objects.create(
                                order=hed,
                                product=ln['product'],
                                disp_sche_dt=dp['disp_sche_dt'],
                                disp_qty=dp['disp_qty'],
                                remarks=dp['remarks'],
                            )
                            self.dispatches_count += 1

                    self.imported_count += 1

            return True, [
                f"Successfully imported {self.imported_count} Sales Orders with {self.lines_count} product lines and {self.dispatches_count} dispatch schedules."
            ]
        except Exception as e:
            return False, [f"Database error during import: {str(e)}"]


# =========================================================================
# 2. BATCH ALLOCATION EXCEL IMPORTER
# =========================================================================
class BatchAllocationExcelImporter:
    """
    Parses and imports Batch Allocations from Excel.
    Expected sheets:
      - Batch_Allocation_Header
      - Batch_Allocation_Details (optional custom batches)
    """

    def __init__(self, file_obj):
        self.wb = openpyxl.load_workbook(file_obj, data_only=True)
        self.errors = []
        self.imported_headers = 0
        self.imported_batches = 0

    def run(self):
        if 'Batch_Allocation_Header' not in self.wb.sheetnames:
            return False, ["Required sheet 'Batch_Allocation_Header' not found in Excel workbook."]

        ws_hed = self.wb['Batch_Allocation_Header']
        allocations = []

        # Optional custom batches from details sheet
        custom_batches_by_ref = defaultdict(list)
        if 'Batch_Allocation_Details' in self.wb.sheetnames:
            ws_dtl = self.wb['Batch_Allocation_Details']
            for row_idx in range(5, ws_dtl.max_row + 1):
                ref_id = str(ws_dtl.cell(row=row_idx, column=1).value or '').strip()
                b_no = str(ws_dtl.cell(row=row_idx, column=2).value or '').strip()
                if ref_id and b_no:
                    try:
                        b_l = _coerce_decimal(ws_dtl.cell(row=row_idx, column=3).value, "Batch Qty Lacs", quant=_BATCH_L_QUANTIZE, min_val=Decimal('0.00001'))
                        mfg = str(ws_dtl.cell(row=row_idx, column=5).value or '').strip()
                        exp = str(ws_dtl.cell(row=row_idx, column=6).value or '').strip()
                        custom_batches_by_ref[ref_id].append({
                            'batch_no': b_no,
                            'batch_qty_l': b_l,
                            'batch_qty_n': (b_l * Decimal('100000')).quantize(_BATCH_N_QUANTIZE, rounding=ROUND_HALF_UP),
                            'mfg_dt': mfg,
                            'exp_dt': exp,
                        })
                    except Exception as e:
                        self.errors.append(f"Batch Details Row {row_idx}: {str(e)}")

        for row_idx in range(5, ws_hed.max_row + 1):
            ref_id = str(ws_hed.cell(row=row_idx, column=1).value or '').strip()
            if not ref_id:
                continue

            try:
                cust_name = str(ws_hed.cell(row=row_idx, column=2).value or '').strip()
                if not cust_name:
                    raise ValueError("Customer Name is required.")
                cust = MstCust.objects.filter(cust_name__iexact=cust_name).first()
                if not cust:
                    cust = MstCust.objects.filter(short_name__iexact=cust_name).first()
                if not cust:
                    raise ValueError(f"Customer '{cust_name}' not found in Customer Master.")

                po_no = str(ws_hed.cell(row=row_idx, column=3).value or '').strip()
                if not po_no:
                    raise ValueError("Sales Order PO No. is required.")
                order = TrnSlsOrdHed.objects.filter(customer=cust, cust_ord_id=po_no).first()
                if not order:
                    raise ValueError(f"Sales order PO '{po_no}' not found for customer '{cust.cust_name}'.")

                prod_name = str(ws_hed.cell(row=row_idx, column=4).value or '').strip()
                if not prod_name:
                    raise ValueError("Product Name is required.")
                product = MstProd.objects.filter(prod_name__iexact=prod_name).first()
                if not product:
                    raise ValueError(f"Product '{prod_name}' not found in Product Master.")

                # Locate sales order line
                line = TrnSlsOrdDtl1.objects.filter(order=order, product=product).first()
                if not line:
                    raise ValueError(f"Product '{product.prod_name}' is not in Sales Order '{po_no}'.")

                remaining_qty_l, remaining_qty_n = batch_allocation_remaining_qty(line)
                if remaining_qty_l <= 0:
                    raise ValueError(f"Sales order line for '{product.prod_name}' in order '{po_no}' is already fully allocated.")

                # Batch abbreviation check
                cust_prod = MstCustProd.objects.filter(customer=cust, product=product).first()
                if not cust_prod:
                    raise ValueError(f"Product '{product.prod_name}' is not linked to customer '{cust.cust_name}' in Customer-Product master.")
                abbr = (cust_prod.batch_abbr or '').strip().upper()
                if len(abbr) != 3:
                    raise ValueError(f"Batch abbreviation for customer product must be exactly 3 characters. Found: '{abbr}'.")

                partial_raw = str(ws_hed.cell(row=row_idx, column=5).value or 'N').strip().upper()
                partial_yn = 'Y' if partial_raw in ('Y', 'YES', 'TRUE', '1') else 'N'

                if partial_yn == 'Y':
                    part_val = ws_hed.cell(row=row_idx, column=6).value
                    if part_val is None or part_val == '':
                        raise ValueError("Partial Qty (Lakhs) is required when Partial Allocation is 'Y'.")
                    pl = _coerce_decimal(part_val, "Partial Qty", quant=_BATCH_L_QUANTIZE, min_val=Decimal('0.00001'))
                    if pl > remaining_qty_l:
                        raise ValueError(f"Partial Qty ({pl} Lakhs) exceeds remaining quantity ({remaining_qty_l} Lakhs).")
                    pn = (pl * Decimal('100000')).quantize(_BATCH_N_QUANTIZE, rounding=ROUND_HALF_UP)
                    target_l, target_n = pl, pn
                else:
                    pl = pn = None
                    target_l, target_n = remaining_qty_l, remaining_qty_n

                bs_val = ws_hed.cell(row=row_idx, column=7).value
                if not bs_val:
                    raise ValueError("Batch Size (Lakhs) is required.")
                bsl = _coerce_decimal(bs_val, "Batch Size (Lakhs)", quant=_BATCH_L_QUANTIZE, min_val=Decimal('0.00001'))
                if bsl > target_l:
                    raise ValueError(f"Batch size ({bsl} Lakhs) cannot exceed total allocation quantity ({target_l} Lakhs).")
                bsn = (bsl * Decimal('100000')).quantize(_BATCH_N_QUANTIZE, rounding=ROUND_HALF_UP)

                start_no_raw = ws_hed.cell(row=row_idx, column=8).value
                start_no = int(start_no_raw) if start_no_raw not in (None, '') else None

                mfg_raw = str(ws_hed.cell(row=row_idx, column=9).value or '').strip()
                _y1, _m1, mfg_dt = _parse_month_any(mfg_raw, "Manufacturing Date")

                exp_raw = str(ws_hed.cell(row=row_idx, column=10).value or '').strip()
                _y2, _m2, exp_dt = _parse_month_any(exp_raw, "Expiry Date")

                if _ym_key(_y2, _m2) <= _ym_key(_y1, _m1):
                    raise ValueError(f"Expiry date ({exp_dt}) must be strictly after manufacturing date ({mfg_dt}).")

                allocations.append({
                    'ref_id': ref_id,
                    'row_idx': row_idx,
                    'customer': cust,
                    'order': order,
                    'line': line,
                    'product': product,
                    'partial_yn': partial_yn,
                    'partial_qty_l': pl,
                    'partial_qty_n': pn,
                    'batch_size_l': bsl,
                    'batch_size_n': bsn,
                    'batch_abbr': abbr,
                    'batch_start_no': start_no,
                    'mfg_dt': mfg_dt,
                    'exp_dt': exp_dt,
                    'target_l': target_l,
                    'target_n': target_n,
                })
            except Exception as e:
                self.errors.append(f"Batch Allocation Row {row_idx} ({ref_id}): {str(e)}")

        if not allocations and not self.errors:
            self.errors.append("No batch allocation records found in 'Batch_Allocation_Header' sheet.")

        if self.errors:
            return False, self.errors

        # Save in database
        try:
            with db_transaction.atomic():
                for alc in allocations:
                    line = TrnSlsOrdDtl1.objects.select_for_update().get(pk=alc['line'].pk)
                    locked_rem_l, locked_rem_n = batch_allocation_remaining_qty(line)
                    if locked_rem_l <= 0:
                        raise ValueError(f"Order line for '{alc['product'].prod_name}' was already completed.")

                    alloc_l = alc['partial_qty_l'] if alc['partial_yn'] == 'Y' else locked_rem_l
                    alloc_l = Decimal(str(alloc_l)).quantize(_BATCH_L_QUANTIZE)
                    if alloc_l > locked_rem_l:
                        raise ValueError(f"Allocation quantity ({alloc_l}) exceeds locked remaining quantity ({locked_rem_l}).")

                    bsn = alc['batch_size_n']
                    target_n = (alloc_l * Decimal('100000')).quantize(_BATCH_N_QUANTIZE, rounding=ROUND_HALF_UP)
                    count = int((target_n + bsn - 1) // bsn)

                    # Determine batch numbers
                    abbr = alc['batch_abbr']
                    if alc['batch_start_no']:
                        batch_from = alc['batch_start_no']
                    else:
                        existing = TrnBatchDtl.objects.filter(batch__batch_abbr=abbr).values_list('batch_no', flat=True)
                        max_seq = 0
                        for bn in existing:
                            m = re.fullmatch(rf'{re.escape(abbr)}(\d+)', bn or '')
                            if m:
                                max_seq = max(max_seq, int(m.group(1)))
                        batch_from = max_seq + 1
                    batch_to = batch_from + count - 1

                    # Check if custom batches exist in sheet 2
                    custom_batches = custom_batches_by_ref.get(alc['ref_id'], [])
                    if custom_batches:
                        lines_to_create = custom_batches
                    else:
                        allocated_n = [bsn] * (count - 1)
                        allocated_n.append(target_n - (bsn * (count - 1)))
                        lines_to_create = []
                        for offset, qn in enumerate(allocated_n):
                            seq = batch_from + offset
                            ql = (qn / Decimal('100000')).quantize(_BATCH_L_QUANTIZE)
                            bn = f"{abbr}{seq}"
                            lines_to_create.append({
                                'batch_no': bn,
                                'batch_qty_l': ql,
                                'batch_qty_n': qn,
                                'mfg_dt': alc['mfg_dt'],
                                'exp_dt': alc['exp_dt'],
                            })

                    # Check duplicates
                    batch_nos = [x['batch_no'] for x in lines_to_create]
                    if TrnBatchDtl.objects.filter(batch_no__in=batch_nos).exists():
                        raise ValueError(f"One or more generated batch numbers already exist: {batch_nos}.")

                    # Create TrnBatchHed
                    hed = TrnBatchHed.objects.create(
                        customer=alc['customer'],
                        order=alc['order'],
                        order_line=line,
                        product=alc['product'],
                        batch_size_l=alc['batch_size_l'],
                        batch_size_n=alc['batch_size_n'],
                        partial_yn=alc['partial_yn'],
                        partial_qty_l=alc['partial_qty_l'],
                        partial_qty_n=alc['partial_qty_n'],
                        batch_abbr=abbr,
                        batch_from=batch_from,
                        batch_to=batch_to,
                    )

                    for b_data in lines_to_create:
                        TrnBatchDtl.objects.create(
                            batch=hed,
                            batch_no=b_data['batch_no'],
                            batch_qty_l=b_data['batch_qty_l'],
                            batch_qty_n=b_data['batch_qty_n'],
                            mfg_dt=b_data.get('mfg_dt') or alc['mfg_dt'],
                            exp_dt=b_data.get('exp_dt') or alc['exp_dt'],
                            log_sheet_flg='N',
                        )
                        self.imported_batches += 1

                    # Update remaining qty on sales order line
                    new_rem = (locked_rem_l - alloc_l).quantize(_BATCH_L_QUANTIZE, rounding=ROUND_HALF_UP)
                    if new_rem < 0:
                        new_rem = Decimal('0').quantize(_BATCH_L_QUANTIZE)
                    line.remaining_qty = new_rem
                    line.is_completed = (new_rem == 0)
                    line.save(update_fields=['remaining_qty', 'is_completed'])
                    self.imported_headers += 1

            return True, [
                f"Successfully created {self.imported_headers} Batch Allocation runs generating {self.imported_batches} physical batches."
            ]
        except Exception as e:
            return False, [f"Database error during batch allocation import: {str(e)}"]


# =========================================================================
# 3. LOG SHEET EXCEL IMPORTER
# =========================================================================
class LogSheetExcelImporter:
    """
    Parses and imports Log Sheets from Excel.
    Expected sheet:
      - Log_Sheet_Records
    """

    def __init__(self, file_obj):
        self.wb = openpyxl.load_workbook(file_obj, data_only=True)
        self.errors = []
        self.imported_count = 0

    def run(self):
        if 'Log_Sheet_Records' not in self.wb.sheetnames:
            return False, ["Required sheet 'Log_Sheet_Records' not found in Excel workbook."]

        ws = self.wb['Log_Sheet_Records']
        log_rows = []

        for row_idx in range(5, ws.max_row + 1):
            ref_id = str(ws.cell(row=row_idx, column=1).value or '').strip()
            if not ref_id:
                continue

            try:
                gran_dt = _coerce_date(ws.cell(row=row_idx, column=2).value, "Granulation Date")
                if not gran_dt:
                    raise ValueError("Granulation Date is required.")
                if gran_dt > timezone.localdate():
                    raise ValueError(f"Granulation Date ({gran_dt}) cannot be in the future.")
                validate_transaction_in_open_fy(gran_dt)

                sec_name = str(ws.cell(row=row_idx, column=3).value or '').strip()
                if not sec_name:
                    raise ValueError("Section Name is required.")
                if not _granulation_section_key(sec_name):
                    raise ValueError(f"Section must be 'Granulation-I' or 'Granulation-II'. Found: '{sec_name}'.")
                section = MstSection.objects.filter(section_name__iexact=sec_name).first()
                if not section:
                    raise ValueError(f"Section '{sec_name}' not found in Section Master.")

                shift = str(ws.cell(row=row_idx, column=4).value or '').strip().capitalize()
                if shift not in (LOGSHEET_SHIFT_DAY, LOGSHEET_SHIFT_NIGHT):
                    raise ValueError(f"Shift must be 'Day' or 'Night'. Found: '{shift}'.")

                cust_name = str(ws.cell(row=row_idx, column=5).value or '').strip()
                if not cust_name:
                    raise ValueError("Customer Name is required.")
                cust = MstCust.objects.filter(cust_name__iexact=cust_name).first()
                if not cust:
                    cust = MstCust.objects.filter(short_name__iexact=cust_name).first()
                if not cust:
                    raise ValueError(f"Customer '{cust_name}' not found in Customer Master.")

                prod_name = str(ws.cell(row=row_idx, column=6).value or '').strip()
                if not prod_name:
                    raise ValueError("Product Name is required.")
                prod = MstProd.objects.filter(prod_name__iexact=prod_name).first()
                if not prod:
                    raise ValueError(f"Product '{prod_name}' not found in Product Master.")

                batch_no = str(ws.cell(row=row_idx, column=7).value or '').strip()
                if not batch_no:
                    raise ValueError("Batch Number is required.")
                batch_line = TrnBatchDtl.objects.select_related('batch', 'batch__customer', 'batch__product').filter(batch_no__iexact=batch_no).first()
                if not batch_line:
                    raise ValueError(f"Batch Number '{batch_no}' not found in Batch Allocation database.")

                if batch_line.batch.customer_id != cust.pk:
                    raise ValueError(f"Batch '{batch_no}' belongs to customer '{batch_line.batch.customer.cust_name}', not '{cust.cust_name}'.")
                if batch_line.batch.product_id != prod.pk:
                    raise ValueError(f"Batch '{batch_no}' belongs to product '{batch_line.batch.product.prod_name}', not '{prod.prod_name}'.")

                if batch_line.log_sheet_flg == 'Y':
                    raise ValueError(f"Batch '{batch_no}' is already fully logged.")

                slot = str(ws.cell(row=row_idx, column=8).value or 'S').strip().upper()
                layer = prod.tablet_layer or MstProd.LAYER_SINGLE

                if layer == MstProd.LAYER_SINGLE:
                    if slot != LOGSHEET_LAYER_SLOT_SINGLE:
                        raise ValueError("Single-layer products must use Layer Slot 'S'.")
                    if TrnLogSheet.objects.filter(batch_line=batch_line, layer_slot=LOGSHEET_LAYER_SLOT_SINGLE).exists():
                        raise ValueError(f"Batch '{batch_no}' is already logged on a log sheet.")
                elif layer == MstProd.LAYER_DOUBLE:
                    if slot not in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
                        raise ValueError("Double-layer products must use Layer Slot '1' or '2'.")
                    if TrnLogSheet.objects.filter(batch_line=batch_line, layer_slot=slot).exists():
                        raise ValueError(f"Colour slot '{slot}' is already logged for batch '{batch_no}'.")
                else:
                    raise ValueError("Unsupported product tablet layer configuration.")

                blend_dt = _coerce_date(ws.cell(row=row_idx, column=9).value, "Blending Date")

                log_rows.append({
                    'ref_id': ref_id,
                    'row_idx': row_idx,
                    'gran_dt': gran_dt,
                    'section': section,
                    'shift': shift,
                    'customer': cust,
                    'product': prod,
                    'batch_line': batch_line,
                    'slot': slot,
                    'blend_dt': blend_dt,
                    'layer': layer,
                })
            except Exception as e:
                self.errors.append(f"Log Sheet Row {row_idx} ({ref_id}): {str(e)}")

        if not log_rows and not self.errors:
            self.errors.append("No log sheet records found in 'Log_Sheet_Records' sheet.")

        if self.errors:
            return False, self.errors

        # Save to database
        try:
            with db_transaction.atomic():
                for item in log_rows:
                    locked_bl = TrnBatchDtl.objects.select_for_update().get(pk=item['batch_line'].pk)
                    if locked_bl.log_sheet_flg == 'Y':
                        raise ValueError(f"Batch '{locked_bl.batch_no}' was just completed by another transaction.")

                    TrnLogSheet.objects.create(
                        section=item['section'],
                        gran_dt=item['gran_dt'],
                        customer=item['customer'],
                        shift_id=item['shift'],
                        product=item['product'],
                        batch_line=locked_bl,
                        blend_dt=item['blend_dt'],
                        dpr_flg='N',
                        rm_disp_flg='N',
                        layer_slot=item['slot'],
                    )

                    # Update batch status
                    if item['layer'] == MstProd.LAYER_SINGLE:
                        locked_bl.log_sheet_flg = 'Y'
                    else:
                        h1 = TrnLogSheet.objects.filter(batch_line=locked_bl, layer_slot=LOGSHEET_LAYER_SLOT_FIRST).exists()
                        h2 = TrnLogSheet.objects.filter(batch_line=locked_bl, layer_slot=LOGSHEET_LAYER_SLOT_SECOND).exists()
                        locked_bl.log_sheet_flg = 'Y' if (h1 and h2) else 'N'

                    locked_bl.save(update_fields=['log_sheet_flg'])
                    self.imported_count += 1

            return True, [f"Successfully imported {self.imported_count} Granulation Log Sheet records."]
        except Exception as e:
            return False, [f"Database error during log sheet import: {str(e)}"]


# =========================================================================
# 4. RM DISPENSING EXCEL IMPORTER
# =========================================================================
class RMDispensingExcelImporter:
    """
    Parses and imports Raw Material Dispensing from Excel.
    Expected sheets:
      - RM_Dispensing_Header
      - RM_Dispensing_Items (optional if BOM spec exists and auto-populated, or explicit items)
    """
    def __init__(self, file_obj):
        self.wb = openpyxl.load_workbook(file_obj, data_only=True)
        self.errors = []
        self.imported_count = 0
        self.lines_count = 0

    def _effective_batch_sizes(self, ls: TrnLogSheet):
        bl = ls.batch_line
        if not bl:
            return Decimal('0'), Decimal('0')
        prod = getattr(ls, 'product', None) or getattr(bl.batch, 'product', None)
        layer = getattr(prod, 'tablet_layer', None) or MstProd.LAYER_SINGLE
        if layer == MstProd.LAYER_DOUBLE and ls.layer_slot in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
            n1, n2, l1, l2 = logsheet_split_batch_qty(bl.batch_qty_n, bl.batch_qty_l)
            if ls.layer_slot == LOGSHEET_LAYER_SLOT_FIRST:
                return Decimal(str(l1)), Decimal(str(n1))
            return Decimal(str(l2)), Decimal(str(n2))
        return Decimal(str(bl.batch_qty_l or 0)), Decimal(str(bl.batch_qty_n or 0))

    def _compute_logsheet_rm_disp_complete(self, logsheet_id: int, spec_id: int) -> bool:
        required_stage_ids = set(
            MstBomRmDtl.objects.filter(spec_id=spec_id)
            .values_list('stage_id', flat=True)
            .distinct()
        )
        if not required_stage_ids:
            return False
        recorded_stage_ids = set(
            TrnlssDtl.objects.filter(
                dispensing__batch_line_id=logsheet_id,
                dispensing__specification_id=spec_id,
            )
            .filter(models.Q(issue_qty__gt=0) | models.Q(issue_add_qty__gt=0))
            .values_list('stage_id', flat=True)
            .distinct()
        )
        return required_stage_ids.issubset(recorded_stage_ids)

    def run(self):
        if 'RM_Dispensing_Header' not in self.wb.sheetnames:
            self.errors.append("Required sheet 'RM_Dispensing_Header' not found in Excel workbook.")
            return False, self.errors

        ws_hed = self.wb['RM_Dispensing_Header']
        headers_by_ref = {}

        for row_idx in range(5, ws_hed.max_row + 1):
            if _is_row_blank(ws_hed, row_idx, 15):
                continue
            ref_id = str(ws_hed.cell(row=row_idx, column=1).value or '').strip()
            if not ref_id:
                self.errors.append(f"Dispensing Header Row {row_idx}: Dispensing_Reference_ID is required.")
                continue

            try:
                disp_dt = _coerce_date(ws_hed.cell(row=row_idx, column=2).value, "Dispensing Date")
                if not disp_dt:
                    raise ValueError("Dispensing Date is required.")
                if disp_dt > timezone.localdate():
                    raise ValueError("Dispensing Date cannot be in the future.")
                validate_transaction_in_open_fy(disp_dt)

                cust_name = str(ws_hed.cell(row=row_idx, column=3).value or '').strip()
                if not cust_name:
                    raise ValueError("Customer Name is required.")
                cust = MstCust.objects.filter(cust_name__iexact=cust_name).first() or MstCust.objects.filter(short_name__iexact=cust_name).first()
                if not cust:
                    raise ValueError(f"Customer '{cust_name}' not found in Customer Master.")

                prod_name = str(ws_hed.cell(row=row_idx, column=4).value or '').strip()
                if not prod_name:
                    raise ValueError("Product Name is required.")
                prod = MstProd.objects.filter(prod_name__iexact=prod_name).first()
                if not prod:
                    raise ValueError(f"Product '{prod_name}' not found in Product Master.")

                if not MstCustProd.objects.filter(customer=cust, product=prod).exists():
                    raise ValueError(f"Product '{prod.prod_name}' is not linked to customer '{cust.cust_name}'.")

                batch_no = str(ws_hed.cell(row=row_idx, column=5).value or '').strip()
                if not batch_no:
                    raise ValueError("Batch Number is required.")

                logsheet = TrnLogSheet.objects.select_related(
                    'customer', 'product', 'batch_line', 'batch_line__batch'
                ).filter(
                    customer=cust,
                    product=prod,
                    batch_line__batch_no=batch_no
                ).first()
                if not logsheet:
                    raise ValueError(f"Log Sheet for Batch '{batch_no}' not found for customer '{cust.cust_name}' and product '{prod.prod_name}'.")

                spec_raw = str(ws_hed.cell(row=row_idx, column=6).value or '').strip()
                spec = None
                if spec_raw:
                    spec = MstBomRmHed.objects.filter(customer=cust, product=prod, spec_name__iexact=spec_raw).first()
                    if not spec:
                        try:
                            spec = MstBomRmHed.objects.filter(customer=cust, product=prod, pk=int(spec_raw)).first()
                        except (ValueError, TypeError):
                            spec = None
                if not spec:
                    spec = MstBomRmHed.objects.filter(customer=cust, product=prod).order_by('-spec_id').first()
                if not spec:
                    raise ValueError(f"No BOM RM Specification found for customer '{cust.cust_name}' and product '{prod.prod_name}'.")

                machine_name = str(ws_hed.cell(row=row_idx, column=7).value or '').strip()
                if not machine_name:
                    raise ValueError("Machine Name is required.")
                machine = MstMachine.objects.filter(machine_name__iexact=machine_name).first()
                if not machine:
                    raise ValueError(f"Machine '{machine_name}' not found in Machine Master.")
                is_gran_machine = (
                    (machine.section and 'granulation' in machine.section.section_name.lower()) or
                    ('granul' in machine.machine_name.lower())
                )
                if not is_gran_machine:
                    raise ValueError(f"Machine '{machine.machine_name}' is not involved in granulation. Only granulation machines (e.g. RMG, PLM) are permitted.")

                lots_raw = ws_hed.cell(row=row_idx, column=8).value
                if lots_raw is None or str(lots_raw).strip() == '':
                    raise ValueError("No. of Lots is required.")
                try:
                    lot_no = int(lots_raw)
                    if lot_no < 1:
                        raise ValueError("No. of Lots must be at least 1.")
                except (ValueError, TypeError):
                    raise ValueError(f"Invalid No. of Lots: '{lots_raw}'.")

                disp_by = str(ws_hed.cell(row=row_idx, column=9).value or '').strip()
                if not disp_by:
                    raise ValueError("Dispensed By is required.")

                worker_name = str(ws_hed.cell(row=row_idx, column=10).value or '').strip()
                if not worker_name:
                    raise ValueError("Worker Name is required.")

                chk_by = str(ws_hed.cell(row=row_idx, column=11).value or '').strip() or None
                ver_by = str(ws_hed.cell(row=row_idx, column=12).value or '').strip() or None
                remarks = str(ws_hed.cell(row=row_idx, column=13).value or '').strip() or None

                batch_size_l, _ = self._effective_batch_sizes(logsheet)
                batch_size_l = Decimal(str(batch_size_l or 0)).quantize(_BATCH_L_QUANTIZE)

                headers_by_ref[ref_id] = {
                    'row_idx': row_idx,
                    'dispensing_dt': disp_dt,
                    'customer': cust,
                    'product': prod,
                    'logsheet': logsheet,
                    'specification': spec,
                    'machine': machine,
                    'lot_no': lot_no,
                    'dispensed_by': disp_by,
                    'worker_name': worker_name,
                    'checked_by': chk_by,
                    'verified_by': ver_by,
                    'remarks': remarks,
                    'batch_size_l': batch_size_l,
                    'items': [],
                }
            except Exception as e:
                self.errors.append(f"Dispensing Header Row {row_idx} ({ref_id}): {str(e)}")

        if not headers_by_ref and not self.errors:
            self.errors.append("No dispensing header records found in 'RM_Dispensing_Header' sheet.")

        # Parse RM_Dispensing_Items if present
        has_items_sheet = 'RM_Dispensing_Items' in self.wb.sheetnames
        items_by_ref = defaultdict(list)
        if has_items_sheet:
            ws_dtl = self.wb['RM_Dispensing_Items']
            for row_idx in range(5, ws_dtl.max_row + 1):
                if _is_row_blank(ws_dtl, row_idx, 8):
                    continue
                ref_id = str(ws_dtl.cell(row=row_idx, column=1).value or '').strip()
                if not ref_id:
                    self.errors.append(f"Dispensing Items Row {row_idx}: Dispensing_Reference_ID is required.")
                    continue
                if ref_id not in headers_by_ref:
                    self.errors.append(f"Dispensing Items Row {row_idx}: Dispensing_Reference_ID '{ref_id}' not found in RM_Dispensing_Header.")
                    continue

                try:
                    hed_ctx = headers_by_ref[ref_id]
                    stage_name = str(ws_dtl.cell(row=row_idx, column=2).value or '').strip()
                    if not stage_name:
                        raise ValueError("Stage Name is required.")
                    stage = MstPdnStage.objects.filter(stage_name__iexact=stage_name).first()
                    if not stage:
                        raise ValueError(f"Stage '{stage_name}' not found in Production Stage Master.")

                    item_name = str(ws_dtl.cell(row=row_idx, column=3).value or '').strip()
                    if not item_name:
                        raise ValueError("Item Name is required.")
                    item = MstItem.objects.filter(item_name__iexact=item_name).first()
                    if not item:
                        raise ValueError(f"Item '{item_name}' not found in Item Master.")

                    spec = hed_ctx['specification']
                    bom_entry = MstBomRmDtl.objects.filter(spec=spec, stage=stage, item=item).first()
                    if not bom_entry:
                        raise ValueError(f"Stage '{stage.stage_name}' + Item '{item.item_name}' is not part of BOM specification '{spec.spec_name}'.")

                    add_qty = _coerce_decimal(ws_dtl.cell(row=row_idx, column=4).value, "Additional Qty", quant=_RM_QTY_QUANTIZE, min_val=Decimal('0'))

                    issue_dt = _coerce_date(ws_dtl.cell(row=row_idx, column=5).value, "Issue Date")
                    if not issue_dt:
                        issue_dt = hed_ctx['dispensing_dt']

                    line_remarks = str(ws_dtl.cell(row=row_idx, column=6).value or '').strip() or None
                    if line_remarks and len(line_remarks) > 20:
                        raise ValueError("Remarks must be 20 characters or fewer.")

                    if spec.batch_size is None or Decimal(str(spec.batch_size)) <= 0:
                        raise ValueError("Invalid BOM batch size on specification.")
                    qty_per_lakh = (Decimal(str(bom_entry.qty)) / Decimal(str(spec.batch_size)))
                    std_issue_qty = (qty_per_lakh * hed_ctx['batch_size_l']).quantize(_RM_QTY_QUANTIZE, rounding=ROUND_HALF_UP)

                    items_by_ref[ref_id].append({
                        'stage': stage,
                        'item': item,
                        'qty_per_lakh': qty_per_lakh,
                        'issue_qty': std_issue_qty,
                        'issue_add_qty': add_qty,
                        'issue_date': issue_dt,
                        'remarks': line_remarks,
                    })
                except Exception as e:
                    self.errors.append(f"Dispensing Items Row {row_idx} ({ref_id}): {str(e)}")

        # Distribute items or auto-populate from BOM specification
        for ref_id, hed_ctx in headers_by_ref.items():
            if items_by_ref[ref_id]:
                hed_ctx['items'] = items_by_ref[ref_id]
            else:
                # Auto-populate all BOM items from specification for this batch size
                spec = hed_ctx['specification']
                bom_items = MstBomRmDtl.objects.filter(spec=spec).select_related('stage', 'item').order_by('dtl_id')
                for b_it in bom_items:
                    qty_per_lakh = (Decimal(str(b_it.qty)) / Decimal(str(spec.batch_size)))
                    std_issue_qty = (qty_per_lakh * hed_ctx['batch_size_l']).quantize(_RM_QTY_QUANTIZE, rounding=ROUND_HALF_UP)
                    hed_ctx['items'].append({
                        'stage': b_it.stage,
                        'item': b_it.item,
                        'qty_per_lakh': qty_per_lakh,
                        'issue_qty': std_issue_qty,
                        'issue_add_qty': Decimal('0.000'),
                        'issue_date': hed_ctx['dispensing_dt'],
                        'remarks': None,
                    })

        if self.errors:
            return False, self.errors

        # Save to database
        try:
            with db_transaction.atomic():
                for ref_id, hed_ctx in headers_by_ref.items():
                    hed = TrnlssHed.objects.create(
                        dispensing_dt=hed_ctx['dispensing_dt'],
                        customer=hed_ctx['customer'],
                        product=hed_ctx['product'],
                        batch_line=hed_ctx['logsheet'],
                        specification=hed_ctx['specification'],
                        machine=hed_ctx['machine'],
                        lot_no=hed_ctx['lot_no'],
                        dispensed_by=hed_ctx['dispensed_by'],
                        worker_name=hed_ctx['worker_name'],
                        checked_by=hed_ctx['checked_by'],
                        verified_by=hed_ctx['verified_by'],
                        remarks=hed_ctx['remarks'],
                    )
                    for ln in hed_ctx['items']:
                        TrnlssDtl.objects.create(
                            dispensing=hed,
                            stage=ln['stage'],
                            item=ln['item'],
                            qty_per_lakh=ln['qty_per_lakh'],
                            issue_qty=ln['issue_qty'],
                            issue_add_qty=ln['issue_add_qty'],
                            issue_date=ln['issue_date'],
                            remarks=ln['remarks'],
                        )
                        self.lines_count += 1

                    # Update completion flag
                    is_complete = self._compute_logsheet_rm_disp_complete(
                        hed_ctx['logsheet'].pk,
                        hed_ctx['specification'].pk,
                    )
                    TrnLogSheet.objects.filter(pk=hed_ctx['logsheet'].pk).update(
                        rm_disp_flg='Y' if is_complete else 'N'
                    )

                    # Post to inventory
                    hed_fresh = TrnlssHed.objects.prefetch_related(
                        'lines__item',
                        'lines__item__item_category',
                    ).get(pk=hed.pk)
                    post_rm_dispensing_to_inventory(hed_fresh)
                    self.imported_count += 1

            return True, [
                f"Successfully imported {self.imported_count} RM Dispensing entries with {self.lines_count} BOM item lines.",
                "Inventory ledger updated and log sheet completion status verified.",
            ]
        except Exception as e:
            return False, [f"Database error during RM Dispensing import: {str(e)}"]
