"""
Generator for RM_Dispensing_Import_Template.xlsx
Creates standard bulk import template for Raw Material Dispensing in PharmaERP.
"""

import os
import sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), '.venv', 'Lib', 'site-packages'))

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter

OUTPUT_DIR = os.path.join(os.getcwd(), 'import_templates')
os.makedirs(OUTPUT_DIR, exist_ok=True)

# Styling Definitions
FONT_TITLE = Font(name='Segoe UI', size=13, bold=True, color='FFFFFF')
FONT_SUBTITLE = Font(name='Segoe UI', size=9, italic=True, color='E0E7FF')
FONT_COL_HEADER = Font(name='Segoe UI', size=10, bold=True, color='FFFFFF')
FONT_DATA = Font(name='Segoe UI', size=10, color='1E293B')
FONT_DATA_BOLD = Font(name='Segoe UI', size=10, bold=True, color='1E293B')
FONT_DATA_CALC = Font(name='Segoe UI', size=10, color='581C87', bold=True)
FONT_DATA_AUTO = Font(name='Segoe UI', size=10, color='78350F')
FONT_DATA_SYS = Font(name='Segoe UI', size=10, color='334155', italic=True)

FONT_SECTION_HDR = Font(name='Segoe UI', size=11, bold=True, color='1E3A8A')
FONT_INSTR_BOLD = Font(name='Segoe UI', size=10, bold=True, color='0F172A')
FONT_INSTR_TEXT = Font(name='Segoe UI', size=10, color='334155')

FILL_BANNER = PatternFill(start_color='1E3A8A', end_color='1E3A8A', fill_type='solid')      # Dark Navy
FILL_REQ = PatternFill(start_color='1D4ED8', end_color='1D4ED8', fill_type='solid')         # Blue (Required)
FILL_OPT = PatternFill(start_color='0284C7', end_color='0284C7', fill_type='solid')         # Sky Blue (Optional)
FILL_CALC = PatternFill(start_color='7C3AED', end_color='7C3AED', fill_type='solid')        # Purple (Calculated)
FILL_AUTO = PatternFill(start_color='D97706', end_color='D97706', fill_type='solid')        # Amber (Master Retrieved)
FILL_SYS = PatternFill(start_color='475569', end_color='475569', fill_type='solid')         # Slate (System Internal)

FILL_DATA_CALC = PatternFill(start_color='F5F3FF', end_color='F5F3FF', fill_type='solid')   # Light Lavender
FILL_DATA_AUTO = PatternFill(start_color='FFFBEB', end_color='FFFBEB', fill_type='solid')   # Light Amber
FILL_DATA_SYS = PatternFill(start_color='F8FAFC', end_color='F8FAFC', fill_type='solid')    # Light Slate
FILL_ZEBRA = PatternFill(start_color='F8FAFC', end_color='F8FAFC', fill_type='solid')       # Subtle zebra
FILL_REF_HDR = PatternFill(start_color='0F766E', end_color='0F766E', fill_type='solid')     # Teal for Ref sheets
FILL_CARD_HDR = PatternFill(start_color='E2E8F0', end_color='E2E8F0', fill_type='solid')    # Light grey section

BORDER_THIN = Border(
    left=Side(style='thin', color='CBD5E1'),
    right=Side(style='thin', color='CBD5E1'),
    top=Side(style='thin', color='CBD5E1'),
    bottom=Side(style='thin', color='CBD5E1'),
)
BORDER_HEADER = Border(
    left=Side(style='thin', color='94A3B8'),
    right=Side(style='thin', color='94A3B8'),
    top=Side(style='medium', color='1E293B'),
    bottom=Side(style='medium', color='1E293B'),
)

ALIGN_CENTER = Alignment(horizontal='center', vertical='center', wrap_text=True)
ALIGN_LEFT = Alignment(horizontal='left', vertical='center', wrap_text=True)
ALIGN_RIGHT = Alignment(horizontal='right', vertical='center')
ALIGN_BANNER = Alignment(horizontal='left', vertical='center', indent=1)

FMT_DATE = 'YYYY-MM-DD'
FMT_QTY_3DEC = '#,##0.000'
FMT_QTY_5DEC = '#,##0.00000'
FMT_INT = '#,##0'
FMT_TEXT = '@'

def style_banner(ws, title, subtitle, max_col):
    ws.merge_cells(start_row=1, start_column=1, end_row=1, end_column=max_col)
    c1 = ws.cell(row=1, column=1, value=title)
    c1.font = FONT_TITLE
    c1.fill = FILL_BANNER
    c1.alignment = ALIGN_BANNER
    ws.row_dimensions[1].height = 28

    ws.merge_cells(start_row=2, start_column=1, end_row=2, end_column=max_col)
    c2 = ws.cell(row=2, column=1, value=subtitle)
    c2.font = FONT_SUBTITLE
    c2.fill = FILL_BANNER
    c2.alignment = ALIGN_BANNER
    ws.row_dimensions[2].height = 18

def autofit_columns(ws, min_col=1, max_col=25, default_width=16):
    ws.views.sheetView[0].showGridLines = True
    for col in range(min_col, max_col + 1):
        col_letter = get_column_letter(col)
        max_len = 0
        for row in range(3, min(ws.max_row + 1, 150)):
            val = ws.cell(row=row, column=col).value
            if val is not None:
                max_len = max(max_len, len(str(val)))
        ws.column_dimensions[col_letter].width = max(max_len + 4, default_width)

def render_table_headers(ws, col_specs, start_row=3):
    ws.row_dimensions[start_row].height = 18
    ws.row_dimensions[start_row + 1].height = 26

    for col_idx, spec in enumerate(col_specs, start=1):
        cat = spec['cat']
        name = spec['name']
        if cat == 'REQUIRED':
            fill = FILL_REQ
        elif cat == 'OPTIONAL':
            fill = FILL_OPT
        elif cat == 'CALCULATED':
            fill = FILL_CALC
        elif cat == 'AUTO-MASTER':
            fill = FILL_AUTO
        elif cat == 'SYSTEM':
            fill = FILL_SYS
        else:
            fill = FILL_BANNER

        c_cat = ws.cell(row=start_row, column=col_idx, value=cat)
        c_cat.font = Font(name='Segoe UI', size=9, bold=True, color='FFFFFF')
        c_cat.fill = fill
        c_cat.alignment = ALIGN_CENTER
        c_cat.border = BORDER_HEADER

        c_name = ws.cell(row=start_row + 1, column=col_idx, value=name)
        c_name.font = FONT_COL_HEADER
        c_name.fill = fill
        c_name.alignment = ALIGN_CENTER
        c_name.border = BORDER_HEADER

def apply_row_styling(ws, row_idx, col_specs, is_zebra=False):
    ws.row_dimensions[row_idx].height = 20
    for col_idx, spec in enumerate(col_specs, start=1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cell.border = BORDER_THIN
        cell.number_format = spec['num_format']

        if spec['align'] == 'center':
            cell.alignment = ALIGN_CENTER
        elif spec['align'] == 'right':
            cell.alignment = ALIGN_RIGHT
        else:
            cell.alignment = ALIGN_LEFT

        cat = spec['cat']
        if cat == 'CALCULATED':
            cell.font = FONT_DATA_CALC
            cell.fill = FILL_DATA_CALC
        elif cat == 'AUTO-MASTER':
            cell.font = FONT_DATA_AUTO
            cell.fill = FILL_DATA_AUTO
        elif cat == 'SYSTEM':
            cell.font = FONT_DATA_SYS
            cell.fill = FILL_DATA_SYS
        else:
            cell.font = FONT_DATA
            if is_zebra:
                cell.fill = FILL_ZEBRA

def create_rm_dispensing_template():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # -------------------------------------------------------------------------
    # Sheet 1: RM_Dispensing_Header
    # -------------------------------------------------------------------------
    ws_hed = wb.create_sheet('RM_Dispensing_Header')
    max_col_hed = 15
    style_banner(
        ws_hed,
        'PharmaERP - Raw Material Dispensing Header Bulk Import Template',
        'Database Table: Trn_lssHed (RM Dispensing Entry) | Header details linking logsheet batch, customer, BOM specification, machine, and issuing personnel.',
        max_col_hed
    )

    hed_specs = [
        {'cat': 'REQUIRED', 'name': 'Dispensing_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Dispensing_Date *', 'align': 'center', 'num_format': FMT_DATE},
        {'cat': 'REQUIRED', 'name': 'Customer_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Product_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Batch_Number *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Specification_Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Machine_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'No_Of_Lots *', 'align': 'center', 'num_format': FMT_INT},
        {'cat': 'REQUIRED', 'name': 'Dispensed_By *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Worker_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Checked_By', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Verified_By', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Remarks', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'Effective_Batch_Size_Lakhs', 'align': 'right', 'num_format': FMT_QTY_5DEC},
        {'cat': 'SYSTEM', 'name': 'RM_Dispensing_Completed_Status', 'align': 'center', 'num_format': FMT_TEXT},
    ]

    render_table_headers(ws_hed, hed_specs, start_row=3)

    sample_hed_data = [
        [
            'DISP-2026-001', '2026-11-25', 'Aura Pharmaceuticals Pvt Ltd', 'Cesaflam Tablet', 'ACF9',
            'AURA / Tablet / Oval / White / Uncoated / 870', 'RMG', 1,
            'P. K. Sharma', 'Ramesh Patel', 'Dr. Verma', 'QA Officer',
            'Standard production dispensing for Lot-1', 10.00000, 'Pending'
        ],
        [
            'DISP-2026-002', '2026-11-25', 'Aura Pharmaceuticals Pvt Ltd', 'Cesaflam Tablet', 'ACF10',
            'AURA / Tablet / Oval / White / Uncoated / 870', 'PLM', 1,
            'P. K. Sharma', 'Mahesh Yadav', 'Dr. Verma', 'QA Officer',
            'Standard production dispensing for Lot-2', 10.00000, 'Pending'
        ],
    ]

    for row_idx, row_data in enumerate(sample_hed_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_hed.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_hed, row_idx, hed_specs, is_zebra=(row_idx % 2 == 0))

    ws_hed.freeze_panes = 'A5'
    autofit_columns(ws_hed, 1, max_col_hed, default_width=18)

    # -------------------------------------------------------------------------
    # Sheet 2: RM_Dispensing_Items
    # -------------------------------------------------------------------------
    ws_dtl = wb.create_sheet('RM_Dispensing_Items')
    max_col_dtl = 8
    style_banner(
        ws_dtl,
        'PharmaERP - Raw Material Dispensing Item Lines Bulk Import Template',
        'Database Table: Trn_lssDtl (RM Dispensing Detail) | Stage-wise RM item quantities issued. If omitted, items auto-populate from BOM specification.',
        max_col_dtl
    )

    dtl_specs = [
        {'cat': 'REQUIRED', 'name': 'Dispensing_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Stage_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Item_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Additional_Qty', 'align': 'right', 'num_format': FMT_QTY_3DEC},
        {'cat': 'OPTIONAL', 'name': 'Issue_Date', 'align': 'center', 'num_format': FMT_DATE},
        {'cat': 'OPTIONAL', 'name': 'Line_Remarks', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'CALCULATED', 'name': 'Standard_Issue_Qty', 'align': 'right', 'num_format': FMT_QTY_3DEC},
        {'cat': 'CALCULATED', 'name': 'Total_Dispensed_Qty', 'align': 'right', 'num_format': FMT_QTY_3DEC},
    ]

    render_table_headers(ws_dtl, dtl_specs, start_row=3)

    sample_dtl_data = [
        # DISP-2026-001 items (Cesaflam Tablet 10 Lakh batch size, BOM spec 1)
        ['DISP-2026-001', 'Dry Mixing', 'Ibuprofen IP/BP', 0.000, '2026-11-25', 'Active API Lot-1', 400.000, '=D5+G5'],
        ['DISP-2026-001', 'Dry Mixing', 'Paracetamol IP/BP', 0.000, '2026-11-25', 'Active API Lot-1', 325.000, '=D6+G6'],
        ['DISP-2026-001', 'Dry Mixing', 'Maize Starch', 0.000, '2026-11-25', 'Binder diluent', 102.160, '=D7+G7'],
        ['DISP-2026-001', 'Dry Mixing', 'Microcrystaline Celluse Powder (MCCP)', 0.000, '2026-11-25', 'Disintegrant', 15.610, '=D8+G8'],
        ['DISP-2026-001', 'Pasting', 'Purified Water IP', 0.000, '2026-11-25', 'Pasting solution', 60.610, '=D9+G9'],
        ['DISP-2026-001', 'Pasting', 'Methyl Paraben IP', 0.000, '2026-11-25', 'Preservative', 0.800, '=D10+G10'],
        ['DISP-2026-001', 'Pasting', 'Propyl Paraben IP', 0.000, '2026-11-25', 'Preservative', 0.080, '=D11+G11'],
        ['DISP-2026-001', 'Pasting', 'P.V.P.K-30', 0.000, '2026-11-25', 'Binder', 12.000, '=D12+G12'],
        ['DISP-2026-001', 'Lubrication', 'Talcum IP', 0.000, '2026-11-25', 'Glidant', 9.090, '=D13+G13'],
        ['DISP-2026-001', 'Lubrication', 'Collodial Silicon Dioxide (Aerosil)', 0.000, '2026-11-25', 'Glidant', 3.030, '=D14+G14'],
        ['DISP-2026-001', 'Lubrication', 'Maize Starch IP (LOD)', 0.000, '2026-11-25', 'Lubricant starch', 6.550, '=D15+G15'],
    ]

    for row_idx, row_data in enumerate(sample_dtl_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_dtl.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_dtl, row_idx, dtl_specs, is_zebra=(row_idx % 2 == 0))

    ws_dtl.freeze_panes = 'A5'
    autofit_columns(ws_dtl, 1, max_col_dtl, default_width=18)

    # -------------------------------------------------------------------------
    # Sheet 3: Master_Reference_Data
    # -------------------------------------------------------------------------
    ws_ref = wb.create_sheet('Master_Reference_Data')
    style_banner(
        ws_ref,
        'PharmaERP - RM Dispensing Master Reference Lookup',
        'Valid Customers, Products, Machines, Stages, and Pending Batches available in ERP database.',
        10
    )

    # Customers & Products
    ws_ref.cell(row=4, column=1, value='Customer Name (MstCust)').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=2, value='Short Code').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=4, value='Product Name (MstProd)').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=5, value='Approved Batch Abbreviation').font = FONT_DATA_BOLD

    for c in (1, 2, 4, 5):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER

    cust_prod_samples = [
        ('Aura Pharmaceuticals Pvt Ltd', 'AURA', 'Cesaflam Tablet', 'ACF'),
        ('Aura Pharmaceuticals Pvt Ltd', 'AURA', 'Dexamethasone Tablet BP 0.5mg', 'DEX'),
        ('Aura Pharmaceuticals Pvt Ltd', 'AURA', 'Diclofenac Tablets 50mg', 'DIC'),
        ('Aura Pharmaceuticals Pvt Ltd', 'AURA', 'Paracetamol Tablets BP 500mg', 'PAR'),
        ('Renumed Pharmaceutical Labs', 'RPL', 'Aceclofenac Tablet 100mg', 'RAC'),
        ('Lyphochem Pharmaceutical', 'LYPHO', 'Vitamin B-Complex', 'LVB'),
    ]

    for idx, (cname, ccode, pname, abbr) in enumerate(cust_prod_samples, start=5):
        ws_ref.cell(row=idx, column=1, value=cname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=2, value=ccode).border = BORDER_THIN
        ws_ref.cell(row=idx, column=4, value=pname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=5, value=abbr).border = BORDER_THIN

    # Granulation Machines & Stages
    start_m_row = 13
    ws_ref.cell(row=start_m_row, column=1, value='Granulation Machine (MstMachine)').font = FONT_DATA_BOLD
    ws_ref.cell(row=start_m_row, column=2, value='Granulation Section / Type').font = FONT_DATA_BOLD
    ws_ref.cell(row=start_m_row, column=4, value='Production Stage (MstPdnStage)').font = FONT_DATA_BOLD
    ws_ref.cell(row=start_m_row, column=5, value='Stage Type').font = FONT_DATA_BOLD

    for c in (1, 2, 4, 5):
        ws_ref.cell(row=start_m_row, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=start_m_row, column=c).font = FONT_COL_HEADER

    machines = [
        ('RMG', 'Rapid Mixer Granulator (Granulation-II)'),
        ('PLM', 'Planetary Mixer (Granulation-I)'),
    ]
    for idx, (mname, mcat) in enumerate(machines, start=start_m_row + 1):
        ws_ref.cell(row=idx, column=1, value=mname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=2, value=mcat).border = BORDER_THIN

    stages = [
        ('Dry Mixing', 'Granulation Preparation'),
        ('Pasting', 'Binder Preparation'),
        ('Granulation', 'Wet Massing & Drying'),
        ('Lubrication', 'Blending & Sizing'),
        ('Compression', 'Tablet Compression'),
        ('Coating', 'Film / Sugar Coating'),
    ]
    for idx, (sname, stype) in enumerate(stages, start=start_m_row + 1):
        ws_ref.cell(row=idx, column=4, value=sname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=5, value=stype).border = BORDER_THIN

    autofit_columns(ws_ref, 1, 6, default_width=18)

    # -------------------------------------------------------------------------
    # Sheet 4: Instructions_And_Rules
    # -------------------------------------------------------------------------
    ws_ins = wb.create_sheet('Instructions_And_Rules')
    style_banner(
        ws_ins,
        'PharmaERP - Raw Material Dispensing Instructions & Guidelines',
        'Reference guide for filling the RM Dispensing Excel file. Explains required fields, automatic calculations, and inventory posting.',
        4
    )

    instructions = [
        ('1. Header Guidelines (RM_Dispensing_Header)', [
            ('Dispensing Reference ID', 'Unique identifier per dispensing entry (e.g. DISP-2026-001). Links the header to detail item rows.'),
            ('Dispensing Date', 'Date when materials were issued. Must not be in the future (Date <= Today) and must be within an open Financial Year.'),
            ('Customer & Product', 'Must match an existing approved Customer-Product combination from Master Reference Data.'),
            ('Batch Number', 'Must reference an existing Log Sheet batch in PharmaERP for that Customer and Product.'),
            ('Machine Name', 'Must match a valid cleanroom machine from Machine Master (e.g. RMG, Double Cone Blender).'),
            ('No. of Lots', 'Number of lots being dispensed (minimum 1, standard is 1).'),
            ('Dispensed By & Worker Name', 'Mandatory text fields recording the chemist/operator issuing and receiving raw materials.'),
            ('Specification Name', 'Optional. If left blank, the system automatically selects the latest active BOM RM Specification for the Product.'),
        ]),
        ('2. Item Lines Guidelines (RM_Dispensing_Items)', [
            ('Optional Detail Rows', 'If you provide rows in RM_Dispensing_Items, each item and stage will be verified against the BOM specification.'),
            ('Auto-Populate Feature', 'If you leave RM_Dispensing_Items blank for a header ID, the system will AUTOMATICALLY generate all standard BOM items for that batch size!'),
            ('Additional Qty', 'Optional additional quantity to issue above the standard BOM requirement (e.g. due to loss or specific formulation adjustment).'),
            ('Standard Issue Qty', 'Calculated automatically by the system as (Qty_Per_Lakh * Effective_Batch_Size_Lakhs).'),
        ]),
        ('3. System Processing & Inventory Posting', [
            ('Atomic Transaction', 'All headers and items in the workbook are saved together atomically in a single database transaction. If any row fails validation, no changes are committed.'),
            ('Inventory Ledger Deduction', 'Saving an RM Dispensing record automatically posts stock issues to the ERP inventory ledger, reducing warehouse on-hand balances.'),
            ('Log Sheet Status Update', 'When all required BOM stages are recorded for a batch, the system automatically sets the batch log sheet RM Dispensing status to Completed.'),
        ]),
    ]

    curr_row = 4
    for section_title, items in instructions:
        ws_ins.merge_cells(start_row=curr_row, start_column=1, end_row=curr_row, end_column=4)
        c_sec = ws_ins.cell(row=curr_row, column=1, value=section_title)
        c_sec.font = FONT_SECTION_HDR
        c_sec.fill = FILL_CARD_HDR
        c_sec.alignment = ALIGN_LEFT
        ws_ins.row_dimensions[curr_row].height = 24
        curr_row += 1

        for topic, detail in items:
            c_top = ws_ins.cell(row=curr_row, column=1, value=topic)
            c_top.font = FONT_INSTR_BOLD
            c_top.border = BORDER_THIN
            c_top.alignment = ALIGN_LEFT

            ws_ins.merge_cells(start_row=curr_row, start_column=2, end_row=curr_row, end_column=4)
            c_det = ws_ins.cell(row=curr_row, column=2, value=detail)
            c_det.font = FONT_INSTR_TEXT
            c_det.border = BORDER_THIN
            c_det.alignment = ALIGN_LEFT
            ws_ins.row_dimensions[curr_row].height = 20
            curr_row += 1
        curr_row += 1

    ws_ins.column_dimensions['A'].width = 28
    ws_ins.column_dimensions['B'].width = 35
    ws_ins.column_dimensions['C'].width = 35
    ws_ins.column_dimensions['D'].width = 30

    filepath = os.path.join(OUTPUT_DIR, 'RM_Dispensing_Import_Template.xlsx')
    wb.save(filepath)
    print(f"[SUCCESS] Generated: {filepath}")

if __name__ == '__main__':
    create_rm_dispensing_template()
