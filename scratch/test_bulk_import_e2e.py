import os
import sys
import datetime
from decimal import Decimal

# Ensure project and venv libraries are available
BASE_DIR = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, BASE_DIR)
venv_site = os.path.join(BASE_DIR, '.venv', 'Lib', 'site-packages')
if os.path.exists(venv_site):
    sys.path.insert(0, venv_site)

os.environ['DJANGO_SETTINGS_MODULE'] = 'backend.settings'

import django
from django.conf import settings

# Route to sqlite memory database so we do not need MySQL running during test
settings.DATABASES['default'] = {
    'ENGINE': 'django.db.backends.sqlite3',
    'NAME': ':memory:',
}

django.setup()

from django.core.management import call_command
from django.urls import reverse
from transactions.excel_import import (
    SalesOrderExcelImporter,
    BatchAllocationExcelImporter,
    LogSheetExcelImporter,
)
from masters.models import (
    MstCust,
    MstProd,
    MstProdCat,
    MstUom,
    MstItemType,
    MstCustProd,
    MstPkgStyle,
    MstDepartment,
    MstSection,
    MstState,
    FinancialYear,
)
from transactions.models import (
    TrnSlsOrdHed,
    TrnSlsOrdDtl1,
    TrnSlsOrdDtl2,
    TrnBatchHed,
    TrnBatchDtl,
    TrnLogSheet,
)

def run_e2e_verification():
    print("=== Step 1: Verify URL Reversing ===")
    url_names = [
        'transactions:sales_order_bulk_import',
        'transactions:sales_order_template_download',
        'transactions:batch_allocation_bulk_import',
        'transactions:batch_allocation_template_download',
        'transactions:log_sheet_bulk_import',
        'transactions:log_sheet_template_download',
    ]
    for name in url_names:
        url = reverse(name)
        print(f"  [OK] {name} -> {url}")

    print("\n=== Step 2: Migrate In-Memory DB ===")
    call_command('migrate', verbosity=0)
    print("  [OK] Database schema initialized.")

    print("\n=== Step 3: Populate Mock Master Data ===")
    # 1. State
    st_mh = MstState.objects.create(state_name='Maharashtra', gst_code='27')
    st_gj = MstState.objects.create(state_name='Gujarat', gst_code='24')
    st_hp = MstState.objects.create(state_name='Himachal Pradesh', gst_code='02')

    # 2. Financial Year (2026-27 for 2026-05 transactions)
    fy = FinancialYear.objects.create(
        fy_start_year=2026,
        fy_end_year=2027,
        fy_display='2026-27',
        start_date=datetime.date(2026, 4, 1),
        end_date=datetime.date(2027, 3, 31),
        is_current=True,
        is_open=True,
        is_closed=False,
    )

    # 3. Customers
    c_sun = MstCust.objects.create(cust_name='Sun Pharma Laboratories Ltd', short_name='SUNP', address='Ankleshwar, Gujarat', state=st_gj, gst_no='24AAACS1234A1Z5')
    c_cip = MstCust.objects.create(cust_name='Cipla Limited', short_name='CIPL', address='Kurkumbh, Maharashtra', state=st_mh, gst_no='27AAACC4567B1Z2')
    c_abb = MstCust.objects.create(cust_name='Abbott Healthcare Pvt Ltd', short_name='ABBT', address='Baddi, HP', state=st_hp, gst_no='02AAACA7890C1Z9')

    # 4. Product Categories, Types, UOM
    cat = MstProdCat.objects.create(prod_cat_id='TB', prod_cat_name='Tablets')
    uom = MstUom.objects.create(uom_name='Tablet')
    item_type = MstItemType.objects.create(item_category=cat, item_type_name='Finished Goods')

    p_para = MstProd.objects.create(prod_name='Paracetamol Tablets IP 500mg', generic_name='Paracetamol IP 500mg', prod_type=item_type, prod_category=cat, uom=uom, tablet_layer='Single', hsn_code='30049099')
    p_glim = MstProd.objects.create(prod_name='Glimepiride & Metformin HCl Bilayer Tablets 1mg/500mg', generic_name='Glimepiride 1mg + Metformin 500mg', prod_type=item_type, prod_category=cat, uom=uom, tablet_layer='Double', hsn_code='30049099')
    p_amox = MstProd.objects.create(prod_name='Amoxicillin & Potassium Clavulanate Tablets IP 625mg', generic_name='Amoxicillin 500mg + Clavulanate 125mg', prod_type=item_type, prod_category=cat, uom=uom, tablet_layer='Single', hsn_code='30041010')
    p_telm = MstProd.objects.create(prod_name='Telmisartan & Amlodipine Bilayer Tablets 40mg/5mg', generic_name='Telmisartan 40mg + Amlodipine 5mg', prod_type=item_type, prod_category=cat, uom=uom, tablet_layer='Double', hsn_code='30049099')
    p_metf = MstProd.objects.create(prod_name='Metformin Hydrochloride Prolonged-Release Tablets IP 500mg', generic_name='Metformin PR 500mg', prod_type=item_type, prod_category=cat, uom=uom, tablet_layer='Single', hsn_code='30049099')

    # 5. CustProd abbreviations
    MstCustProd.objects.create(customer=c_sun, product=p_para, batch_abbr='PAR')
    MstCustProd.objects.create(customer=c_sun, product=p_glim, batch_abbr='GLM')
    MstCustProd.objects.create(customer=c_cip, product=p_amox, batch_abbr='AMX')
    MstCustProd.objects.create(customer=c_cip, product=p_telm, batch_abbr='TEL')
    MstCustProd.objects.create(customer=c_abb, product=p_metf, batch_abbr='MET')

    # 6. Package styles
    MstPkgStyle.objects.create(pkg_style_name='10x10 Tablets Blister Pack', pkg_style_value=100, pkg_type=item_type)
    MstPkgStyle.objects.create(pkg_style_name='1x10 Tablets Alu-Alu Pack', pkg_style_value=10, pkg_type=item_type)
    MstPkgStyle.objects.create(pkg_style_name='10x14 Tablets Strip Pack', pkg_style_value=140, pkg_type=item_type)
    MstPkgStyle.objects.create(pkg_style_name='1000 Tablets HDPE Container', pkg_style_value=1000, pkg_type=item_type)
    MstPkgStyle.objects.create(pkg_style_name='500 Tablets Bulk Jar', pkg_style_value=500, pkg_type=item_type)

    # 7. Department & Sections
    dept = MstDepartment.objects.create(dept_name='Production')
    sec1 = MstSection.objects.create(section_name='Granulation-I', department=dept)
    sec2 = MstSection.objects.create(section_name='Granulation-II', department=dept)
    print("  [OK] Master data populated matching template sample references.")

    print("\n=== Step 4: Test Sales Order Bulk Import ===")
    so_file_path = os.path.join(BASE_DIR, 'import_templates', 'Sales_Order_Import_Template.xlsx')
    with open(so_file_path, 'rb') as f:
        so_importer = SalesOrderExcelImporter(f)
        ok, msgs = so_importer.run()
    print(f"  Sales Order import result: ok={ok}")
    for m in msgs:
        print(f"    - {m}")
    assert ok, f"Sales Order import should succeed: {msgs}"
    
    so_heads = TrnSlsOrdHed.objects.all()
    assert so_heads.count() == 3, f"Expected 3 order headers, got {so_heads.count()}"
    sun_order = TrnSlsOrdHed.objects.get(cust_ord_id='PO-SUN-9901')
    assert sun_order.customer == c_sun
    sun_lines = TrnSlsOrdDtl1.objects.filter(order=sun_order)
    assert sun_lines.count() == 2, f"Expected 2 lines for Sun order, got {sun_lines.count()}"
    print(f"  [VERIFIED] 3 Sales Orders imported. Sun Order lines: {sun_lines.count()}.")

    print("\n=== Step 5: Test Batch Allocation Bulk Import ===")
    ba_file_path = os.path.join(BASE_DIR, 'import_templates', 'Batch_Allocation_Import_Template.xlsx')
    with open(ba_file_path, 'rb') as f:
        ba_importer = BatchAllocationExcelImporter(f)
        ok, msgs = ba_importer.run()
    print(f"  Batch Allocation import result: ok={ok}")
    for m in msgs:
        print(f"    - {m}")
    assert ok, f"Batch Allocation import should succeed: {msgs}"

    ba_heads = TrnBatchHed.objects.all()
    assert ba_heads.count() == 3, f"Expected 3 batch headers, got {ba_heads.count()}"
    b101 = TrnBatchDtl.objects.filter(batch_no='PAR101').first()
    assert b101 is not None, "PAR101 should exist"
    b_glm201 = TrnBatchDtl.objects.filter(batch_no='GLM201').first()
    assert b_glm201 is not None, "GLM201 should exist"
    print(f"  [VERIFIED] Batch Allocations saved headers={ba_heads.count()} and batches PAR101, GLM201, etc.")

    print("\n=== Step 6: Test Log Sheet Bulk Import ===")
    ls_file_path = os.path.join(BASE_DIR, 'import_templates', 'Log_Sheet_Import_Template.xlsx')
    with open(ls_file_path, 'rb') as f:
        ls_importer = LogSheetExcelImporter(f)
        ok, msgs = ls_importer.run()
    print(f"  Log Sheet import result: ok={ok}")
    for m in msgs:
        print(f"    - {m}")
    assert ok, f"Log Sheet import should succeed: {msgs}"

    ls_records = TrnLogSheet.objects.all()
    assert ls_records.count() == 5, f"Expected 5 log sheet records, got {ls_records.count()}"
    ls_par101 = TrnLogSheet.objects.filter(batch_line=b101).first()
    assert ls_par101 is not None
    assert ls_par101.layer_slot == 'S'
    b101.refresh_from_db()
    assert b101.log_sheet_flg == 'Y'

    # Check bilayer GLM201 has both slots 1 and 2
    glm_slots = set(TrnLogSheet.objects.filter(batch_line=b_glm201).values_list('layer_slot', flat=True))
    assert glm_slots == {'1', '2'}, f"Expected slots {{'1', '2'}}, got {glm_slots}"
    b_glm201.refresh_from_db()
    assert b_glm201.log_sheet_flg == 'Y'
    print(f"  [VERIFIED] 5 Log Sheets saved. Bilayer GLM201 completed with slots {glm_slots}.")

    print("\n=== Step 7: Test Duplicate & Constraint Validations ===")
    # Re-importing same Sales Order must catch duplicate PO number
    with open(so_file_path, 'rb') as f:
        so_importer2 = SalesOrderExcelImporter(f)
        ok2, msgs2 = so_importer2.run()
    assert not ok2, "Duplicate PO re-import must fail gracefully"
    print(f"  [VERIFIED] Duplicate PO correctly rejected: {msgs2[0]}")

    print("\nALL BULK IMPORT AND VALIDATION CHECKS PASSED PERFECTLY!")

if __name__ == '__main__':
    run_e2e_verification()
