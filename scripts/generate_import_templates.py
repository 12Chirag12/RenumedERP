"""
Comprehensive generator for PharmaERP Bulk Import Suite:
1. Sales_Order_Import_Template.xlsx
2. Batch_Allocation_Import_Template.xlsx
3. Log_Sheet_Import_Template.xlsx
4. PharmaERP_Excel_Import_Database_Mapping.xlsx
"""

import os
import sys

sys.path.insert(0, os.getcwd())
sys.path.insert(0, os.path.join(os.getcwd(), '.venv', 'Lib', 'site-packages'))

import openpyxl
from openpyxl.styles import Font, PatternFill, Alignment, Border, Side
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

OUTPUT_DIR = os.path.join(os.getcwd(), 'import_templates')
os.makedirs(OUTPUT_DIR, exist_ok=True)

# -------------------------------------------------------------------------
# STYLING DEFINITIONS
# -------------------------------------------------------------------------
FONT_TITLE = Font(name='Segoe UI', size=13, bold=True, color='FFFFFF')
FONT_SUBTITLE = Font(name='Segoe UI', size=9, italic=True, color='E0E7FF')
FONT_CAT_HEADER = Font(name='Segoe UI', size=9, bold=True, color='FFFFFF')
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

# Format constants
FMT_DATE = 'YYYY-MM-DD'
FMT_MONEY = '#,##0.00'
FMT_QTY_L = '#,##0.00'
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

def autofit_columns(ws, min_col=1, max_col=25, default_width=15):
    ws.views.sheetView[0].showGridLines = True
    for col in range(min_col, max_col + 1):
        col_letter = get_column_letter(col)
        max_len = 0
        for row in range(3, min(ws.max_row + 1, 150)):
            val = ws.cell(row=row, column=col).value
            if val is not None:
                val_str = str(val)
                if not val_str.startswith('='):
                    max_len = max(max_len, len(val_str))
                else:
                    max_len = max(max_len, 12)
        h3 = ws.cell(row=3, column=col).value
        h4 = ws.cell(row=4, column=col).value
        if h3:
            max_len = max(max_len, len(str(h3)))
        if h4:
            max_len = max(max_len, len(str(h4)))
        ws.column_dimensions[col_letter].width = max(max_len + 3, default_width)

def render_table_headers(ws, col_specs, start_row=3):
    ws.row_dimensions[start_row].height = 18
    ws.row_dimensions[start_row + 1].height = 28
    
    fill_map = {
        'REQUIRED': (FILL_REQ, FONT_CAT_HEADER, FONT_COL_HEADER),
        'OPTIONAL': (FILL_OPT, FONT_CAT_HEADER, FONT_COL_HEADER),
        'CALCULATED': (FILL_CALC, FONT_CAT_HEADER, FONT_COL_HEADER),
        'AUTO-MASTER': (FILL_AUTO, FONT_CAT_HEADER, FONT_COL_HEADER),
        'SYSTEM': (FILL_SYS, FONT_CAT_HEADER, FONT_COL_HEADER),
        'REF': (FILL_REF_HDR, FONT_CAT_HEADER, FONT_COL_HEADER),
    }

    for col_idx, spec in enumerate(col_specs, start=1):
        cat = spec.get('cat', 'REQUIRED')
        fill, f_cat, f_col = fill_map.get(cat, (FILL_REQ, FONT_CAT_HEADER, FONT_COL_HEADER))
        
        # Category label row
        c_cat = ws.cell(row=start_row, column=col_idx, value=cat)
        c_cat.font = f_cat
        c_cat.fill = fill
        c_cat.alignment = ALIGN_CENTER
        c_cat.border = BORDER_HEADER
        
        # Column name row
        c_col = ws.cell(row=start_row + 1, column=col_idx, value=spec['name'])
        c_col.font = f_col
        c_col.fill = fill
        c_col.alignment = ALIGN_CENTER
        c_col.border = BORDER_HEADER

def apply_row_styling(ws, row_idx, col_specs, is_zebra=False):
    ws.row_dimensions[row_idx].height = 20
    for col_idx, spec in enumerate(col_specs, start=1):
        cell = ws.cell(row=row_idx, column=col_idx)
        cat = spec.get('cat', 'REQUIRED')
        cell.border = BORDER_THIN
        
        align = spec.get('align', 'left')
        if align == 'center':
            cell.alignment = ALIGN_CENTER
        elif align == 'right':
            cell.alignment = ALIGN_RIGHT
        else:
            cell.alignment = ALIGN_LEFT
            
        fmt = spec.get('num_format')
        if fmt:
            cell.number_format = fmt
            
        if cat == 'CALCULATED':
            cell.fill = FILL_DATA_CALC
            cell.font = FONT_DATA_CALC
        elif cat == 'AUTO-MASTER':
            cell.fill = FILL_DATA_AUTO
            cell.font = FONT_DATA_AUTO
        elif cat == 'SYSTEM':
            cell.fill = FILL_DATA_SYS
            cell.font = FONT_DATA_SYS
        else:
            cell.font = FONT_DATA
            if is_zebra:
                cell.fill = FILL_ZEBRA

# Master reference records
MASTER_CUSTOMERS = [
    ('Aura Pharmaceuticals Pvt Ltd', 'AURA', 'Maharashtra', '27AAAAA0000A1Z5'),
    ('Lyphochem Pharmaceutical', 'LYPHO', 'Maharashtra', '27BBBBB0000B1Z6'),
    ('Renumed Pharmaceutical Labs', 'RPL', 'Maharashtra', '27CCCCC0000C1Z7'),
    ('Stanmarc Enterprises', 'STANMARC', 'Maharashtra', '27DDDDD0000D1Z8'),
]

MASTER_PRODUCTS = [
    ('Cesaflam Tablet', 'Tablets', '30049063', 'Single', 'White', None),
    ('Diclofenac Tablets 50mg', 'Tablets', '30049069', 'Single', 'White', None),
    ('Flucin-500 (Paracetamol Tablet 500mg)', 'Tablets', '30049069', 'Single', 'White', None),
    ('Boncal-500 Tablet', 'Tablets', '30049099', 'Single', 'White', None),
    ('Aceclofenac Tablet 100mg', 'Tablets', '30049066', 'Single', 'White', None),
    ('Multivitamin Tablet', 'Tablets', '30045090', 'Single', 'Yellow', None),
]

MASTER_PACKING_STYLES = [
    ('10X10', 100, 'Tablets'),
    ('100X10', 1000, 'Tablets'),
    ('10X1X10', 100, 'Tablets'),
]

MASTER_CUST_PROD = [
    ('Aura Pharmaceuticals Pvt Ltd', 'Cesaflam Tablet', 'ACF'),
    ('Aura Pharmaceuticals Pvt Ltd', 'Diclofenac Tablets 50mg', 'ADS'),
    ('Lyphochem Pharmaceutical', 'Flucin-500 (Paracetamol Tablet 500mg)', 'LFL'),
    ('Lyphochem Pharmaceutical', 'Boncal-500 Tablet', 'LBN'),
    ('Renumed Pharmaceutical Labs', 'Aceclofenac Tablet 100mg', 'RAC'),
    ('Stanmarc Enterprises', 'Multivitamin Tablet', 'PD-'),
]

MASTER_SECTIONS = [
    ('Granulation-I', 'Solid Dosage / Tablets'),
    ('Granulation-II', 'Solid Dosage / High Potency'),
]

MASTER_SHIFTS = [
    ('Day', 'General / Morning Day Shift'),
    ('Night', 'Evening / Night Shift'),
]

MASTER_LAYER_SLOTS = [
    ('S', 'Single Layer Batch (Standard single-layer tablet)'),
    ('1', 'First Colour (Double-layer tablet run 1)'),
    ('2', 'Second Colour (Double-layer tablet run 2)'),
]

MASTER_GST_TYPES = [
    ('CGST_SGST', 'Intra-state sales: Central GST (50%) + State GST (50%)'),
    ('IGST', 'Inter-state sales: Integrated GST (100%)'),
    ('EXEMPTED', 'Tax exempt sales / 0% GST'),
]

MASTER_EXPORT_TYPES = [
    ('DOMESTIC', 'Domestic market sale within India'),
    ('EXPORT', 'Direct commercial export outside India'),
]

# -------------------------------------------------------------------------
# 1. SALES ORDER IMPORT TEMPLATE
# -------------------------------------------------------------------------
def create_sales_order_template():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # Sheet 1: Sales_Order_Header
    ws_hed = wb.create_sheet('Sales_Order_Header')
    max_col_hed = 21
    style_banner(
        ws_hed,
        'PharmaERP - Sales Order Bulk Import Template (Header Information)',
        'Database Table: TrnSlsOrdHed | One row per Sales Order. Linked to product lines and dispatches via Order_Reference_ID.',
        max_col_hed
    )

    hed_specs = [
        {'cat': 'REQUIRED', 'name': 'Order_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Order_Record_Date *', 'align': 'center', 'num_format': FMT_DATE},
        {'cat': 'REQUIRED', 'name': 'Customer_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Customer_Order_No *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Customer_Order_Date *', 'align': 'center', 'num_format': FMT_DATE},
        {'cat': 'OPTIONAL', 'name': 'Delivery_Address', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Packing_Forwarding_Amt', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'OPTIONAL', 'name': 'Freight_Amt', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'OPTIONAL', 'name': 'Other_Charges', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'OPTIONAL', 'name': 'Round_Off', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'OPTIONAL', 'name': 'Terms_And_Conditions', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Remarks', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'CALCULATED', 'name': 'Product_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'Taxable_Value', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'CGST_Total', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'SGST_Total', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'IGST_Total', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'Total_Order_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'SYSTEM', 'name': 'Financial_Year', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'SYSTEM', 'name': 'Working_Year', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Document_File_Name', 'align': 'left', 'num_format': FMT_TEXT},
    ]

    render_table_headers(ws_hed, hed_specs, start_row=3)

    sample_hed_data = [
        [
            'SO-2026-001', '2026-11-24', 'Aura Pharmaceuticals Pvt Ltd', 'PO-AURA-2026-01', '2026-11-22',
            'A-306, Hari Om Plaza, M.G. Road, Borivali (East), Mumbai', 1500.00, 2500.00, 0.00, 0.00,
            'Payment within 30 days of dispatch. Delivery ex-factory.', 'Urgent stock replenishment order.',
            '=SUMIF(Sales_Order_Products!$A:$A, A5, Sales_Order_Products!$M:$M)',
            '=SUMIF(Sales_Order_Products!$A:$A, A5, Sales_Order_Products!$L:$L)',
            '=SUMIF(Sales_Order_Products!$A:$A, A5, Sales_Order_Products!$N:$N)',
            '=SUMIF(Sales_Order_Products!$A:$A, A5, Sales_Order_Products!$O:$O)',
            '=SUMIF(Sales_Order_Products!$A:$A, A5, Sales_Order_Products!$P:$P)',
            '=M5+N5+G5+H5+I5+O5+P5+Q5+J5',
            '2026-27', '2026-27', 'PO_AURA_2026_01.pdf'
        ],
        [
            'SO-2026-002', '2026-11-24', 'Lyphochem Pharmaceutical', 'PO-LYPHO-2026-02', '2026-11-23',
            '46, Chikhal House, 1st Floor, 453/457 Kalbadevi Road, Mumbai', 1000.00, 1800.00, 0.00, 0.00,
            'Payment 45 days against invoice.', 'Quarterly institutional supply.',
            '=SUMIF(Sales_Order_Products!$A:$A, A6, Sales_Order_Products!$M:$M)',
            '=SUMIF(Sales_Order_Products!$A:$A, A6, Sales_Order_Products!$L:$L)',
            '=SUMIF(Sales_Order_Products!$A:$A, A6, Sales_Order_Products!$N:$N)',
            '=SUMIF(Sales_Order_Products!$A:$A, A6, Sales_Order_Products!$O:$O)',
            '=SUMIF(Sales_Order_Products!$A:$A, A6, Sales_Order_Products!$P:$P)',
            '=M6+N6+G6+H6+I6+O6+P6+Q6+J6',
            '2026-27', '2026-27', 'PO_LYPHO_2026_02.pdf'
        ],
        [
            'SO-2026-003', '2026-11-24', 'Renumed Pharmaceutical Labs', 'PO-RPL-2026-03', '2026-11-24',
            '15, Dewan & Sons Udyog Nagar, Aliyali, Palghar (W)', 0.00, 0.00, 0.00, 0.00,
            'Delivery ex-factory Palghar.', 'Internal manufacturing requisition.',
            '=SUMIF(Sales_Order_Products!$A:$A, A7, Sales_Order_Products!$M:$M)',
            '=SUMIF(Sales_Order_Products!$A:$A, A7, Sales_Order_Products!$L:$L)',
            '=SUMIF(Sales_Order_Products!$A:$A, A7, Sales_Order_Products!$N:$N)',
            '=SUMIF(Sales_Order_Products!$A:$A, A7, Sales_Order_Products!$O:$O)',
            '=SUMIF(Sales_Order_Products!$A:$A, A7, Sales_Order_Products!$P:$P)',
            '=M7+N7+G7+H7+I7+O7+P7+Q7+J7',
            '2026-27', '2026-27', 'PO_RPL_2026_03.pdf'
        ],
    ]

    for row_idx, row_data in enumerate(sample_hed_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_hed.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_hed, row_idx, hed_specs, is_zebra=(row_idx % 2 == 0))

    ws_hed.freeze_panes = 'A5'
    autofit_columns(ws_hed, 1, max_col_hed, default_width=16)

    # Sheet 2: Sales_Order_Products
    ws_dtl1 = wb.create_sheet('Sales_Order_Products')
    max_col_dtl1 = 19
    style_banner(
        ws_dtl1,
        'PharmaERP - Sales Order Product Lines (Details)',
        'Database Table: TrnSlsOrdDtl1 | Multi-product lines per Sales Order. Maps to product & packing master.',
        max_col_dtl1
    )

    dtl1_specs = [
        {'cat': 'REQUIRED', 'name': 'Order_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Product_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Packing_Style *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Order_Qty_Lakhs *', 'align': 'right', 'num_format': FMT_QTY_L},
        {'cat': 'REQUIRED', 'name': 'Rate *', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'REQUIRED', 'name': 'GST_Type *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'GST_Percentage *', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'REQUIRED', 'name': 'Export_Type *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'HSN_Code', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'Packing_Value', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'CALCULATED', 'name': 'Order_Qty_Nos', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'CALCULATED', 'name': 'Taxable_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'Product_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'CGST_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'SGST_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'IGST_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'CALCULATED', 'name': 'Total_Line_Amount', 'align': 'right', 'num_format': FMT_MONEY},
        {'cat': 'SYSTEM', 'name': 'Remaining_Qty_Lakhs', 'align': 'right', 'num_format': FMT_QTY_L},
        {'cat': 'SYSTEM', 'name': 'Is_Completed', 'align': 'center', 'num_format': FMT_TEXT},
    ]

    render_table_headers(ws_dtl1, dtl1_specs, start_row=3)

    sample_dtl1_data = [
        [
            'SO-2026-001', 'Cesaflam Tablet', '10X10', 2.00, 12.50,
            'CGST_SGST', 12.00, 'DOMESTIC', '30049063', 100,
            '=D5*100000', '=ROUND((K5/J5)*E5, 2)', '=ROUND(E5*K5, 2)',
            '=IF(F5="CGST_SGST", ROUND(M5*G5/200, 2), 0)',
            '=IF(F5="CGST_SGST", ROUND(M5*G5/200, 2), 0)',
            '=IF(F5="IGST", ROUND(M5*G5/100, 2), 0)',
            '=M5+L5+N5+O5+P5', '=D5', 'FALSE'
        ],
        [
            'SO-2026-001', 'Diclofenac Tablets 50mg', '10X10', 1.50, 15.00,
            'CGST_SGST', 12.00, 'DOMESTIC', '30049069', 100,
            '=D6*100000', '=ROUND((K6/J6)*E6, 2)', '=ROUND(E6*K6, 2)',
            '=IF(F6="CGST_SGST", ROUND(M6*G6/200, 2), 0)',
            '=IF(F6="CGST_SGST", ROUND(M6*G6/200, 2), 0)',
            '=IF(F6="IGST", ROUND(M6*G6/100, 2), 0)',
            '=M6+L6+N6+O6+P6', '=D6', 'FALSE'
        ],
        [
            'SO-2026-002', 'Flucin-500 (Paracetamol Tablet 500mg)', '100X10', 3.00, 14.00,
            'CGST_SGST', 12.00, 'DOMESTIC', '30049069', 1000,
            '=D7*100000', '=ROUND((K7/J7)*E7, 2)', '=ROUND(E7*K7, 2)',
            '=IF(F7="CGST_SGST", ROUND(M7*G7/200, 2), 0)',
            '=IF(F7="CGST_SGST", ROUND(M7*G7/200, 2), 0)',
            '=IF(F7="IGST", ROUND(M7*G7/100, 2), 0)',
            '=M7+L7+N7+O7+P7', '=D7', 'FALSE'
        ],
        [
            'SO-2026-002', 'Boncal-500 Tablet', '10X10', 1.00, 22.00,
            'CGST_SGST', 12.00, 'DOMESTIC', '30049099', 100,
            '=D8*100000', '=ROUND((K8/J8)*E8, 2)', '=ROUND(E8*K8, 2)',
            '=IF(F8="CGST_SGST", ROUND(M8*G8/200, 2), 0)',
            '=IF(F8="CGST_SGST", ROUND(M8*G8/200, 2), 0)',
            '=IF(F8="IGST", ROUND(M8*G8/100, 2), 0)',
            '=M8+L8+N8+O8+P8', '=D8', 'FALSE'
        ],
        [
            'SO-2026-003', 'Aceclofenac Tablet 100mg', '10X10', 2.00, 18.50,
            'CGST_SGST', 12.00, 'DOMESTIC', '30049066', 100,
            '=D9*100000', '=ROUND((K9/J9)*E9, 2)', '=ROUND(E9*K9, 2)',
            '=IF(F9="CGST_SGST", ROUND(M9*G9/200, 2), 0)',
            '=IF(F9="CGST_SGST", ROUND(M9*G9/200, 2), 0)',
            '=IF(F9="IGST", ROUND(M9*G9/100, 2), 0)',
            '=M9+L9+N9+O9+P9', '=D9', 'FALSE'
        ],
    ]

    for row_idx, row_data in enumerate(sample_dtl1_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_dtl1.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_dtl1, row_idx, dtl1_specs, is_zebra=(row_idx % 2 == 0))

    ws_dtl1.freeze_panes = 'A5'
    autofit_columns(ws_dtl1, 1, max_col_dtl1, default_width=16)

    # Sheet 3: Dispatch_Schedule
    ws_dtl2 = wb.create_sheet('Dispatch_Schedule')
    max_col_dtl2 = 6
    style_banner(
        ws_dtl2,
        'PharmaERP - Sales Order Dispatch Schedule',
        'Database Table: TrnSlsOrdDtl2 | Delivery schedule tranches per product. Sum of dispatch quantities must equal line Order_Qty_Lakhs.',
        max_col_dtl2
    )

    dtl2_specs = [
        {'cat': 'REQUIRED', 'name': 'Order_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Product_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Dispatch_Schedule_Date *', 'align': 'center', 'num_format': FMT_DATE},
        {'cat': 'REQUIRED', 'name': 'Dispatch_Qty_Lakhs *', 'align': 'right', 'num_format': FMT_QTY_L},
        {'cat': 'CALCULATED', 'name': 'Dispatch_Qty_Nos', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'OPTIONAL', 'name': 'Remarks', 'align': 'left', 'num_format': FMT_TEXT},
    ]

    render_table_headers(ws_dtl2, dtl2_specs, start_row=3)

    sample_dtl2_data = [
        ['SO-2026-001', 'Cesaflam Tablet', '2026-12-05', 1.00, '=D5*100000', '1st Delivery Tranche'],
        ['SO-2026-001', 'Cesaflam Tablet', '2026-12-20', 1.00, '=D6*100000', '2nd Delivery Tranche'],
        ['SO-2026-001', 'Diclofenac Tablets 50mg', '2026-12-15', 1.50, '=D7*100000', 'Full line dispatch'],
        ['SO-2026-002', 'Flucin-500 (Paracetamol Tablet 500mg)', '2026-12-10', 3.00, '=D8*100000', 'Complete tranche'],
        ['SO-2026-002', 'Boncal-500 Tablet', '2026-12-12', 1.00, '=D9*100000', 'Complete tranche'],
        ['SO-2026-003', 'Aceclofenac Tablet 100mg', '2026-12-01', 1.00, '=D10*100000', 'Phase 1 dispatch'],
        ['SO-2026-003', 'Aceclofenac Tablet 100mg', '2026-12-15', 1.00, '=D11*100000', 'Phase 2 dispatch'],
    ]

    for row_idx, row_data in enumerate(sample_dtl2_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_dtl2.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_dtl2, row_idx, dtl2_specs, is_zebra=(row_idx % 2 == 0))

    ws_dtl2.freeze_panes = 'A5'
    autofit_columns(ws_dtl2, 1, max_col_dtl2, default_width=16)

    # Sheet 4: Master_Reference_Data
    ws_ref = wb.create_sheet('Master_Reference_Data')
    style_banner(
        ws_ref,
        'PharmaERP - Sales Order Master Reference Data',
        'Valid master values configured in ERP database. Use exact values in import sheets to ensure automated mapping.',
        9
    )

    ws_ref.cell(row=4, column=1, value='Customer Name (MstCust)').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=2, value='Short Code').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=3, value='GSTIN').font = FONT_DATA_BOLD
    for c in range(1, 4):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    for idx, (cname, ccode, cstate, cgst) in enumerate(MASTER_CUSTOMERS, start=5):
        ws_ref.cell(row=idx, column=1, value=cname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=2, value=ccode).border = BORDER_THIN
        ws_ref.cell(row=idx, column=3, value=cgst).border = BORDER_THIN

    ws_ref.cell(row=4, column=5, value='Product Name (MstProd)').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=6, value='Product Type').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=7, value='HSN Code').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=8, value='Tablet Layer').font = FONT_DATA_BOLD
    for c in range(5, 9):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    for idx, (pname, ptype, hsn, layer, c1, c2) in enumerate(MASTER_PRODUCTS, start=5):
        ws_ref.cell(row=idx, column=5, value=pname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=6, value=ptype).border = BORDER_THIN
        ws_ref.cell(row=idx, column=7, value=hsn).border = BORDER_THIN
        ws_ref.cell(row=idx, column=8, value=layer).border = BORDER_THIN

    ws_ref.cell(row=4, column=10, value='Packing Style (MstPkgStyle)').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=11, value='Packing Value (Units/Pack)').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=12, value='Product Type').font = FONT_DATA_BOLD
    for c in range(10, 13):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    for idx, (pkg_name, pkg_val, ptype) in enumerate(MASTER_PACKING_STYLES, start=5):
        ws_ref.cell(row=idx, column=10, value=pkg_name).border = BORDER_THIN
        ws_ref.cell(row=idx, column=11, value=pkg_val).border = BORDER_THIN
        ws_ref.cell(row=idx, column=12, value=ptype).border = BORDER_THIN

    ws_ref.cell(row=4, column=14, value='GST Type').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=15, value='Export Type').font = FONT_DATA_BOLD
    for c in range(14, 16):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    gst_list = ['CGST_SGST', 'IGST', 'EXEMPTED']
    exp_list = ['DOMESTIC', 'EXPORT']
    for idx in range(3):
        ws_ref.cell(row=5 + idx, column=14, value=gst_list[idx]).border = BORDER_THIN
        if idx < 2:
            ws_ref.cell(row=5 + idx, column=15, value=exp_list[idx]).border = BORDER_THIN

    autofit_columns(ws_ref, 1, 16, default_width=14)

    # Sheet 5: Instructions_And_Rules
    ws_ins = wb.create_sheet('Instructions_And_Rules')
    style_banner(
        ws_ins,
        'PharmaERP - Sales Order Import Guidelines & Validation Rules',
        'Read this document carefully before preparing bulk data. All database constraints and business calculations are preserved.',
        4
    )

    instructions = [
        ('1. Header-Detail Architecture', [
            ('Multi-Sheet Relationship', 'This template uses 3 sheets: Sales_Order_Header (order-level metadata), Sales_Order_Products (line items), and Dispatch_Schedule (delivery tranches).'),
            ('Order Reference ID Key', 'The "Order_Reference_ID" field (e.g., SO-2026-001) is the primary relational key that links the header to its respective products and dispatches. It must be unique per order.'),
            ('Multi-Record Support', 'You can prepare multiple sales orders in the same file by giving distinct Order_Reference_ID values in all sheets.'),
        ]),
        ('2. Column Color-Coding Legend', [
            ('REQUIRED (Dark Blue)', 'Mandatory fields. Must be filled for every record. Leaving empty causes validation failure.'),
            ('OPTIONAL (Sky Blue)', 'Optional fields. Can be left blank or set to 0.00 if not applicable.'),
            ('CALCULATED (Purple)', 'Automatically calculated by Excel formulas / ERP backend. Users do NOT enter values manually. Shown for review and preview.'),
            ('AUTO-MASTER (Amber)', 'Values fetched automatically from master tables (e.g. HSN from Product Master, Packing Value from Style Master).'),
            ('SYSTEM (Slate Grey)', 'Internal fields maintained automatically by the application (e.g., Financial Year, Remaining Quantity, Is Completed).'),
        ]),
        ('3. Critical Business Rules & Validations', [
            ('Date Sequencing Rule', 'Customer Order Date (cust_ord_date) must NOT be after Order Record Date (ord_rec_dt). CHECK: cust_ord_date <= ord_rec_dt.'),
            ('Financial Year Rule', 'Order Record Date must fall within the open Financial Year (e.g., 2026-04-01 to 2027-03-31 for FY 2026-27).'),
            ('Customer Order Uniqueness', 'Customer Order No. must be unique for that customer. CHECK: UNIQUE(cust_id, cust_ord_id).'),
            ('Line Triplet Uniqueness', 'A single sales order cannot have duplicate product lines with the exact same product, packing style, and rate. CHECK: UNIQUE(order, product, packing_style, rate).'),
            ('Product Type & Packing Match', 'The selected packing style must belong to the product type of the selected product.'),
            ('Dispatch Sum Equality', 'For every product line, the sum of Dispatch_Qty_Lakhs across all scheduled dispatch tranches MUST EXACTLY EQUAL Order_Qty_Lakhs.'),
            ('Dispatch Schedule Date Rule', 'Dispatch Schedule Date cannot be earlier than the Order Record Date.'),
        ]),
        ('4. Financial & Tax Calculation Logic', [
            ('Quantity in Numbers', 'Order_Qty_Nos = Order_Qty_Lakhs * 100,000 (standard pharmaceutical unit conversion).'),
            ('Taxable Amount', 'Taxable_Amount = (Order_Qty_Nos / Packing_Value) * Rate.'),
            ('Product Amount', 'Product_Amount = Rate * Order_Qty_Nos.'),
            ('GST Splitting (CGST_SGST)', 'CGST = 50% of (Product_Amount * GST% / 100); SGST = 50% of (Product_Amount * GST% / 100).'),
            ('GST Splitting (IGST)', 'IGST = 100% of (Product_Amount * GST% / 100); CGST = 0; SGST = 0.'),
            ('Grand Total Amount', 'Grand Total = Product_Amount + Taxable_Value + Pkg/Fwd + Freight + Other Charges + CGST + SGST + IGST + Round_Off.'),
            ('Round Off Boundary', 'Round Off must be between -1.00 and +1.00.'),
        ]),
    ]

    curr_row = 4
    for section_title, bullets in instructions:
        ws_ins.cell(row=curr_row, column=1, value=section_title).font = FONT_SECTION_HDR
        curr_row += 1
        for b_title, b_desc in bullets:
            ws_ins.cell(row=curr_row, column=1, value=f'• {b_title}:').font = FONT_INSTR_BOLD
            ws_ins.cell(row=curr_row, column=2, value=b_desc).font = FONT_INSTR_TEXT
            curr_row += 1
        curr_row += 1

    ws_ins.column_dimensions['A'].width = 30
    ws_ins.column_dimensions['B'].width = 90
    ws_ins.views.sheetView[0].showGridLines = True

    # Dropdowns
    dv_cust = DataValidation(type='list', formula1='=Master_Reference_Data!$A$5:$A$10', allow_blank=False)
    ws_hed.add_data_validation(dv_cust)
    dv_cust.add('C5:C100')

    dv_prod = DataValidation(type='list', formula1='=Master_Reference_Data!$E$5:$E$10', allow_blank=False)
    ws_dtl1.add_data_validation(dv_prod)
    dv_prod.add('B5:B100')

    dv_pkg = DataValidation(type='list', formula1='=Master_Reference_Data!$J$5:$J$9', allow_blank=False)
    ws_dtl1.add_data_validation(dv_pkg)
    dv_pkg.add('C5:C100')

    dv_gst = DataValidation(type='list', formula1='=Master_Reference_Data!$N$5:$N$7', allow_blank=False)
    ws_dtl1.add_data_validation(dv_gst)
    dv_gst.add('F5:F100')

    dv_exp = DataValidation(type='list', formula1='=Master_Reference_Data!$O$5:$O$6', allow_blank=False)
    ws_dtl1.add_data_validation(dv_exp)
    dv_exp.add('H5:H100')

    filepath = os.path.join(OUTPUT_DIR, 'Sales_Order_Import_Template.xlsx')
    wb.save(filepath)
    print(f"[SUCCESS] Generated: {filepath}")


# -------------------------------------------------------------------------
# 2. BATCH ALLOCATION IMPORT TEMPLATE
# -------------------------------------------------------------------------
def create_batch_allocation_template():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # Sheet 1: Batch_Allocation_Header
    ws_hed = wb.create_sheet('Batch_Allocation_Header')
    max_col_hed = 18
    style_banner(
        ws_hed,
        'PharmaERP - Batch Allocation Bulk Import Template (Header Information)',
        'Database Table: TrnBatchHed | One row per allocation run. Links Sales Order Product line to physical batch lines.',
        max_col_hed
    )

    hed_specs = [
        {'cat': 'REQUIRED', 'name': 'Allocation_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Customer_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Sales_Order_PO_No *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Product_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Partial_Allocation_YN *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Partial_Qty_Lakhs', 'align': 'right', 'num_format': FMT_QTY_L},
        {'cat': 'REQUIRED', 'name': 'Batch_Size_Lakhs *', 'align': 'right', 'num_format': FMT_QTY_L},
        {'cat': 'OPTIONAL', 'name': 'Batch_Start_No', 'align': 'center', 'num_format': FMT_INT},
        {'cat': 'REQUIRED', 'name': 'MFG_Date * (MMM-YYYY)', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'EXP_Date * (MMM-YYYY)', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Remarks_Notes', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'Batch_Abbreviation', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'CALCULATED', 'name': 'Batch_Size_Nos', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'CALCULATED', 'name': 'Partial_Qty_Nos', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'CALCULATED', 'name': 'Target_Allocation_Qty_Lakhs', 'align': 'right', 'num_format': FMT_QTY_L},
        {'cat': 'CALCULATED', 'name': 'Estimated_Batch_Count', 'align': 'center', 'num_format': FMT_INT},
        {'cat': 'SYSTEM', 'name': 'Batch_From', 'align': 'center', 'num_format': FMT_INT},
        {'cat': 'SYSTEM', 'name': 'Batch_To', 'align': 'center', 'num_format': FMT_INT},
    ]

    render_table_headers(ws_hed, hed_specs, start_row=3)

    sample_hed_data = [
        [
            'BA-2026-001', 'Aura Pharmaceuticals Pvt Ltd', '1452', 'Cesaflam Tablet',
            'N', None, 0.50, 301, 'NOV-2026', 'OCT-2028', 'Allocation 1.00 Lakhs against PO 1452',
            'ACF', '=G5*100000', '=IF(E5="Y", F5*100000, 0)',
            '=IF(E5="Y", F5, 1.00)', '=ROUNDUP(O5/G5, 0)', 301, 302
        ],
        [
            'BA-2026-002', 'Lyphochem Pharmaceutical', '778', 'Calcibon Tablet',
            'N', None, 1.00, 401, 'NOV-2026', 'OCT-2028', 'Allocation 2.00 Lakhs against PO 778',
            'LCL', '=G6*100000', '=IF(E6="Y", F6*100000, 0)',
            '=IF(E6="Y", F6, 2.00)', '=ROUNDUP(O6/G6, 0)', 401, 402
        ],
        [
            'BA-2026-003', 'Renumed Pharmaceutical Labs', '457', 'Aceclofenac Tablet 100mg',
            'N', None, 1.00, 501, 'NOV-2026', 'OCT-2028', 'Allocation 1.00 Lakhs against PO 457',
            'RAC', '=G7*100000', '=IF(E7="Y", F7*100000, 0)',
            '=IF(E7="Y", F7, 1.00)', '=ROUNDUP(O7/G7, 0)', 501, 501
        ],
    ]

    for row_idx, row_data in enumerate(sample_hed_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_hed.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_hed, row_idx, hed_specs, is_zebra=(row_idx % 2 == 0))

    ws_hed.freeze_panes = 'A5'
    autofit_columns(ws_hed, 1, max_col_hed, default_width=16)

    # Sheet 2: Batch_Allocation_Details
    ws_dtl = wb.create_sheet('Batch_Allocation_Details')
    max_col_dtl = 7
    style_banner(
        ws_dtl,
        'PharmaERP - Batch Allocation Physical Batch Lines (Details)',
        'Database Table: TrnBatchDtl | Physical batch numbers generated for production. One row per physical batch.',
        max_col_dtl
    )

    dtl_specs = [
        {'cat': 'REQUIRED', 'name': 'Allocation_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Batch_Number *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Batch_Qty_Lakhs *', 'align': 'right', 'num_format': FMT_QTY_5DEC},
        {'cat': 'CALCULATED', 'name': 'Batch_Qty_Nos', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'REQUIRED', 'name': 'MFG_Date * (MMM-YYYY)', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'EXP_Date * (MMM-YYYY)', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'SYSTEM', 'name': 'Log_Sheet_Flag', 'align': 'center', 'num_format': FMT_TEXT},
    ]

    render_table_headers(ws_dtl, dtl_specs, start_row=3)

    sample_dtl_data = [
        ['BA-2026-001', 'ACF301', 0.50000, '=C5*100000', 'NOV-2026', 'OCT-2028', 'N'],
        ['BA-2026-001', 'ACF302', 0.50000, '=C6*100000', 'NOV-2026', 'OCT-2028', 'N'],
        ['BA-2026-002', 'LCL401', 1.00000, '=C7*100000', 'NOV-2026', 'OCT-2028', 'N'],
        ['BA-2026-002', 'LCL402', 1.00000, '=C8*100000', 'NOV-2026', 'OCT-2028', 'N'],
        ['BA-2026-003', 'RAC501', 1.00000, '=C9*100000', 'NOV-2026', 'OCT-2028', 'N'],
    ]

    for row_idx, row_data in enumerate(sample_dtl_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_dtl.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_dtl, row_idx, dtl_specs, is_zebra=(row_idx % 2 == 0))

    ws_dtl.freeze_panes = 'A5'
    autofit_columns(ws_dtl, 1, max_col_dtl, default_width=16)

    # Sheet 3: Master_Reference_Data
    ws_ref = wb.create_sheet('Master_Reference_Data')
    style_banner(
        ws_ref,
        'PharmaERP - Batch Allocation Master Reference Data',
        'Valid master relationships configured in ERP database. Ensure product is linked to customer with 3-char Batch Abbr.',
        10
    )

    ws_ref.cell(row=4, column=1, value='Customer Name').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=2, value='Product Name').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=3, value='Batch Abbreviation (3 chars)').font = FONT_DATA_BOLD
    for c in range(1, 4):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    for idx, (cname, pname, abbr) in enumerate(MASTER_CUST_PROD, start=5):
        ws_ref.cell(row=idx, column=1, value=cname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=2, value=pname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=3, value=abbr).border = BORDER_THIN

    ws_ref.cell(row=4, column=5, value='Partial Allocation Choice').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=6, value='Description').font = FONT_DATA_BOLD
    for c in range(5, 7):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    ws_ref.cell(row=5, column=5, value='N').border = BORDER_THIN
    ws_ref.cell(row=5, column=6, value='Full allocation of entire remaining order line quantity').border = BORDER_THIN
    ws_ref.cell(row=6, column=5, value='Y').border = BORDER_THIN
    ws_ref.cell(row=6, column=6, value='Partial allocation (allocate specific portion of order line)').border = BORDER_THIN

    autofit_columns(ws_ref, 1, 7, default_width=16)

    # Sheet 4: Instructions_And_Rules
    ws_ins = wb.create_sheet('Instructions_And_Rules')
    style_banner(
        ws_ins,
        'PharmaERP - Batch Allocation Guidelines & Business Logic',
        'Rules governing batch creation, batch splitting ladders, numbering logic, and remaining quantity updates.',
        4
    )

    instructions = [
        ('1. Core Business Logic & Process Flow', [
            ('Prerequisite Sales Order', 'Batch Allocation can only be performed against an approved, open Sales Order product line that has remaining_qty > 0.'),
            ('Customer-Product Abbreviation', 'The product MUST be linked to the customer on MstCustProd and assigned an exact 3-character Batch Abbreviation (e.g. "PAR", "AMX").'),
            ('Batch Number Generation', 'Batch numbers are formatted as: [Batch_Abbr] + [Sequence_Number], e.g. PAR101, PAR102. Maximum length is 15 characters.'),
            ('Starting Sequence Number', 'If "Batch_Start_No" is provided, sequence starts from that number. If left blank, the system automatically checks existing batches for that abbreviation and increments the highest number by 1.'),
        ]),
        ('2. Batch Splitting (Ladder Quantity Calculation)', [
            ('Standard Batch Size', 'Batch_Size_Lakhs defines the maximum size of a single physical batch run.'),
            ('Equal Batch Split', 'Every batch except the last batch equals exactly Batch_Size_Lakhs.'),
            ('Remainder (Loose) Batch', 'If target allocation is not an exact multiple of batch size, the final batch receives the remainder quantity. Example: 5.50 Lakhs with 1.00 Lakh size = 5 batches of 1.00 Lakh + 1 batch of 0.50 Lakh.'),
            ('Zero Tolerance', 'The sum of all physical batch quantities MUST EXACTLY MATCH the target allocation quantity.'),
        ]),
        ('3. Date Constraints & Validations', [
            ('Month-Year Format', 'MFG_Date and EXP_Date MUST be formatted as MMM-YYYY (e.g. "JUN-2026", "MAY-2028").'),
            ('Expiry Sequencing Rule', 'Expiry date month must be strictly greater than manufacturing date month. CHECK: exp_dt > mfg_dt.'),
        ]),
        ('4. Post-Allocation Database Updates', [
            ('Remaining Quantity Reduction', 'Upon saving, the sales order line (TrnSlsOrdDtl1) remaining_qty is decreased by the allocated quantity.'),
            ('Order Line Completion', 'When remaining_qty reaches 0.00, the is_completed flag is set to TRUE automatically.'),
            ('Log Sheet Flag Initial State', 'Each newly allocated physical batch in TrnBatchDtl starts with log_sheet_flg = "N".'),
        ]),
    ]

    curr_row = 4
    for section_title, bullets in instructions:
        ws_ins.cell(row=curr_row, column=1, value=section_title).font = FONT_SECTION_HDR
        curr_row += 1
        for b_title, b_desc in bullets:
            ws_ins.cell(row=curr_row, column=1, value=f'• {b_title}:').font = FONT_INSTR_BOLD
            ws_ins.cell(row=curr_row, column=2, value=b_desc).font = FONT_INSTR_TEXT
            curr_row += 1
        curr_row += 1

    ws_ins.column_dimensions['A'].width = 30
    ws_ins.column_dimensions['B'].width = 90
    ws_ins.views.sheetView[0].showGridLines = True

    # Dropdowns
    dv_cust = DataValidation(type='list', formula1='=Master_Reference_Data!$A$5:$A$10', allow_blank=False)
    ws_hed.add_data_validation(dv_cust)
    dv_cust.add('B5:B100')

    dv_prod = DataValidation(type='list', formula1='=Master_Reference_Data!$B$5:$B$10', allow_blank=False)
    ws_hed.add_data_validation(dv_prod)
    dv_prod.add('D5:D100')

    dv_part = DataValidation(type='list', formula1='=Master_Reference_Data!$E$5:$E$6', allow_blank=False)
    ws_hed.add_data_validation(dv_part)
    dv_part.add('E5:E100')

    filepath = os.path.join(OUTPUT_DIR, 'Batch_Allocation_Import_Template.xlsx')
    wb.save(filepath)
    print(f"[SUCCESS] Generated: {filepath}")


# -------------------------------------------------------------------------
# 3. LOG SHEET IMPORT TEMPLATE
# -------------------------------------------------------------------------
def create_log_sheet_template():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    # Sheet 1: Log_Sheet_Records
    ws_rec = wb.create_sheet('Log_Sheet_Records')
    max_col_rec = 21
    style_banner(
        ws_rec,
        'PharmaERP - Granulation Log Sheet Bulk Import Template',
        'Database Table: Trn_LogSheet | Production granulation log records. Linked to physical batch allocation line (TrnBatchDtl).',
        max_col_rec
    )

    rec_specs = [
        {'cat': 'REQUIRED', 'name': 'Log_Sheet_Reference_ID *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Granulation_Date *', 'align': 'center', 'num_format': FMT_DATE},
        {'cat': 'REQUIRED', 'name': 'Section_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Shift *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Customer_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Product_Name *', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Batch_Number *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REQUIRED', 'name': 'Layer_Colour_Slot *', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'OPTIONAL', 'name': 'Blending_Date', 'align': 'center', 'num_format': FMT_DATE},
        {'cat': 'AUTO-MASTER', 'name': 'Tablet_Layer', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'First_Colour', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'Second_Colour', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'Batch_Qty_Lakhs', 'align': 'right', 'num_format': FMT_QTY_5DEC},
        {'cat': 'AUTO-MASTER', 'name': 'Batch_Qty_Nos', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'CALCULATED', 'name': 'Slot_Qty_Lakhs', 'align': 'right', 'num_format': FMT_QTY_5DEC},
        {'cat': 'CALCULATED', 'name': 'Slot_Qty_Nos', 'align': 'right', 'num_format': FMT_INT},
        {'cat': 'AUTO-MASTER', 'name': 'MFG_Date (MMM-YYYY)', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'AUTO-MASTER', 'name': 'EXP_Date (MMM-YYYY)', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'SYSTEM', 'name': 'DPR_Flag', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'SYSTEM', 'name': 'RM_Dispensing_Flag', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'SYSTEM', 'name': 'Batch_Completed_Status', 'align': 'center', 'num_format': FMT_TEXT},
    ]

    render_table_headers(ws_rec, rec_specs, start_row=3)

    sample_rec_data = [
        [
            'LS-2026-001', '2026-11-20', 'Granulation-I', 'Day', 'Lyphochem Pharmaceutical',
            'Vitamin B-Complex', 'LVB1', 'S', '2026-11-21',
            'Single', 'White', '-', 1.00000, 100000,
            '=IF(J5="Single", M5, ROUND(M5/2, 5))', '=IF(J5="Single", N5, ROUND(N5/2, 0))',
            'SEP-2026', 'FEB-2028', 'N', 'N', 'Y (Completed)'
        ],
        [
            'LS-2026-002', '2026-11-21', 'Granulation-I', 'Night', 'Lyphochem Pharmaceutical',
            'Vitamin B-Complex', 'LVB2', 'S', '2026-11-22',
            'Single', 'White', '-', 1.00000, 100000,
            '=IF(J6="Single", M6, ROUND(M6/2, 5))', '=IF(J6="Single", N6, ROUND(N6/2, 0))',
            'SEP-2026', 'FEB-2028', 'N', 'N', 'Y (Completed)'
        ],
        [
            'LS-2026-003', '2026-11-22', 'Granulation-I', 'Day', 'Lyphochem Pharmaceutical',
            'Vitamin B-Complex', 'LVB3', 'S', '2026-11-23',
            'Single', 'White', '-', 1.00000, 100000,
            '=IF(J7="Single", M7, ROUND(M7/2, 5))', '=IF(J7="Single", N7, ROUND(N7/2, 0))',
            'SEP-2026', 'FEB-2028', 'N', 'N', 'Y (Completed)'
        ],
        [
            'LS-2026-004', '2026-11-23', 'Granulation-II', 'Day', 'Renumed Pharmaceutical Labs',
            'Aceclofenac Tablet 100mg', 'RAC2', 'S', '2026-11-24',
            'Single', 'White', '-', 10.00000, 1000000,
            '=IF(J8="Single", M8, ROUND(M8/2, 5))', '=IF(J8="Single", N8, ROUND(N8/2, 0))',
            'SEP-2026', 'JUN-2029', 'N', 'N', 'Y (Completed)'
        ],
        [
            'LS-2026-005', '2026-11-24', 'Granulation-II', 'Night', 'Renumed Pharmaceutical Labs',
            'Aceclofenac Tablet 100mg', 'RAC4', 'S', '2026-11-24',
            'Single', 'White', '-', 10.00000, 1000000,
            '=IF(J9="Single", M9, ROUND(M9/2, 5))', '=IF(J9="Single", N9, ROUND(N9/2, 0))',
            'SEP-2026', 'JUN-2029', 'N', 'N', 'Y (Completed)'
        ],
    ]

    for row_idx, row_data in enumerate(sample_rec_data, start=5):
        for col_idx, val in enumerate(row_data, start=1):
            ws_rec.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_rec, row_idx, rec_specs, is_zebra=(row_idx % 2 == 0))

    ws_rec.freeze_panes = 'A5'
    autofit_columns(ws_rec, 1, max_col_rec, default_width=16)

    # Sheet 2: Batch_Reference_Info
    ws_bref = wb.create_sheet('Batch_Reference_Info')
    style_banner(
        ws_bref,
        'PharmaERP - Batch Reference Lookup Table',
        'Physical batch allocation lines available in database. Use these batch numbers and product details in Log Sheet records.',
        9
    )

    ws_bref.cell(row=4, column=1, value='Batch No').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=2, value='Customer Name').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=3, value='Product Name').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=4, value='Tablet Layer').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=5, value='Batch Qty (Lacs)').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=6, value='Batch Qty (Nos)').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=7, value='MFG Date').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=8, value='EXP Date').font = FONT_DATA_BOLD
    ws_bref.cell(row=4, column=9, value='Status').font = FONT_DATA_BOLD

    for c in range(1, 10):
        ws_bref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_bref.cell(row=4, column=c).font = FONT_COL_HEADER

    sample_batches = [
        ('LVB1', 'Lyphochem Pharmaceutical', 'Vitamin B-Complex', 'Single', 1.00000, 100000, 'SEP-2026', 'FEB-2028', 'Pending Log Sheet'),
        ('LVB2', 'Lyphochem Pharmaceutical', 'Vitamin B-Complex', 'Single', 1.00000, 100000, 'SEP-2026', 'FEB-2028', 'Pending Log Sheet'),
        ('LVB3', 'Lyphochem Pharmaceutical', 'Vitamin B-Complex', 'Single', 1.00000, 100000, 'SEP-2026', 'FEB-2028', 'Pending Log Sheet'),
        ('RAC2', 'Renumed Pharmaceutical Labs', 'Aceclofenac Tablet 100mg', 'Single', 10.00000, 1000000, 'SEP-2026', 'JUN-2029', 'Pending Log Sheet'),
        ('RAC4', 'Renumed Pharmaceutical Labs', 'Aceclofenac Tablet 100mg', 'Single', 10.00000, 1000000, 'SEP-2026', 'JUN-2029', 'Pending Log Sheet'),
    ]

    for idx, b_row in enumerate(sample_batches, start=5):
        for col_idx, b_val in enumerate(b_row, start=1):
            cell = ws_bref.cell(row=idx, column=col_idx, value=b_val)
            cell.border = BORDER_THIN
            if col_idx == 5:
                cell.number_format = FMT_QTY_5DEC
                cell.alignment = ALIGN_RIGHT
            elif col_idx == 6:
                cell.number_format = FMT_INT
                cell.alignment = ALIGN_RIGHT
            elif col_idx in (1, 4, 7, 8, 9):
                cell.alignment = ALIGN_CENTER

    autofit_columns(ws_bref, 1, 9, default_width=16)

    # Sheet 3: Master_Reference_Data
    ws_ref = wb.create_sheet('Master_Reference_Data')
    style_banner(
        ws_ref,
        'PharmaERP - Log Sheet Master Reference Data',
        'Valid Section, Shift, Layer Slot, Customer, and Product masters configured in ERP database.',
        10
    )

    # Sections
    ws_ref.cell(row=4, column=1, value='Section Name (MstSection)').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=2, value='Department Description').font = FONT_DATA_BOLD
    for c in range(1, 3):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    for idx, (sname, sdesc) in enumerate(MASTER_SECTIONS, start=5):
        ws_ref.cell(row=idx, column=1, value=sname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=2, value=sdesc).border = BORDER_THIN

    # Shifts
    ws_ref.cell(row=4, column=4, value='Shift').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=5, value='Shift Description').font = FONT_DATA_BOLD
    for c in range(4, 6):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    for idx, (sh_name, sh_desc) in enumerate(MASTER_SHIFTS, start=5):
        ws_ref.cell(row=idx, column=4, value=sh_name).border = BORDER_THIN
        ws_ref.cell(row=idx, column=5, value=sh_desc).border = BORDER_THIN

    # Layer Slots
    ws_ref.cell(row=4, column=7, value='Layer / Colour Slot').font = FONT_DATA_BOLD
    ws_ref.cell(row=4, column=8, value='Usage Rule').font = FONT_DATA_BOLD
    for c in range(7, 9):
        ws_ref.cell(row=4, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=4, column=c).font = FONT_COL_HEADER
    for idx, (slot_code, slot_desc) in enumerate(MASTER_LAYER_SLOTS, start=5):
        ws_ref.cell(row=idx, column=7, value=slot_code).border = BORDER_THIN
        ws_ref.cell(row=idx, column=8, value=slot_desc).border = BORDER_THIN

    # Customers
    ws_ref.cell(row=10, column=1, value='Customer Name (MstCust)').font = FONT_DATA_BOLD
    ws_ref.cell(row=10, column=2, value='Short Code').font = FONT_DATA_BOLD
    for c in range(1, 3):
        ws_ref.cell(row=10, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=10, column=c).font = FONT_COL_HEADER
    for idx, (cname, ccode, cstate, cgst) in enumerate(MASTER_CUSTOMERS, start=11):
        ws_ref.cell(row=idx, column=1, value=cname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=2, value=ccode).border = BORDER_THIN

    # Products
    ws_ref.cell(row=10, column=4, value='Product Name (MstProd)').font = FONT_DATA_BOLD
    ws_ref.cell(row=10, column=5, value='Tablet Layer').font = FONT_DATA_BOLD
    ws_ref.cell(row=10, column=6, value='First Colour').font = FONT_DATA_BOLD
    ws_ref.cell(row=10, column=7, value='Second Colour').font = FONT_DATA_BOLD
    for c in range(4, 8):
        ws_ref.cell(row=10, column=c).fill = FILL_REF_HDR
        ws_ref.cell(row=10, column=c).font = FONT_COL_HEADER
    for idx, (pname, ptype, hsn, layer, c1, c2) in enumerate(MASTER_PRODUCTS, start=11):
        ws_ref.cell(row=idx, column=4, value=pname).border = BORDER_THIN
        ws_ref.cell(row=idx, column=5, value=layer).border = BORDER_THIN
        ws_ref.cell(row=idx, column=6, value=c1 or '-').border = BORDER_THIN
        ws_ref.cell(row=idx, column=7, value=c2 or '-').border = BORDER_THIN

    autofit_columns(ws_ref, 1, 8, default_width=16)

    # Sheet 4: Instructions_And_Rules
    ws_ins = wb.create_sheet('Instructions_And_Rules')
    style_banner(
        ws_ins,
        'PharmaERP - Log Sheet Guidelines & Granulation Rules',
        'Rules governing granulation log sheets, single vs double layer processing, batch locking, and production completion.',
        4
    )

    instructions = [
        ('1. Core Granulation Log Sheet Rules', [
            ('Prerequisite Batch Line', 'A Log Sheet must reference an existing physical batch allocation line (TrnBatchDtl) with log_sheet_flg = "N".'),
            ('Customer & Product Match', 'The selected batch line MUST belong to the specified Customer and Product.'),
            ('Granulation Section Restriction', 'The Section MUST be either "Granulation-I" or "Granulation-II". Other sections are rejected by validation.'),
            ('Granulation Date Constraint', 'Granulation date cannot be in the future (gran_dt <= Today). Must fall within an open Financial Year.'),
            ('Shift Options', 'Shift must be either "Day" or "Night".'),
        ]),
        ('2. Single Layer vs Double Layer Tablet Rules', [
            ('Single-Layer Tablets', 'For single-layer products, exactly ONE log sheet row is created with Layer_Colour_Slot = "S". Upon save, TrnBatchDtl.log_sheet_flg becomes "Y".'),
            ('Double-Layer Tablets', 'For double-layer products, exactly TWO log sheet rows are required: Slot "1" (First Colour) and Slot "2" (Second Colour).'),
            ('Double-Layer Completion Rule', 'TrnBatchDtl.log_sheet_flg is updated to "Y" ONLY when BOTH Slot 1 and Slot 2 log sheets are created in the database.'),
            ('Quantity Splitting Formula', 'Double-layer batch quantity is divided across the two color runs: Nos = floor(Total_Nos / 2) for slot 1, remainder for slot 2; Lacs = floor(Total_Lacs / 2) for slot 1, remainder for slot 2.'),
        ]),
        ('3. Downstream Transaction Links', [
            ('Daily Production Report (DPR)', 'Log sheets serve as the primary source for compression and coating DPR entries. DPR flag is initialized to "N".'),
            ('RM Dispensing', 'Log sheets track whether raw material dispensing has been completed across all active BOM stages (rm_disp_flg).'),
        ]),
    ]

    curr_row = 4
    for section_title, bullets in instructions:
        ws_ins.cell(row=curr_row, column=1, value=section_title).font = FONT_SECTION_HDR
        curr_row += 1
        for b_title, b_desc in bullets:
            ws_ins.cell(row=curr_row, column=1, value=f'• {b_title}:').font = FONT_INSTR_BOLD
            ws_ins.cell(row=curr_row, column=2, value=b_desc).font = FONT_INSTR_TEXT
            curr_row += 1
        curr_row += 1

    ws_ins.column_dimensions['A'].width = 30
    ws_ins.column_dimensions['B'].width = 90
    ws_ins.views.sheetView[0].showGridLines = True

    # Dropdowns
    dv_sec = DataValidation(type='list', formula1='=Master_Reference_Data!$A$5:$A$6', allow_blank=False)
    ws_rec.add_data_validation(dv_sec)
    dv_sec.add('C5:C100')

    dv_sh = DataValidation(type='list', formula1='=Master_Reference_Data!$D$5:$D$6', allow_blank=False)
    ws_rec.add_data_validation(dv_sh)
    dv_sh.add('D5:D100')

    dv_cust = DataValidation(type='list', formula1='=Master_Reference_Data!$A$11:$A$16', allow_blank=False)
    ws_rec.add_data_validation(dv_cust)
    dv_cust.add('E5:E100')

    dv_prod = DataValidation(type='list', formula1='=Master_Reference_Data!$D$11:$D$16', allow_blank=False)
    ws_rec.add_data_validation(dv_prod)
    dv_prod.add('F5:F100')

    dv_slot = DataValidation(type='list', formula1='=Master_Reference_Data!$G$5:$G$7', allow_blank=False)
    ws_rec.add_data_validation(dv_slot)
    dv_slot.add('H5:H100')

    filepath = os.path.join(OUTPUT_DIR, 'Log_Sheet_Import_Template.xlsx')
    wb.save(filepath)
    print(f"[SUCCESS] Generated: {filepath}")


# -------------------------------------------------------------------------
# 4. DATABASE MAPPING DOCUMENTATION WORKBOOK
# -------------------------------------------------------------------------
def create_database_mapping_document():
    wb = openpyxl.Workbook()
    wb.remove(wb.active)

    map_specs = [
        {'cat': 'REF', 'name': 'Module Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Excel Sheet Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Excel Column Heading', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Actual Django Model Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Actual DB Table Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Actual DB Field Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'DB Column Name (col)', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Django Field Type', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'MySQL Data Type', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Required / Optional', 'align': 'center', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Field Origin & Classification', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Related Master Table / Model', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Foreign Key Lookup Field', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Validation Rules, Constraints & Accepted Values', 'align': 'left', 'num_format': FMT_TEXT},
    ]

    # Sheet 1: Executive_Summary
    ws_sum = wb.create_sheet('Summary_Overview')
    style_banner(
        ws_sum,
        'PharmaERP - Bulk Import Database Mapping Architecture & Overview',
        'Complete mapping matrix connecting user Excel templates to Django models and MySQL physical tables.',
        5
    )

    overview_rows = [
        ('1. Project Scope & Architecture', 'This workbook provides the exact, database-verified structural mapping for importing bulk data into three core PharmaERP transaction modules: Sales Order, Batch Allocation, and Log Sheet. Every column is traced to its actual Django model, database column, SQL data type, validation rule, and master relationship.'),
        ('2. Module 1: Sales Order', 'Consists of a 3-tier hierarchy: Header (TrnSlsOrdHed) storing commercial terms and order-level totals; Products (TrnSlsOrdDtl1) storing ordered items, rates, taxes, and remaining allocation quantities; and Dispatches (TrnSlsOrdDtl2) storing scheduled delivery tranches.'),
        ('3. Module 2: Batch Allocation', 'Consists of a 2-tier structure: Header (TrnBatchHed) capturing allocation run parameters (order line link, batch size, partial allocation flag, start number); and Physical Batches (TrnBatchDtl) storing generated batch numbers, batch quantities, and manufacturing/expiry dates.'),
        ('4. Module 3: Log Sheet', 'Captures production granulation records in TrnLogSheet (Trn_LogSheet). Connects an allocated batch to a granulation section, shift, and date. For double-layer tablets, two log sheets (slots 1 and 2) are required before the batch is marked as fully logged.'),
        ('5. Field Classification System', '• Manual User Input: Data entered directly by the user.\n• Application Calculated: Computed via business formulas (e.g., quantities in numbers, GST amounts, totals).\n• Master Retrieved: Auto-populated from existing master records (e.g., HSN code, packing value, batch abbreviation).\n• System Auto-Generated: Maintained internally by backend (e.g., Financial Year, Remaining Quantity, Log Sheet Flag).'),
    ]

    for idx, (head, body) in enumerate(overview_rows, start=4):
        ws_sum.cell(row=idx, column=1, value=head).font = FONT_DATA_BOLD
        ws_sum.cell(row=idx, column=1).fill = FILL_CARD_HDR
        ws_sum.cell(row=idx, column=1).border = BORDER_THIN
        ws_sum.cell(row=idx, column=2, value=body).font = FONT_DATA
        ws_sum.cell(row=idx, column=2).alignment = ALIGN_LEFT
        ws_sum.cell(row=idx, column=2).border = BORDER_THIN
        ws_sum.row_dimensions[idx].height = 45

    ws_sum.column_dimensions['A'].width = 32
    ws_sum.column_dimensions['B'].width = 110
    ws_sum.views.sheetView[0].showGridLines = True

    # Sheet 2: Sales_Order_Mapping
    ws_so = wb.create_sheet('Sales_Order_Mapping')
    style_banner(
        ws_so,
        'PharmaERP Database Mapping — Sales Order Module',
        'Models: TrnSlsOrdHed (Header) | TrnSlsOrdDtl1 (Product Lines) | TrnSlsOrdDtl2 (Dispatch Schedules)',
        14
    )
    render_table_headers(ws_so, map_specs, start_row=3)

    so_mapping_data = [
        # Sales_Order_Header
        ('Sales Order', 'Sales_Order_Header', 'Order_Reference_ID *', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'order_id', 'order_id', 'AutoField (PK)', 'int unsigned AUTO_INCREMENT', 'Required (Import Key)', 'System Auto-Generated / Import Key', '-', 'Virtual linking ID in Excel', 'Unique identifier per order. Maps to AutoField PK order_id upon database save.'),
        ('Sales Order', 'Sales_Order_Header', 'Order_Record_Date *', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'ord_rec_dt', 'ord_rec_dt', 'DateField', 'date', 'Required', 'Manual User Input', '-', '-', 'Date order recorded. Must fall within active Financial Year. Date format: YYYY-MM-DD.'),
        ('Sales Order', 'Sales_Order_Header', 'Customer_Name *', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'customer', 'cust_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstCust', 'cust_name', 'References MstCust. User selects Customer Name; import maps to cust_id PK. ON DELETE PROTECT.'),
        ('Sales Order', 'Sales_Order_Header', 'Customer_Order_No *', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'cust_ord_id', 'cust_ord_id', 'CharField(20)', 'varchar(20)', 'Required', 'Manual User Input', '-', '-', 'Customer PO number. Max 20 chars. CHECK: UNIQUE(cust_id, cust_ord_id). Cannot duplicate for same customer.'),
        ('Sales Order', 'Sales_Order_Header', 'Customer_Order_Date *', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'cust_ord_date', 'cust_ord_date', 'DateField', 'date', 'Required', 'Manual User Input', '-', '-', 'Customer PO date. CHECK: cust_ord_date <= ord_rec_dt. Cannot be after order record date.'),
        ('Sales Order', 'Sales_Order_Header', 'Delivery_Address', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'delivery_add', 'delivery_add', 'CharField(200)', 'varchar(200)', 'Optional', 'Manual User Input', '-', '-', 'Delivery destination address. Nullable. Max 200 characters.'),
        ('Sales Order', 'Sales_Order_Header', 'Packing_Forwarding_Amt', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'pkg_fwd_amt', 'pkg_fwd_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Optional', 'Manual User Input', '-', '-', 'Packing & forwarding charges. Default 0.00. CHECK: pkg_fwd_amt >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'Freight_Amt', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'frieght_amt', 'frieght_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Optional', 'Manual User Input', '-', '-', 'Freight charges. Default 0.00. CHECK: frieght_amt >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'Other_Charges', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'oth_charges', 'oth_charges', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Optional', 'Manual User Input', '-', '-', 'Incidental or other charges. Default 0.00. CHECK: oth_charges >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'Round_Off', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'round_off', 'round_off', 'DecimalField(6, 2)', 'decimal(6, 2)', 'Optional', 'Manual User Input', '-', '-', 'Rounding adjustment. Default 0.00. CHECK: -1.00 <= round_off <= 1.00.'),
        ('Sales Order', 'Sales_Order_Header', 'Terms_And_Conditions', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'terms_cond', 'terms_cond', 'CharField(1000)', 'varchar(1000)', 'Optional', 'Manual User Input', '-', '-', 'Payment, freight, and supply terms. Nullable. Max 1000 characters.'),
        ('Sales Order', 'Sales_Order_Header', 'Remarks', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'remarks', 'remarks', 'CharField(500)', 'varchar(500)', 'Optional', 'Manual User Input', '-', '-', 'Internal order remarks. Nullable. Max 500 characters.'),
        ('Sales Order', 'Sales_Order_Header', 'Product_Amount', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'prod_amt', 'Virtual / Calculated', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Sum of product amounts across all order lines (SUM(lines__prod_amt)).'),
        ('Sales Order', 'Sales_Order_Header', 'Taxable_Value', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'taxable_val', 'taxable_val', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Sum of taxable amounts across lines (SUM(lines__taxable_amt)). CHECK: taxable_val >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'CGST_Total', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'cgst_amt', 'cgst_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Sum of Central GST across lines (SUM(lines__cgst_amt)). CHECK: cgst_amt >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'SGST_Total', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'sgst_amt', 'sgst_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Sum of State GST across lines (SUM(lines__sgst_amt)). CHECK: sgst_amt >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'IGST_Total', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'igst_amt', 'igst_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Sum of Integrated GST across lines (SUM(lines__igst_amt)). CHECK: igst_amt >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'Total_Order_Amount', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'total_amt', 'total_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Grand total amount = prod_amt + taxable_val + pkg_fwd + freight + oth_charges + cgst + sgst + igst + round_off. CHECK: total_amt >= 0.'),
        ('Sales Order', 'Sales_Order_Header', 'Financial_Year', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'financial_year', 'fy_id', 'ForeignKey', 'int unsigned', 'System Internal', 'System Auto-Generated', 'masters.FinancialYear', 'fy_id', 'Determined automatically from ord_rec_dt. Must be an open FY. ON DELETE PROTECT.'),
        ('Sales Order', 'Sales_Order_Header', 'Working_Year', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'working_year', 'working_year', 'CharField(9)', 'varchar(9)', 'System Internal', 'System Auto-Generated', '-', '-', 'Financial year string (e.g. "2026-27"). Set from financial_year.fy_display.'),
        ('Sales Order', 'Sales_Order_Header', 'Document_File_Name', 'TrnSlsOrdHed', 'TrnSlsOrdHed', 'document_path', 'document_path', 'CharField(150)', 'varchar(150)', 'Optional', 'Manual User Input / File', '-', '-', 'Relative path of uploaded PO document (e.g. sales_order_documents/file.pdf). Max 150 chars.'),

        # Sales_Order_Products
        ('Sales Order', 'Sales_Order_Products', 'Order_Reference_ID *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'order', 'order_id', 'ForeignKey', 'int unsigned', 'Required', 'Foreign Key Link', 'transactions.TrnSlsOrdHed', 'order_id', 'Foreign key linking line to TrnSlsOrdHed. ON DELETE CASCADE.'),
        ('Sales Order', 'Sales_Order_Products', 'Product_Name *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'product', 'prod_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstProd', 'prod_name', 'References MstProd. User enters Product Name; import maps to prod_id PK. Must be linked to Customer in MstCustProd. ON DELETE PROTECT.'),
        ('Sales Order', 'Sales_Order_Products', 'Packing_Style *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'packing_style', 'pkg_style_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstPkgStyle', 'pkg_style_name', 'References MstPkgStyle. User enters Packing Style Name. Must match product item type (pkg_type_id == prod_type_id). ON DELETE PROTECT.'),
        ('Sales Order', 'Sales_Order_Products', 'Order_Qty_Lakhs *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'order_qty', 'order_qty', 'DecimalField(10, 2)', 'decimal(10, 2)', 'Required', 'Manual User Input', '-', '-', 'Order quantity entered in Lakhs (1 Lakh = 100,000 units). CHECK: order_qty > 0.'),
        ('Sales Order', 'Sales_Order_Products', 'Rate *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'rate', 'rate', 'DecimalField(5, 2)', 'decimal(5, 2)', 'Required', 'Manual User Input', '-', '-', 'Price per unit or per pack. CHECK: rate > 0. CHECK: UNIQUE(order, product, packing_style, rate).'),
        ('Sales Order', 'Sales_Order_Products', 'GST_Type *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'gst_type', 'gst_type', 'CharField(20)', 'varchar(20)', 'Required', 'Manual User Input', '-', '-', 'Tax type. Choices: CGST_SGST (intra-state), IGST (inter-state), EXEMPTED (0%).'),
        ('Sales Order', 'Sales_Order_Products', 'GST_Percentage *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'gst_per', 'gst_per', 'DecimalField(5, 2)', 'decimal(5, 2)', 'Required', 'Manual User Input', '-', '-', 'Applicable GST percentage (e.g. 12.00, 18.00). CHECK: 0 <= gst_per <= 100.'),
        ('Sales Order', 'Sales_Order_Products', 'Export_Type *', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'export_type', 'export_type', 'CharField(100)', 'varchar(100)', 'Required', 'Manual User Input', '-', '-', 'Export/market classification. Typically "DOMESTIC" or "EXPORT". Max 100 chars.'),
        ('Sales Order', 'Sales_Order_Products', 'HSN_Code', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'hsn_no', 'hsn_no', 'CharField(50)', 'varchar(50)', 'Master Retrieved', 'Master Retrieved', 'masters.MstProd', 'hsn_code', 'Fetched automatically from MstProd.hsn_code upon saving. Product must have valid HSN.'),
        ('Sales Order', 'Sales_Order_Products', 'Packing_Value', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'pkg_style_value', 'Virtual / Reference', 'PositiveIntegerField', 'int unsigned', 'Master Retrieved', 'Master Retrieved', 'masters.MstPkgStyle', 'pkg_style_value', 'Number of tablet/capsule units per package (e.g. 10, 100). Used in taxable amount formula.'),
        ('Sales Order', 'Sales_Order_Products', 'Order_Qty_Nos', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'ord_qty_nos', 'ord_qty_nos', 'DecimalField(12, 0)', 'decimal(12, 0)', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: order_qty * 100,000. CHECK: ord_qty_nos >= 0.'),
        ('Sales Order', 'Sales_Order_Products', 'Taxable_Amount', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'taxable_amt', 'taxable_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: (ord_qty_nos / pkg_style_value) * rate. CHECK: taxable_amt >= 0.'),
        ('Sales Order', 'Sales_Order_Products', 'Product_Amount', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'prod_amt', 'prod_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: rate * ord_qty_nos. Line revenue before taxes.'),
        ('Sales Order', 'Sales_Order_Products', 'CGST_Amount', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'cgst_amt', 'cgst_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'If gst_type == "CGST_SGST": 50% of (prod_amt * gst_per / 100); else 0.00.'),
        ('Sales Order', 'Sales_Order_Products', 'SGST_Amount', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'sgst_amt', 'sgst_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'If gst_type == "CGST_SGST": 50% of (prod_amt * gst_per / 100); else 0.00.'),
        ('Sales Order', 'Sales_Order_Products', 'IGST_Amount', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'igst_amt', 'igst_amt', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'If gst_type == "IGST": 100% of (prod_amt * gst_per / 100); else 0.00.'),
        ('Sales Order', 'Sales_Order_Products', 'Total_Line_Amount', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'total_line_amt', 'Virtual / Calculated', 'DecimalField(12, 2)', 'decimal(12, 2)', 'Calculated', 'Application Calculated', '-', '-', 'Line total: prod_amt + taxable_amt + cgst_amt + sgst_amt + igst_amt.'),
        ('Sales Order', 'Sales_Order_Products', 'Remaining_Qty_Lakhs', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'remaining_qty', 'remaining_qty', 'DecimalField(10, 2)', 'decimal(10, 2)', 'System Internal', 'System Auto-Generated', '-', '-', 'Initial value equals order_qty. Decreased as batches are allocated. CHECK: remaining_qty >= 0.'),
        ('Sales Order', 'Sales_Order_Products', 'Is_Completed', 'TrnSlsOrdDtl1', 'TrnSlsOrdDtl1', 'is_completed', 'is_completed', 'BooleanField', 'tinyint(1)', 'System Internal', 'System Auto-Generated', '-', '-', 'Default FALSE. Automatically set to TRUE when remaining_qty reaches 0.'),

        # Dispatch_Schedule
        ('Sales Order', 'Dispatch_Schedule', 'Order_Reference_ID *', 'TrnSlsOrdDtl2', 'TrnSlsOrdDtl2', 'order', 'order_id', 'ForeignKey', 'int unsigned', 'Required', 'Foreign Key Link', 'transactions.TrnSlsOrdHed', 'order_id', 'Links dispatch tranche to TrnSlsOrdHed. ON DELETE CASCADE.'),
        ('Sales Order', 'Dispatch_Schedule', 'Product_Name *', 'TrnSlsOrdDtl2', 'TrnSlsOrdDtl2', 'product', 'prod_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstProd', 'prod_name', 'References MstProd. Matches ordered product. ON DELETE PROTECT.'),
        ('Sales Order', 'Dispatch_Schedule', 'Dispatch_Schedule_Date *', 'TrnSlsOrdDtl2', 'TrnSlsOrdDtl2', 'disp_sche_dt', 'disp_sche_dt', 'DateField', 'date', 'Required', 'Manual User Input', '-', '-', 'Planned shipment tranche date. CHECK: disp_sche_dt >= ord_rec_dt. CHECK: UNIQUE(order, product, disp_sche_dt).'),
        ('Sales Order', 'Dispatch_Schedule', 'Dispatch_Qty_Lakhs *', 'TrnSlsOrdDtl2', 'TrnSlsOrdDtl2', 'disp_qty', 'disp_qty', 'DecimalField(10, 2)', 'decimal(10, 2)', 'Required', 'Manual User Input', '-', '-', 'Quantity to dispatch in Lakhs. CHECK: disp_qty > 0. Sum across all dispatches MUST equal line order_qty.'),
        ('Sales Order', 'Dispatch_Schedule', 'Dispatch_Qty_Nos', 'TrnSlsOrdDtl2', 'TrnSlsOrdDtl2', 'disp_qty_nos', 'Property', 'DecimalField(12, 0)', 'decimal(12, 0)', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: disp_qty * 100,000.'),
        ('Sales Order', 'Dispatch_Schedule', 'Remarks', 'TrnSlsOrdDtl2', 'TrnSlsOrdDtl2', 'remarks', 'remarks', 'CharField(20)', 'varchar(20)', 'Optional', 'Manual User Input', '-', '-', 'Delivery instructions or batch notes. Max 20 characters.'),
    ]

    for row_idx, r_data in enumerate(so_mapping_data, start=5):
        for col_idx, val in enumerate(r_data, start=1):
            ws_so.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_so, row_idx, map_specs, is_zebra=(row_idx % 2 == 0))

    ws_so.freeze_panes = 'A5'
    autofit_columns(ws_so, 1, 14, default_width=16)

    # Sheet 3: Batch_Allocation_Mapping
    ws_ba = wb.create_sheet('Batch_Allocation_Mapping')
    style_banner(
        ws_ba,
        'PharmaERP Database Mapping — Batch Allocation Module',
        'Models: TrnBatchHed (Allocation Run Header) | TrnBatchDtl (Physical Batch Lines)',
        14
    )
    render_table_headers(ws_ba, map_specs, start_row=3)

    ba_mapping_data = [
        # Batch_Allocation_Header
        ('Batch Allocation', 'Batch_Allocation_Header', 'Allocation_Reference_ID *', 'TrnBatchHed', 'TrnBatchHed', 'batch_id', 'batch_id', 'AutoField (PK)', 'int unsigned AUTO_INCREMENT', 'Required (Import Key)', 'System Auto-Generated / Import Key', '-', 'Virtual linking ID in Excel', 'Primary key of allocation header run. Links header to batch detail rows.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Customer_Name *', 'TrnBatchHed', 'TrnBatchHed', 'customer', 'cust_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstCust', 'cust_name', 'Customer owning the sales order. References MstCust. ON DELETE PROTECT.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Sales_Order_PO_No *', 'TrnBatchHed', 'TrnBatchHed', 'order', 'order_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input / Ref', 'transactions.TrnSlsOrdHed', 'cust_ord_id', 'Sales Order PO number. Import maps to TrnSlsOrdHed.order_id PK. ON DELETE CASCADE.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Product_Name *', 'TrnBatchHed', 'TrnBatchHed', 'product', 'prod_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstProd', 'prod_name', 'Product being allocated. Also determines order_line (TrnSlsOrdDtl1). ON DELETE PROTECT.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Partial_Allocation_YN *', 'TrnBatchHed', 'TrnBatchHed', 'partial_yn', 'partial_yn', 'CharField(1)', 'varchar(1)', 'Required', 'Manual User Input', '-', '-', 'Choices: "Y" (partial allocation of order line) or "N" (full allocation of remaining qty). CHECK: partial_yn IN ("Y", "N").'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Partial_Qty_Lakhs', 'TrnBatchHed', 'TrnBatchHed', 'partial_qty_l', 'partial_qty_l', 'DecimalField(12, 5)', 'decimal(12, 5)', 'Conditional', 'Manual User Input', '-', '-', 'Required if partial_yn == "Y". Must be > 0 and <= sales order line remaining_qty. Nullable if "N".'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Batch_Size_Lakhs *', 'TrnBatchHed', 'TrnBatchHed', 'batch_size_l', 'batch_size_l', 'DecimalField(12, 5)', 'decimal(12, 5)', 'Required', 'Manual User Input', '-', '-', 'Standard individual batch size in Lakhs. CHECK: batch_size_l > 0. Cannot exceed target allocation quantity.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Batch_Start_No', 'TrnBatchHed', 'TrnBatchHed', 'batch_start_no', 'Form / Computed', 'IntegerField', 'int', 'Optional', 'Manual User Input / Auto', '-', '-', 'Custom sequence number start. If blank, system finds MAX(batch_no) for abbreviation and adds 1.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'MFG_Date * (MMM-YYYY)', 'TrnBatchDtl', 'TrnBatchDtl', 'mfg_dt', 'mfg_dt', 'CharField(8)', 'varchar(8)', 'Required', 'Manual User Input', '-', '-', 'Manufacturing month/year, formatted as MMM-YYYY (e.g. "JUN-2026"). Stored on generated batch lines.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'EXP_Date * (MMM-YYYY)', 'TrnBatchDtl', 'TrnBatchDtl', 'exp_dt', 'exp_dt', 'CharField(8)', 'varchar(8)', 'Required', 'Manual User Input', '-', '-', 'Expiry month/year, formatted as MMM-YYYY (e.g. "MAY-2028"). Must be strictly after mfg_dt.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Remarks_Notes', 'TrnBatchHed', 'TrnBatchHed', 'remarks', 'Virtual / Reference', 'CharField(250)', 'varchar(250)', 'Optional', 'Manual User Input', '-', '-', 'Reference notes describing allocation run purpose.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Batch_Abbreviation', 'TrnBatchHed', 'TrnBatchHed', 'batch_abbr', 'batch_abbr', 'CharField(3)', 'varchar(3)', 'Master Retrieved', 'Master Retrieved', 'masters.MstCustProd', 'batch_abbr', 'Retrieved from MstCustProd for Customer + Product. Must be exactly 3 uppercase characters.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Batch_Size_Nos', 'TrnBatchHed', 'TrnBatchHed', 'batch_size_n', 'batch_size_n', 'DecimalField(12, 0)', 'decimal(12, 0)', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: batch_size_l * 100,000. Batch size in numbers/units.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Partial_Qty_Nos', 'TrnBatchHed', 'TrnBatchHed', 'partial_qty_n', 'partial_qty_n', 'DecimalField(12, 0)', 'decimal(12, 0)', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: partial_qty_l * 100,000 if partial_yn == "Y", else null.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Target_Allocation_Qty_Lakhs', 'TrnBatchHed', 'TrnBatchHed', 'target_qty_l', 'Computed Property', 'DecimalField(12, 5)', 'decimal(12, 5)', 'Calculated', 'Application Calculated', '-', '-', 'Target quantity to allocate: partial_qty_l if partial_yn == "Y" else order line remaining_qty.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Estimated_Batch_Count', 'TrnBatchHed', 'TrnBatchHed', 'batch_count', 'Computed Property', 'IntegerField', 'int', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: CEIL(Target_Allocation_Qty_Nos / Batch_Size_Nos). Number of batches to generate.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Batch_From', 'TrnBatchHed', 'TrnBatchHed', 'batch_from', 'batch_from', 'IntegerField', 'int', 'System Internal', 'System Auto-Generated', '-', '-', 'Starting integer sequence number (e.g. 101). CHECK: batch_from <= batch_to.'),
        ('Batch Allocation', 'Batch_Allocation_Header', 'Batch_To', 'TrnBatchHed', 'TrnBatchHed', 'batch_to', 'batch_to', 'IntegerField', 'int', 'System Internal', 'System Auto-Generated', '-', '-', 'Ending integer sequence number (e.g. 105). Equal to batch_from + batch_count - 1.'),

        # Batch_Allocation_Details
        ('Batch Allocation', 'Batch_Allocation_Details', 'Allocation_Reference_ID *', 'TrnBatchDtl', 'TrnBatchDtl', 'batch', 'batch_id', 'ForeignKey', 'int unsigned', 'Required', 'Foreign Key Link', 'transactions.TrnBatchHed', 'batch_id', 'Links physical batch line to header allocation run. ON DELETE CASCADE.'),
        ('Batch Allocation', 'Batch_Allocation_Details', 'Batch_Number *', 'TrnBatchDtl', 'TrnBatchDtl', 'batch_no', 'batch_no', 'CharField(15)', 'varchar(15)', 'Required / Generated', 'System Auto-Generated / Manual', '-', '-', 'Physical batch number. Format: [Batch_Abbr] + [Sequence] (e.g. "PAR101"). UNIQUE across entire ERP.'),
        ('Batch Allocation', 'Batch_Allocation_Details', 'Batch_Qty_Lakhs *', 'TrnBatchDtl', 'TrnBatchDtl', 'batch_qty_l', 'batch_qty_l', 'DecimalField(12, 5)', 'decimal(12, 5)', 'Required', 'Application Calculated', '-', '-', 'Quantity allocated to this physical batch in Lakhs. Standard size for initial batches; remainder for last batch. CHECK: batch_qty_l > 0.'),
        ('Batch Allocation', 'Batch_Allocation_Details', 'Batch_Qty_Nos', 'TrnBatchDtl', 'TrnBatchDtl', 'batch_qty_n', 'batch_qty_n', 'DecimalField(12, 0)', 'decimal(12, 0)', 'Calculated', 'Application Calculated', '-', '-', 'Calculated: batch_qty_l * 100,000. Quantity in numbers/units. CHECK: batch_qty_n >= 0.'),
        ('Batch Allocation', 'Batch_Allocation_Details', 'MFG_Date * (MMM-YYYY)', 'TrnBatchDtl', 'TrnBatchDtl', 'mfg_dt', 'mfg_dt', 'CharField(8)', 'varchar(8)', 'Required', 'Manual User Input / Inherited', '-', '-', 'Manufacturing month (MMM-YYYY, e.g. "JUN-2026"). Inherited from allocation header.'),
        ('Batch Allocation', 'Batch_Allocation_Details', 'EXP_Date * (MMM-YYYY)', 'TrnBatchDtl', 'TrnBatchDtl', 'exp_dt', 'exp_dt', 'CharField(8)', 'varchar(8)', 'Required', 'Manual User Input / Inherited', '-', '-', 'Expiry month (MMM-YYYY, e.g. "MAY-2028"). Inherited from allocation header.'),
        ('Batch Allocation', 'Batch_Allocation_Details', 'Log_Sheet_Flag', 'TrnBatchDtl', 'TrnBatchDtl', 'log_sheet_flg', 'log_sheet_flg', 'CharField(1)', 'varchar(1)', 'System Internal', 'System Auto-Generated', '-', '-', 'Choices: "Y" or "N". Initial default "N". Automatically updated to "Y" when log sheet(s) are completed in production.'),
    ]

    for row_idx, r_data in enumerate(ba_mapping_data, start=5):
        for col_idx, val in enumerate(r_data, start=1):
            ws_ba.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_ba, row_idx, map_specs, is_zebra=(row_idx % 2 == 0))

    ws_ba.freeze_panes = 'A5'
    autofit_columns(ws_ba, 1, 14, default_width=16)

    # Sheet 4: Log_Sheet_Mapping
    ws_ls = wb.create_sheet('Log_Sheet_Mapping')
    style_banner(
        ws_ls,
        'PharmaERP Database Mapping — Log Sheet (Production Log) Module',
        'Model: TrnLogSheet (Trn_LogSheet) | Granulation production record linking batch to section, shift, and date.',
        14
    )
    render_table_headers(ws_ls, map_specs, start_row=3)

    ls_mapping_data = [
        ('Log Sheet', 'Log_Sheet_Records', 'Log_Sheet_Reference_ID *', 'TrnLogSheet', 'Trn_LogSheet', 'logsheet_id', 'logsheet_id', 'AutoField (PK)', 'int unsigned AUTO_INCREMENT', 'Required (Import Key)', 'System Auto-Generated / Import Key', '-', 'Virtual linking ID in Excel', 'Primary key of granulation log sheet record. Generated upon database save.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Granulation_Date *', 'TrnLogSheet', 'Trn_LogSheet', 'gran_dt', 'gran_dt', 'DateField', 'date', 'Required', 'Manual User Input', '-', '-', 'Production granulation date. Cannot be in the future (gran_dt <= Today). Must fall within open Financial Year.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Section_Name *', 'TrnLogSheet', 'Trn_LogSheet', 'section', 'section_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstSection', 'section_name', 'References MstSection. Must be a valid granulation section: "Granulation-I" or "Granulation-II". ON DELETE PROTECT.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Shift *', 'TrnLogSheet', 'Trn_LogSheet', 'shift_id', 'shift_id', 'CharField(5)', 'varchar(5)', 'Required', 'Manual User Input', '-', '-', 'Production shift. Choices: "Day" or "Night". CHECK: shift_id IN ("Day", "Night").'),
        ('Log Sheet', 'Log_Sheet_Records', 'Customer_Name *', 'TrnLogSheet', 'Trn_LogSheet', 'customer', 'cust_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstCust', 'cust_name', 'Customer for whom batch is produced. Must match batch customer. ON DELETE PROTECT.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Product_Name *', 'TrnLogSheet', 'Trn_LogSheet', 'product', 'prod_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstProd', 'prod_name', 'Product manufactured. Must match batch product and be linked to customer in MstCustProd. ON DELETE PROTECT.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Batch_Number *', 'TrnLogSheet', 'Trn_LogSheet', 'batch_line', 'batch_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input / Ref', 'transactions.TrnBatchDtl', 'batch_no', 'References physical batch line (TrnBatchDtl.dtl_id). Batch must have log_sheet_flg == "N". ON DELETE PROTECT.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Layer_Colour_Slot *', 'TrnLogSheet', 'Trn_LogSheet', 'layer_slot', 'layer_slot', 'CharField(1)', 'varchar(1)', 'Required', 'Manual User Input', '-', '-', 'Choices: "S" (Single Layer), "1" (First Colour), "2" (Second Colour). CHECK: UNIQUE(batch_line, layer_slot).'),
        ('Log Sheet', 'Log_Sheet_Records', 'Blending_Date', 'TrnLogSheet', 'Trn_LogSheet', 'blend_dt', 'blend_dt', 'DateField', 'date', 'Optional', 'Manual User Input', '-', '-', 'Date when blending stage was completed. Optional / Nullable.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Tablet_Layer', 'TrnLogSheet', 'Trn_LogSheet', 'tablet_layer', 'Virtual / Reference', 'CharField(10)', 'varchar(10)', 'Master Retrieved', 'Master Retrieved', 'masters.MstProd', 'tablet_layer', 'Retrieved from MstProd. Values: "Single" or "Double". Governs whether 1 or 2 log sheets are required.'),
        ('Log Sheet', 'Log_Sheet_Records', 'First_Colour', 'TrnLogSheet', 'Trn_LogSheet', 'first_color', 'Virtual / Reference', 'ForeignKey', 'int unsigned', 'Master Retrieved', 'Master Retrieved', 'masters.MstColor', 'color_name', 'First layer color name from MstProd.first_color (e.g. "White", "Pink").'),
        ('Log Sheet', 'Log_Sheet_Records', 'Second_Colour', 'TrnLogSheet', 'Trn_LogSheet', 'second_color', 'Virtual / Reference', 'ForeignKey', 'int unsigned', 'Master Retrieved', 'Master Retrieved', 'masters.MstColor', 'color_name', 'Second layer color name from MstProd.second_color for double-layer tablets.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Batch_Qty_Lakhs', 'TrnLogSheet', 'Trn_LogSheet', 'batch_qty_l', 'Virtual / Reference', 'DecimalField(12, 5)', 'decimal(12, 5)', 'Master Retrieved', 'Master Retrieved', 'transactions.TrnBatchDtl', 'batch_qty_l', 'Total physical batch size in Lakhs retrieved from TrnBatchDtl.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Batch_Qty_Nos', 'TrnLogSheet', 'Trn_LogSheet', 'batch_qty_n', 'Virtual / Reference', 'DecimalField(12, 0)', 'decimal(12, 0)', 'Master Retrieved', 'Master Retrieved', 'transactions.TrnBatchDtl', 'batch_qty_n', 'Total physical batch size in numbers retrieved from TrnBatchDtl.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Slot_Qty_Lakhs', 'TrnLogSheet', 'Trn_LogSheet', 'slot_qty_l', 'Computed Property', 'DecimalField(12, 5)', 'decimal(12, 5)', 'Calculated', 'Application Calculated', '-', '-', 'Quantity for this specific layer slot. For Single layer = Batch_Qty_Lakhs; For Double layer = split per logsheet_split_batch_qty.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Slot_Qty_Nos', 'TrnLogSheet', 'Trn_LogSheet', 'slot_qty_n', 'Computed Property', 'DecimalField(12, 0)', 'decimal(12, 0)', 'Calculated', 'Application Calculated', '-', '-', 'Quantity in numbers for this layer slot. For Single layer = Batch_Qty_Nos; For Double layer = split per logsheet_split_batch_qty.'),
        ('Log Sheet', 'Log_Sheet_Records', 'MFG_Date (MMM-YYYY)', 'TrnBatchDtl', 'TrnBatchDtl', 'mfg_dt', 'mfg_dt', 'CharField(8)', 'varchar(8)', 'Master Retrieved / Update', 'Master Retrieved', 'transactions.TrnBatchDtl', 'mfg_dt', 'Manufacturing month from batch allocation line (MMM-YYYY). Verified and updated upon log sheet save.'),
        ('Log Sheet', 'Log_Sheet_Records', 'EXP_Date (MMM-YYYY)', 'TrnBatchDtl', 'TrnBatchDtl', 'exp_dt', 'exp_dt', 'CharField(8)', 'varchar(8)', 'Master Retrieved / Update', 'Master Retrieved', 'transactions.TrnBatchDtl', 'exp_dt', 'Expiry month from batch allocation line (MMM-YYYY). Verified and updated upon log sheet save.'),
        ('Log Sheet', 'Log_Sheet_Records', 'DPR_Flag', 'TrnLogSheet', 'Trn_LogSheet', 'dpr_flg', 'dpr_flg', 'CharField(1)', 'varchar(1)', 'System Internal', 'System Auto-Generated', '-', '-', 'Choices: "Y" or "N". Default "N". Automatically set to "Y" when Daily Production Report (TrnDpr) is created for this log sheet.'),
        ('Log Sheet', 'Log_Sheet_Records', 'RM_Dispensing_Flag', 'TrnLogSheet', 'Trn_LogSheet', 'rm_disp_flg', 'rm_disp_flg', 'CharField(1)', 'varchar(1)', 'System Internal', 'System Auto-Generated', '-', '-', 'Choices: "Y" or "N". Default "N". Set to "Y" when all BOM stages have at least one RM dispensing record.'),
        ('Log Sheet', 'Log_Sheet_Records', 'Batch_Completed_Status', 'TrnBatchDtl', 'TrnBatchDtl', 'log_sheet_flg', 'log_sheet_flg', 'CharField(1)', 'varchar(1)', 'System Internal', 'System Auto-Generated', 'transactions.TrnBatchDtl', 'log_sheet_flg', 'Updated on TrnBatchDtl: "Y" when single layer is logged, or when BOTH slots 1 & 2 are logged for double layer.'),
    ]

    for row_idx, r_data in enumerate(ls_mapping_data, start=5):
        for col_idx, val in enumerate(r_data, start=1):
            ws_ls.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_ls, row_idx, map_specs, is_zebra=(row_idx % 2 == 0))

    ws_ls.freeze_panes = 'A5'
    autofit_columns(ws_ls, 1, 14, default_width=16)

    # Sheet 5: RM_Dispensing_Mapping
    ws_rm = wb.create_sheet('RM_Dispensing_Mapping')
    style_banner(
        ws_rm,
        'PharmaERP Database Mapping — Raw Material Dispensing Module',
        'Models: TrnlssHed (Trn_lssHed Header) | TrnlssDtl (Trn_lssDtl Item Lines) | Inventory Stock Deduction',
        14
    )
    render_table_headers(ws_rm, map_specs, start_row=3)

    rm_mapping_data = [
        # RM_Dispensing_Header
        ('RM Dispensing', 'RM_Dispensing_Header', 'Dispensing_Reference_ID *', 'TrnlssHed', 'Trn_lssHed', 'dispensing_id', 'dispensing_id', 'AutoField (PK)', 'int unsigned AUTO_INCREMENT', 'Required (Import Key)', 'System Auto-Generated / Import Key', '-', 'Virtual linking ID in Excel', 'Primary key of RM dispensing record. Links header to detail item lines.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Dispensing_Date *', 'TrnlssHed', 'Trn_lssHed', 'dispensing_dt', 'dispensing_dt', 'DateField', 'date', 'Required', 'Manual User Input', '-', '-', 'Date when raw materials were issued. Must not be in the future (Date <= Today). Must fall in open Financial Year.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Customer_Name *', 'TrnlssHed', 'Trn_lssHed', 'customer', 'cust_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstCust', 'cust_name', 'Customer for whom batch is being manufactured. ON DELETE PROTECT.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Product_Name *', 'TrnlssHed', 'Trn_lssHed', 'product', 'prod_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstProd', 'prod_name', 'Product manufactured. Must be linked to customer in MstCustProd. ON DELETE PROTECT.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Batch_Number *', 'TrnlssHed', 'Trn_lssHed', 'batch_line', 'batch_line_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input / Ref', 'transactions.TrnLogSheet', 'batch_line__batch_no', 'References TrnLogSheet via batch line. Must have existing log sheet in ERP.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Specification_Name', 'TrnlssHed', 'Trn_lssHed', 'specification', 'specification_id', 'ForeignKey', 'int unsigned', 'Optional / Auto', 'Master Retrieved / User', 'masters.MstBomRmHed', 'spec_name', 'BOM Specification defining bill of materials. If omitted, latest active spec for Cust+Prod is used.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Machine_Name *', 'TrnlssHed', 'Trn_lssHed', 'machine', 'machine_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstMachine', 'machine_name', 'Manufacturing machine used for processing (e.g. RMG, Blender). ON DELETE PROTECT.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'No_Of_Lots *', 'TrnlssHed', 'Trn_lssHed', 'lot_no', 'lot_no', 'IntegerField', 'int', 'Required', 'Manual User Input', '-', '-', 'Number of production lots dispensed. Minimum 1.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Dispensed_By *', 'TrnlssHed', 'Trn_lssHed', 'dispensed_by', 'dispensed_by', 'CharField(30)', 'varchar(30)', 'Required', 'Manual User Input', '-', '-', 'Name of issuing chemist/storekeeper dispensing materials.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Worker_Name *', 'TrnlssHed', 'Trn_lssHed', 'worker_name', 'worker_name', 'CharField(30)', 'varchar(30)', 'Required', 'Manual User Input', '-', '-', 'Name of operator receiving materials.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Checked_By', 'TrnlssHed', 'Trn_lssHed', 'checked_by', 'checked_by', 'CharField(30)', 'varchar(30)', 'Optional', 'Manual User Input', '-', '-', 'Name of supervising pharmacist checking weights.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Verified_By', 'TrnlssHed', 'Trn_lssHed', 'verified_by', 'verified_by', 'CharField(30)', 'varchar(30)', 'Optional', 'Manual User Input', '-', '-', 'Name of QA officer verifying reconciliation.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Remarks', 'TrnlssHed', 'Trn_lssHed', 'remarks', 'remarks', 'CharField(250)', 'varchar(250)', 'Optional', 'Manual User Input', '-', '-', 'General dispensing notes.'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'Effective_Batch_Size_Lakhs', 'TrnlssHed', 'Trn_lssHed', 'batch_size_l', 'Computed Property', 'DecimalField(12, 5)', 'decimal(12, 5)', 'Auto-Master', 'Application Calculated', 'transactions.TrnBatchDtl', 'batch_qty_l', 'Effective batch size in Lakhs retrieved from Log Sheet (accounts for Single vs Double layer split).'),
        ('RM Dispensing', 'RM_Dispensing_Header', 'RM_Dispensing_Completed_Status', 'TrnLogSheet', 'Trn_LogSheet', 'rm_disp_flg', 'rm_disp_flg', 'CharField(1)', 'varchar(1)', 'System Internal', 'System Auto-Generated', 'transactions.TrnLogSheet', 'rm_disp_flg', 'Updated to "Y" on TrnLogSheet when all BOM stages have recorded dispensing.'),

        # RM_Dispensing_Items
        ('RM Dispensing', 'RM_Dispensing_Items', 'Dispensing_Reference_ID *', 'TrnlssDtl', 'Trn_lssDtl', 'dispensing', 'dispensing_id', 'ForeignKey', 'int unsigned', 'Required', 'Foreign Key Link', 'transactions.TrnlssHed', 'dispensing_id', 'Links detail item line to header dispensing record. ON DELETE CASCADE.'),
        ('RM Dispensing', 'RM_Dispensing_Items', 'Stage_Name *', 'TrnlssDtl', 'Trn_lssDtl', 'stage', 'stage_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstPdnStage', 'stage_name', 'Manufacturing stage (e.g. Dry Mixing, Pasting, Lubrication). Must match BOM. ON DELETE PROTECT.'),
        ('RM Dispensing', 'RM_Dispensing_Items', 'Item_Name *', 'TrnlssDtl', 'Trn_lssDtl', 'item', 'item_id', 'ForeignKey', 'int unsigned', 'Required', 'Manual User Input', 'masters.MstItem', 'item_name', 'Raw material item issued. Must be defined in BOM specification for this stage. ON DELETE PROTECT.'),
        ('RM Dispensing', 'RM_Dispensing_Items', 'Additional_Qty', 'TrnlssDtl', 'Trn_lssDtl', 'issue_add_qty', 'issue_add_qty', 'DecimalField(12, 3)', 'decimal(12, 3)', 'Optional', 'Manual User Input', '-', '-', 'Optional extra quantity issued over standard BOM formula. Default 0.000.'),
        ('RM Dispensing', 'RM_Dispensing_Items', 'Issue_Date', 'TrnlssDtl', 'Trn_lssDtl', 'issue_date', 'issue_date', 'DateField', 'date', 'Optional', 'Manual User Input / Inherited', '-', '-', 'Date when this specific item was issued. Defaults to dispensing date.'),
        ('RM Dispensing', 'RM_Dispensing_Items', 'Line_Remarks', 'TrnlssDtl', 'Trn_lssDtl', 'remarks', 'remarks', 'CharField(20)', 'varchar(20)', 'Optional', 'Manual User Input', '-', '-', 'Brief line notes (max 20 chars).'),
        ('RM Dispensing', 'RM_Dispensing_Items', 'Standard_Issue_Qty', 'TrnlssDtl', 'Trn_lssDtl', 'issue_qty', 'issue_qty', 'DecimalField(12, 3)', 'decimal(12, 3)', 'Calculated', 'Application Calculated', '-', '-', 'Standard required formula quantity = (qty_per_lakh * effective_batch_size_l). Posts deduction to inventory.'),
        ('RM Dispensing', 'RM_Dispensing_Items', 'Total_Dispensed_Qty', 'TrnlssDtl', 'Trn_lssDtl', 'total_qty', 'Computed Property', 'DecimalField(12, 3)', 'decimal(12, 3)', 'Calculated', 'Application Calculated', '-', '-', 'Total quantity dispensed = Standard_Issue_Qty + Additional_Qty. Deducted from warehouse balance.'),
    ]

    for row_idx, r_data in enumerate(rm_mapping_data, start=5):
        for col_idx, val in enumerate(r_data, start=1):
            ws_rm.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_rm, row_idx, map_specs, is_zebra=(row_idx % 2 == 0))

    ws_rm.freeze_panes = 'A5'
    autofit_columns(ws_rm, 1, 14, default_width=16)

    # Sheet 6: Master_Tables_Reference
    ws_mst = wb.create_sheet('Master_Tables_Reference')
    style_banner(
        ws_mst,
        'PharmaERP Master Tables Schema & Foreign Key Reference',
        'Database architecture of related master models providing lookup data for Sales Order, Batch Allocation, and Log Sheet.',
        8
    )

    mst_specs = [
        {'cat': 'REF', 'name': 'Master Entity Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Django Model Name', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Physical DB Table', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Primary Key Field', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Unique Business Key / Natural Key', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Display Name Field (Used in Excel)', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Referenced by Transaction Models', 'align': 'left', 'num_format': FMT_TEXT},
        {'cat': 'REF', 'name': 'Description & Business Role', 'align': 'left', 'num_format': FMT_TEXT},
    ]

    render_table_headers(ws_mst, mst_specs, start_row=3)

    master_summary_data = [
        ('Customer Master', 'MstCust', 'MstCust', 'cust_id (AutoField)', 'cust_name / short_name', 'cust_name', 'TrnSlsOrdHed, TrnBatchHed, TrnLogSheet, TrnSlsHed', 'Maintains customer business identity, billing address, state GST details, PAN, and contact credentials.'),
        ('Product Master', 'MstProd', 'MstProd', 'prod_id (AutoField)', 'prod_name', 'prod_name', 'TrnSlsOrdDtl1, TrnSlsOrdDtl2, TrnBatchHed, TrnLogSheet', 'Core pharmaceutical product catalogue. Defines tablet layer (Single/Double), colors, generic formula, UOM, and HSN code.'),
        ('Packing Style Master', 'MstPkgStyle', 'MstPkgStyle', 'pkg_style_id (AutoField)', 'pkg_style_name', 'pkg_style_name', 'TrnSlsOrdDtl1', 'Package configurations (e.g. 10x10 blister, 1000 container) and units per pack. Must match product item type.'),
        ('Customer-Product Linking', 'MstCustProd', 'MstCustProd', 'cust_prod_id (AutoField)', 'UNIQUE(customer, product)', 'batch_abbr', 'TrnBatchHed (source of batch_abbr)', 'Associates customer with approved product. Stores critical 3-character Batch Abbreviation used in batch numbering.'),
        ('Section Master', 'MstSection', 'MstSection', 'section_id (AutoField)', 'section_name', 'section_name', 'TrnLogSheet, TrnDpr', 'Manufacturing cleanroom sections. Log Sheet strictly validates against Granulation-I and Granulation-II.'),
        ('Financial Year Master', 'FinancialYear', 'FinancialYear', 'fy_id (AutoField)', 'fy_display (e.g. "2026-27")', 'fy_display', 'TrnSlsOrdHed, TrnInwHed, TrnSlsHed', 'Accounting financial year cycles. Transactions are only permitted in open financial years.'),
        ('Color Master', 'MstColor', 'MstColor', 'color_id (AutoField)', 'color_name', 'color_name', 'MstProd (first_color, second_color)', 'Standard approved tablet coating / layer colors (White, Pink, Blue, Yellow, etc.).'),
    ]

    for row_idx, m_row in enumerate(master_summary_data, start=5):
        for col_idx, val in enumerate(m_row, start=1):
            ws_mst.cell(row=row_idx, column=col_idx, value=val)
        apply_row_styling(ws_mst, row_idx, mst_specs, is_zebra=(row_idx % 2 == 0))

    ws_mst.freeze_panes = 'A5'
    autofit_columns(ws_mst, 1, 8, default_width=18)

    filepath = os.path.join(OUTPUT_DIR, 'PharmaERP_Excel_Import_Database_Mapping.xlsx')
    wb.save(filepath)
    print(f"[SUCCESS] Generated: {filepath}")

# -------------------------------------------------------------------------
# EXECUTE ALL GENERATORS
# -------------------------------------------------------------------------
if __name__ == '__main__':
    print("=" * 70)
    print("GENERATING PHARMAERP BULK IMPORT EXCEL SUITE")
    print("=" * 70)
    create_sales_order_template()
    create_batch_allocation_template()
    create_log_sheet_template()
    create_database_mapping_document()
    print("=" * 70)
    print(f"ALL 4 WORKBOOKS GENERATED SUCCESSFULLY IN: {OUTPUT_DIR}")
    print("=" * 70)
