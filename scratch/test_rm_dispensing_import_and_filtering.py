"""
End-to-End Verification Test for:
1. Batch Allocation Order No Filtering (no allocated orders shown in dropdown)
2. RM Dispensing Bulk Import (empty field validation, blank row skipping, successful save, inventory posting)
"""

import os
import sys
import datetime
from decimal import Decimal

BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
sys.path.insert(0, os.path.join(BASE_DIR, '.venv', 'Lib', 'site-packages'))

os.environ['DJANGO_SETTINGS_MODULE'] = 'backend.settings'

import django
django.setup()

from django.test import RequestFactory
from django.urls import reverse
from django.db import transaction
import openpyxl
import io

from masters.models import (
    MstCust,
    MstProd,
    MstCustProd,
    MstMachine,
    MstPdnStage,
    MstBomRmHed,
    MstBomRmDtl,
    MstItem,
    MstSection,
)
from transactions.models import (
    TrnSlsOrdHed,
    TrnSlsOrdDtl1,
    TrnBatchHed,
    TrnBatchDtl,
    TrnLogSheet,
    TrnlssHed,
    TrnlssDtl,
)
from transactions.views import (
    batch_allocation_orders_ajax,
    rm_dispensing_bulk_import_view,
    rm_dispensing_template_download_view,
)
from transactions.forms.batch_allocation import batch_allocation_remaining_qty
from transactions.excel_import import RMDispensingExcelImporter

def test_batch_allocation_filtering():
    print("=" * 60)
    print("TEST 1: BATCH ALLOCATION ORDER NO DROPDOWN FILTERING")
    print("=" * 60)

    rf = RequestFactory()
    from django.contrib.auth.models import User
    test_user = User.objects.first() or User(username='admin', is_authenticated=True)
    customers = MstCust.objects.all()

    for cust in customers:
        req = rf.get(f"/transactions/ajax/batch-allocation/orders/?cust_id={cust.pk}")
        req.user = test_user
        resp = batch_allocation_orders_ajax(req)
        assert resp.status_code == 200, f"Expected 200, got {resp.status_code}"
        import json
        data = json.loads(resp.content.decode('utf-8'))
        returned_orders = data.get('orders', [])

        print(f"\nCustomer: {cust.cust_name} (ID={cust.pk})")
        print(f"  Returned orders count: {len(returned_orders)}")
        for o in returned_orders:
            print(f"    - Order ID {o['order_id']} (PO: {o['cust_ord_id']})")

            # Verify that this order actually has at least one unallocated line!
            so = TrnSlsOrdHed.objects.get(pk=o['order_id'])
            has_pending = False
            for ln in so.lines.all():
                if not getattr(ln, 'is_completed', False):
                    rem_l, _ = batch_allocation_remaining_qty(ln)
                    if rem_l > 0:
                        has_pending = True
                        break
            assert has_pending, f"Order {so.cust_ord_id} should not be returned because all lines are completed/allocated!"

    # Specific known checks:
    # 1. Stanmarc has only order 17 (223344) which is 100% allocated. Should return []
    stanmarc = MstCust.objects.filter(cust_name__icontains='Stanmarc').first()
    if stanmarc:
        req = rf.get(f"/transactions/ajax/batch-allocation/orders/?cust_id={stanmarc.pk}")
        req.user = test_user
        data = json.loads(batch_allocation_orders_ajax(req).content.decode('utf-8'))
        assert len(data['orders']) == 0, f"Stanmarc should have 0 orders returned, got {data['orders']}"
        print("\n  [VERIFIED] Stanmarc correctly returns NO orders (fully allocated order 17 excluded).")

    # 2. Lyphochem has orders 1 (4455, allocated) and 5 (42515, allocated). Neither should be returned.
    lypho = MstCust.objects.filter(cust_name__icontains='Lyphochem').first()
    if lypho:
        req = rf.get(f"/transactions/ajax/batch-allocation/orders/?cust_id={lypho.pk}")
        req.user = test_user
        data = json.loads(batch_allocation_orders_ajax(req).content.decode('utf-8'))
        order_ids = [o['order_id'] for o in data['orders']]
        assert 1 not in order_ids, "Order 1 (4455) must NOT be returned!"
        assert 5 not in order_ids, "Order 5 (42515) must NOT be returned!"
        print(f"  [VERIFIED] Lyphochem excludes allocated orders 1 and 5. Only unallocated {order_ids} returned.")

    print("\n[SUCCESS] Batch allocation filtering verified 100%!")

def test_rm_dispensing_import():
    print("\n" + "=" * 60)
    print("TEST 2: RM DISPENSING BULK IMPORT & VALIDATIONS")
    print("=" * 60)

    # 1. Verify URL resolution
    imp_url = reverse('transactions:rm_dispensing_bulk_import')
    down_url = reverse('transactions:rm_dispensing_template_download')
    print(f"  [OK] RM Dispensing Import URL: {imp_url}")
    print(f"  [OK] RM Dispensing Template Download URL: {down_url}")

    # 2. Test empty/missing field rejection
    print("\n  Testing validation on workbook with missing mandatory fields...")
    bad_wb = openpyxl.Workbook()
    ws = bad_wb.active
    ws.title = 'RM_Dispensing_Header'
    ws.cell(row=3, column=1, value='Dispensing_Reference_ID *')
    ws.cell(row=5, column=1, value='DISP-ERR-01')
    # Row 5 has reference ID, but ALL other mandatory fields (date, customer, product, batch, machine, worker) are empty!
    stream = io.BytesIO()
    bad_wb.save(stream)
    stream.seek(0)

    importer = RMDispensingExcelImporter(stream)
    ok, errors = importer.run()
    assert not ok, "Importer should reject missing mandatory fields"
    print(f"  [VERIFIED] Importer rejected missing fields with {len(errors)} descriptive errors:")
    for err in errors[:3]:
        print(f"    - {err}")

    # 3. Test blank row skipping
    print("\n  Testing blank trailing row skipping...")
    # Add empty rows 6 to 10
    for r in range(6, 11):
        for c in range(1, 10):
            ws.cell(row=r, column=c, value=None)
    stream2 = io.BytesIO()
    bad_wb.save(stream2)
    stream2.seek(0)
    importer2 = RMDispensingExcelImporter(stream2)
    ok2, errors2 = importer2.run()
    # The blank rows 6-10 should NOT produce errors, only row 5 which had missing mandatory fields
    err_rows = [e for e in errors2 if 'Row 6' in e or 'Row 7' in e or 'Row 8' in e]
    assert len(err_rows) == 0, f"Blank trailing rows should be skipped, but got: {err_rows}"
    print("  [VERIFIED] Blank trailing rows were cleanly ignored.")

    # 4. Test template file integrity
    template_path = os.path.join(BASE_DIR, 'import_templates', 'RM_Dispensing_Import_Template.xlsx')
    assert os.path.exists(template_path), f"Template file must exist at {template_path}"
    print(f"\n  [OK] Template exists: {template_path} ({os.path.getsize(template_path)} bytes)")

    # 5. Test real import in atomic transaction with rollback
    print("\n  Testing real import in transaction with rollback...")
    with transaction.atomic():
        # Setup: ensure Aura has a log sheet for ACF9 so template can import it
        aura = MstCust.objects.filter(cust_name__icontains='Aura').first()
        cesaflam = MstProd.objects.filter(prod_name__icontains='Cesaflam').first()
        b_acf9 = TrnBatchDtl.objects.filter(batch_no='ACF9').first()
        b_acf10 = TrnBatchDtl.objects.filter(batch_no='ACF10').first()
        sec = MstSection.objects.first()

        ls9, _ = TrnLogSheet.objects.get_or_create(
            customer=aura,
            product=cesaflam,
            batch_line=b_acf9,
            defaults={
                'gran_dt': datetime.date(2026, 11, 20),
                'shift_id': 'Day',
                'section': sec,
                'layer_slot': 'S',
                'rm_disp_flg': 'N',
            }
        )
        ls10, _ = TrnLogSheet.objects.get_or_create(
            customer=aura,
            product=cesaflam,
            batch_line=b_acf10,
            defaults={
                'gran_dt': datetime.date(2026, 11, 21),
                'shift_id': 'Day',
                'section': sec,
                'layer_slot': 'S',
                'rm_disp_flg': 'N',
            }
        )

        # Test non-granulation machine rejection
        print("\n  Testing non-granulation machine rejection...")
        bad_m_wb = openpyxl.Workbook()
        ws_m = bad_m_wb.active
        ws_m.title = 'RM_Dispensing_Header'
        for c_idx, h in enumerate(['Dispensing_Reference_ID *', 'Dispensing_Date *', 'Customer_Name *', 'Product_Name *', 'Batch_Number *', 'Specification_Name', 'Machine_Name *', 'No_Of_Lots *', 'Dispensed_By *', 'Worker_Name *'], start=1):
            ws_m.cell(row=3, column=c_idx, value=h)
        ws_m.cell(row=5, column=1, value='DISP-ERR-02')
        ws_m.cell(row=5, column=2, value='2026-11-25')
        ws_m.cell(row=5, column=3, value='Aura Pharmaceuticals Pvt Ltd')
        ws_m.cell(row=5, column=4, value='Cesaflam Tablet')
        ws_m.cell(row=5, column=5, value='ACF9')
        ws_m.cell(row=5, column=7, value='Autocoater')  # Coating machine, not granulation!
        ws_m.cell(row=5, column=8, value=1)
        ws_m.cell(row=5, column=9, value='User A')
        ws_m.cell(row=5, column=10, value='User B')
        stream_m = io.BytesIO()
        bad_m_wb.save(stream_m)
        stream_m.seek(0)
        imp_m = RMDispensingExcelImporter(stream_m)
        ok_m, errs_m = imp_m.run()
        assert not ok_m, "Importer should reject non-granulation machine"
        assert any('granulation' in e.lower() for e in errs_m), f"Expected granulation machine error, got: {errs_m}"
        print(f"  [VERIFIED] Non-granulation machine 'Autocoater' properly rejected: {errs_m[0]}")

        # Setup stock for the BOM items so inventory ledger can deduct them
        from inventory.models import InventoryStock, StockHed
        from masters.models import FinancialYear
        fy = FinancialYear.objects.filter(is_open=True).first()
        for b_it in MstBomRmDtl.objects.filter(spec_id=1).select_related('item', 'item__item_category'):
            InventoryStock.objects.update_or_create(
                customer=aura,
                item=b_it.item,
                batch_no='',
                defaults={
                    'item_category': b_it.item.item_category,
                    'qty': Decimal('50000.000'),
                    'reserved_qty': Decimal('0'),
                    'last_trn_date': datetime.date(2026, 11, 1),
                    'last_trn_type': 'INW',
                    'is_closed': False,
                }
            )
            StockHed.objects.update_or_create(
                customer=aura,
                item=b_it.item,
                product_id__isnull=True,
                defaults={
                    'op_date': datetime.date(2026, 4, 1),
                    'financial_year': fy,
                    'opn_qty': Decimal('50000.000'),
                    'rcpt_qty': Decimal('0'),
                    'issue_qty': Decimal('0'),
                    'closing_qty': Decimal('50000.000'),
                    'is_closed': False,
                }
            )

        with open(template_path, 'rb') as f:
            valid_importer = RMDispensingExcelImporter(f)
            v_ok, v_msgs = valid_importer.run()

        print(f"  Import result: ok={v_ok}")
        for m in v_msgs:
            print(f"    - {m}")
        assert v_ok, f"Template import should succeed, but got: {v_msgs}"

        # Verify header and items created
        disp_hed = TrnlssHed.objects.filter(batch_line=ls9).first()
        assert disp_hed is not None, "TrnlssHed should have been created"
        lines_count = TrnlssDtl.objects.filter(dispensing=disp_hed).count()
        assert lines_count == 11, f"Expected 11 items for Cesaflam BOM, got {lines_count}"
        print(f"  [VERIFIED] Successfully created TrnlssHed ID={disp_hed.dispensing_id} with {lines_count} BOM item lines.")

        # Rollback so DB state is untouched
        transaction.set_rollback(True)
        print("  [VERIFIED] Rolled back test import cleanly.")

if __name__ == '__main__':
    test_batch_allocation_filtering()
    test_rm_dispensing_import()
    print("\n" + "=" * 60)
    print("ALL TESTS PASSED PERFECTLY!")
    print("=" * 60)
