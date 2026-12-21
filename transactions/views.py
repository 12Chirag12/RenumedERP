"""
transactions/views.py

════════════════════════════════════════════════════════════════
 FORM CONTRACT  (same idea as masters/views.py)
════════════════════════════════════════════════════════════════
InwardForm in ``transactions.forms`` implements:

    get_initial(self) -> dict
        Default inward date for new records; header snapshot when editing.

    save(self) -> TrnInwHed
        Atomic create of header + TrnInwDtl1 + TrnInwDtl2 rows.

Infrastructure mirrors masters: get_instance() for ?edit_pk= lookups.
════════════════════════════════════════════════════════════════
"""

from django.contrib import messages
from django.contrib.auth.decorators import login_required
from django.core.exceptions import ValidationError
from django.conf import settings
from django.db import models, transaction
from django.db.models import Prefetch, Q, Sum
from django.db.models.deletion import ProtectedError
from django import forms as django_forms
from django.http import JsonResponse, FileResponse, Http404
from django.shortcuts import get_object_or_404, redirect, render
from django.urls import reverse
from django.views.decorators.http import require_GET, require_POST
from django.views import View
from django.utils import timezone
from datetime import timedelta
import os

from django.utils.dateparse import parse_date
from decimal import Decimal, InvalidOperation, ROUND_HALF_UP

from transactions.excel_import import RMDispensingExcelImporter

from masters.models import (
    MstBomRmDtl,
    MstBomRmHed,
    MstCustProd,
    MstItem,
    MstMachine,
    MstOperator,
    MstPkgStyle,
    MstProd,
    MstProdCat,
    MstProdItemTestDtl,
    MstProdItemTestHed,
    MstSection,
    MstTest,
)
from masters.views import delete_object

from inventory.models import InventoryStock
from inventory.transaction_posting import reverse_inward_from_inventory, reverse_sales_invoice_from_inventory

from .constants import GRN_CATEGORY_IDS
from .forms import (
    BatchAllocationForm,
    batch_allocation_remaining_qty,
    CoaForm,
    next_coa_report_no,
    DprForm,
    InwardForm,
    LogSheetForm,
    PkgContForm,
    RmDispensingForm,
    SalesInvoiceForm,
    SalesOrderForm,
)
from .forms._constants import _SO_QTY_QUANTIZE
from .forms.sales_invoice import refresh_order_line_sale_completed
from .forms.shared_utils import _granulation_section_key, dpr_is_multi_batch_section
from .models import (
    COA_TYPE_FP,
    COA_TYPE_PM,
    COA_TYPE_RM,
    DPR_MACHINE_WORKING,
    LOGSHEET_LAYER_SLOT_FIRST,
    LOGSHEET_LAYER_SLOT_SECOND,
    LOGSHEET_LAYER_SLOT_SINGLE,
    LOGSHEET_SHIFT_DAY,
    LOGSHEET_SHIFT_NIGHT,
    TrnBatchDtl,
    TrnBatchHed,
    TrnCoaAssayDtl,
    TrnCoaHed,
    TrnCoaTestDtl,
    TrnDpr,
    TrnDprInputBatch,
    TrnInwDtl1,
    TrnInwDtl2,
    TrnInwHed,
    TrnLogSheet,
    TrnPkgCont,
    TrnSlsDtl1,
    TrnSlsDtl2,
    TrnSlsHed,
    TrnSlsOrdDtl1,
    TrnSlsOrdDtl2,
    TrnSlsOrdHed,
    TrnlssHed,
    TrnlssDtl,
    logsheet_split_batch_qty,
)
from .numbering import max_grn_sequence, suggested_register_no, max_grn_sequence_for_fy, suggested_grn_no, suggested_sales_invoice_no, max_invoice_sequence_for_fy
from .utils import get_or_create_financial_year_for_date


def get_instance(model, pk):
    """Return get_object_or_404(model, pk=pk) when pk is truthy, else None."""
    return get_object_or_404(model, pk=pk) if pk else None


def get_inward_edit_instance(pk):
    """
    Load TrnInwHed with header FKs plus all TrnInwDtl1 and TrnInwDtl2 rows
    for edit — same pattern as masters combined views (full snapshot for form.get_initial).
    """
    if not pk:
        return None
    lines_qs = TrnInwDtl1.objects.select_related('item', 'uom').order_by('dtl1_id')
    batches_qs = TrnInwDtl2.objects.select_related('product').order_by('dtl2_id')
    return get_object_or_404(
        TrnInwHed.objects.select_related(
            'customer', 'supplier', 'grn_category', 'transporter',
        ).prefetch_related(
            Prefetch('lines', queryset=lines_qs),
            Prefetch('batch_lines', queryset=batches_qs),
        ),
        pk=pk,
    )


def _current_march_window(today=None):
    from datetime import date

    today = today or timezone.localdate()
    if (today.month, today.day) >= (3, 30):
        return date(today.year, 3, 30), date(today.year + 1, 3, 30)
    return date(today.year - 1, 3, 30), date(today.year, 3, 30)


def _inward_recent_queryset(show_all=False):
    lines_qs = TrnInwDtl1.objects.select_related('item').order_by('dtl1_id')
    batches_qs = TrnInwDtl2.objects.select_related('product', 'item').order_by('dtl2_id')
    qs = (
        TrnInwHed.objects.select_related(
            'customer', 'supplier', 'grn_category', 'transporter',
        )
        .prefetch_related(
            Prefetch('lines', queryset=lines_qs),
            Prefetch('batch_lines', queryset=batches_qs),
        )
    )
    if not show_all:
        start_dt, end_dt = _current_march_window()
        qs = qs.filter(inward_dt__gte=start_dt, inward_dt__lte=end_dt)
    return qs.order_by('-inward_id')



def _inward_master_payload():
    products = list(
        MstProd.objects.order_by('prod_name').values('prod_id', 'prod_name')
    )
    grn_categories = list(
        MstProdCat.objects.filter(prod_cat_id__in=GRN_CATEGORY_IDS)
        .order_by('prod_cat_name')
        .values('prod_cat_id', 'prod_cat_name')
    )
    return {'products': products, 'grn_categories': grn_categories}


def _inward_ajax_urls():
    """Resolved paths for fetch() — avoids hard-coded URLs and SCRIPT_NAME issues."""
    return {
        'items': reverse('transactions:inward_items_ajax'),
        'itemMeta': reverse('transactions:inward_item_meta_ajax'),
        'nextNumbers': reverse('transactions:inward_next_numbers_ajax'),
        'suggestGrn': reverse('transactions:suggest_grn_api'),
    }


def _inward_number_suggest_payload():
    """Suggested next register / shared GRN sequence for new inward forms and client reset."""
    fy = get_or_create_financial_year_for_date(timezone.localdate())
    wy = fy.fy_display if fy else ''
    return {
        'register_no': suggested_register_no(),
        # Backward compatible field used by existing JS; now scoped per FY (working_year).
        'grn_seq': max_grn_sequence_for_fy(wy) + 1,
        'working_year': wy,
    }


@login_required
def inward_view(request):
    """
    GET  — blank form (default inward date) or edit snapshot when ?edit_pk= is set.
    POST — validate and save; re-render with errors on failure.
    """
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = get_inward_edit_instance(edit_pk) if edit_pk else None

    start_step = 1

    if request.method == 'POST':
        form = InwardForm(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            try:
                hed = form.save()
            except ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
            else:
                messages.success(
                    request,
                    f'Inward {"updated" if instance else "saved"} successfully. Internal ID {hed.inward_id}, GRN {hed.grn_no}.',
                )
                return redirect(f"{reverse('transactions:inward')}#inwForm")
        else:
            header_error_fields = {
                'inward_dt', 'customer', 'register_no', 'grn_category',
                'grn_no', 'supplier', 'inv_no', 'inv_dt', 'header_document',
                'transporter', 'vehicle_no', 'driver_name', 'driver_no',
            }
            has_header_errors = any(f in form.errors for f in header_error_fields)
            if not has_header_errors and 'lines_json' in form.errors:
                start_step = 2
            else:
                start_step = 1
    else:
        form = InwardForm(instance=instance)
        if instance:
            form.initial = form.get_initial()
        else:
            form.initial = {**form.get_initial(), **(form.initial or {})}

    inward_page_data = {
        'startStep': start_step,
        'isEdit': bool(instance),
        'numberSuggest': _inward_number_suggest_payload(),
    }
    from django.core.paginator import Paginator

    show_all = request.GET.get('show_all') == '1'
    page_obj = Paginator(_inward_recent_queryset(show_all=show_all), 50).get_page(request.GET.get('page'))
    ctx = {
        'form': form,
        'recent': page_obj,
        'page_obj': page_obj,
        'show_all': show_all,
        'edit_instance': instance,
        'start_step': start_step,
        'inward_ajax_urls': _inward_ajax_urls(),
        'inward_page_data': inward_page_data,
        **_inward_master_payload(),
    }
    return render(request, 'transactions/inward_form.html', ctx)


@login_required
def inward_delete_view(request, pk):
    if request.method != 'POST':
        return redirect('transactions:inward')
    hed = get_object_or_404(
        TrnInwHed.objects.select_related('financial_year').prefetch_related(
            'lines__item',
            'batch_lines',
        ),
        pk=pk,
    )
    fy = hed.financial_year
    if fy is not None and (not fy.is_open or fy.is_closed):
        messages.error(
            request,
            f'Cannot delete inward in a closed financial year ({fy.fy_display}).',
        )
        return redirect('transactions:inward')
    name = hed.grn_no
    try:
        with transaction.atomic():
            reverse_inward_from_inventory(hed)
            hed.delete()
        messages.success(request, f'"{name}" deleted successfully.')
    except ProtectedError as e:
        blocking = ', '.join(sorted({rel.__class__.__name__ for rel in e.protected_objects}))
        messages.error(
            request,
            f'Cannot delete "{name}" — it is referenced by: {blocking}.',
        )
    return redirect('transactions:inward')


@login_required
@require_GET
def inward_items_ajax(request):
    """Items filtered by GRN category (RM / PM) — matches MstItem.item_category."""
    cat = (request.GET.get('grn_cat') or '').strip().upper()
    if cat not in GRN_CATEGORY_IDS:
        return JsonResponse({'items': [], 'error': 'Invalid grn_cat'}, status=400)
    items = list(
        MstItem.objects.filter(item_category_id=cat)
        .order_by('item_name')
        .values('item_id', 'item_name')
    )
    return JsonResponse({'items': items})


@login_required
@require_GET
def inward_next_numbers_ajax(request):
    """Latest suggested register no. and shared GRN sequence (for form reset / client sync)."""
    p = _inward_number_suggest_payload()
    return JsonResponse(p)


@login_required
@require_GET
def inward_item_meta_ajax(request):
    try:
        pk = int(request.GET.get('item_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid item_id'}, status=400)
    try:
        item = MstItem.objects.select_related('uom', 'item_type').get(pk=pk)
    except MstItem.DoesNotExist:
        return JsonResponse({'error': 'Item not found'}, status=404)

    return JsonResponse({
        'item_id': item.pk,
        'maintain_batch': item.maintain_batch == 'Y',
        'uom_id': item.uom_id,
        'uom_name': item.uom.short_name if item.uom else '',
        'item_type_id': item.item_type_id,
        'mfg_date_enabled': item.mfg_date == 'Y',
        'exp_date_enabled': item.exp_date == 'Y',
        'last_purchase_rate': str(item.last_purchase_rate),
    })


class SuggestGRNView(View):
    """
    API: suggest next GRN number scoped by working_year.

    Query params:
      - grn_category_id: "RM" | "PM" (required)
      - inward_dt: "YYYY-MM-DD" (optional; used to derive FY)
      - working_year: "2025-26" (optional fallback if inward_dt omitted)
    """

    def get(self, request):
        gid = (request.GET.get('grn_category_id') or '').strip().upper()
        inward_dt_raw = (request.GET.get('inward_dt') or '').strip()
        wy = (request.GET.get('working_year') or '').strip()

        if gid not in GRN_CATEGORY_IDS:
            return JsonResponse({'error': 'Invalid grn_category_id'}, status=400)

        if inward_dt_raw:
            d = parse_date(inward_dt_raw)
            if not d:
                return JsonResponse({'error': 'Invalid inward_dt'}, status=400)
            fy = get_or_create_financial_year_for_date(d)
            wy = fy.fy_display if fy else ''
        else:
            wy = wy or (get_or_create_financial_year_for_date(timezone.localdate()).fy_display)

        seq = max_grn_sequence_for_fy(wy) + 1
        return JsonResponse({
            'working_year': wy,
            'grn_seq': seq,
            'grn_no': suggested_grn_no(gid, wy),
        })


def get_sales_order_edit_instance(pk):
    if not pk:
        return None
    lines_qs = TrnSlsOrdDtl1.objects.select_related('product', 'packing_style').order_by('dtl1_id')
    disp_qs = TrnSlsOrdDtl2.objects.select_related('product').order_by('disp_sche_dt', 'dtl2_id')
    return get_object_or_404(
        TrnSlsOrdHed.objects.select_related('customer', 'financial_year').prefetch_related(
            Prefetch('lines', queryset=lines_qs),
            Prefetch('dispatch_lines', queryset=disp_qs),
        ),
        pk=pk,
    )


def _sales_order_recent_queryset(show_all=False):
    qs = TrnSlsOrdHed.objects.select_related('customer').prefetch_related('lines')
    if not show_all:
        start_dt, end_dt = _current_march_window()
        qs = qs.filter(ord_rec_dt__gte=start_dt, ord_rec_dt__lte=end_dt)
    return qs.order_by('-order_id')


def _sales_order_products_payload():
    # Product dropdown is now customer-filtered via AJAX; keep empty payload for initial render.
    return []


def _sales_order_ajax_urls():
    return {
        'productMeta': reverse('transactions:sales_order_product_meta_ajax'),
        'customerProducts': reverse('transactions:sales_order_customer_products_ajax'),
    }


@login_required
def sales_order_view(request):
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = get_sales_order_edit_instance(edit_pk) if edit_pk else None
    start_step = 1
    # Keep the original JSON available when a line-level validation error is
    # returned.  A bound field normally retains it, but this explicit copy is
    # a safe recovery source for the client-side product wizard.
    recovery_lines_json = request.POST.get('lines_json', '') if request.method == 'POST' else ''

    if request.method == 'POST':
        form = SalesOrderForm(request.POST, request.FILES, instance=instance)
        if form.is_valid():
            try:
                hed = form.save()
            except ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
                header_error_fields = {
                    'ord_rec_dt', 'customer', 'cust_ord_id', 'cust_ord_date',
                    'delivery_add', 'pkg_fwd_amt', 'frieght_amt', 'oth_charges',
                    'round_off', 'terms_cond', 'remarks', 'header_document',
                }
                has_header_errors = any(f in form.errors for f in header_error_fields)
                if not has_header_errors and 'lines_json' in form.errors:
                    start_step = 2
                else:
                    start_step = 1
                messages.error(
                    request,
                    'The sales order could not be saved. Please correct the errors and try again.',
                )
            else:
                messages.success(
                    request,
                    f'Sales order {"updated" if instance else "saved"} successfully. '
                    f'Internal ID {hed.order_id}, customer order {hed.cust_ord_id}.',
                )
                return redirect(f"{reverse('transactions:sales_order')}#soForm")
        else:
            header_error_fields = {
                'ord_rec_dt', 'customer', 'cust_ord_id', 'cust_ord_date',
                'delivery_add', 'pkg_fwd_amt', 'frieght_amt', 'oth_charges',
                'round_off', 'terms_cond', 'remarks', 'header_document',
            }
            has_header_errors = any(f in form.errors for f in header_error_fields)
            if not has_header_errors and 'lines_json' in form.errors:
                start_step = 2
            else:
                start_step = 1
            messages.error(
                request,
                'The sales order could not be saved. Please correct the errors and try again.',
            )
    else:
        form = SalesOrderForm(instance=instance)
        if instance:
            form.initial = form.get_initial()
        else:
            form.initial = {**form.get_initial(), **(form.initial or {})}

    sales_order_page_data = {
        'startStep': start_step,
        'isEdit': bool(instance),
    }
    from django.core.paginator import Paginator

    show_all = request.GET.get('show_all') == '1'
    page_obj = Paginator(_sales_order_recent_queryset(show_all=show_all), 50).get_page(request.GET.get('page'))
    ctx = {
        'form': form,
        'recent': page_obj,
        'page_obj': page_obj,
        'show_all': show_all,
        'edit_instance': instance,
        'start_step': start_step,
        'sales_order_ajax_urls': _sales_order_ajax_urls(),
        'sales_order_page_data': sales_order_page_data,
        'sales_order_recovery_lines_json': recovery_lines_json,
        'products': _sales_order_products_payload(),
    }
    return render(request, 'transactions/sales_order_form.html', ctx)


@login_required
def sales_order_delete_view(request, pk):
    if request.method == 'POST':
        hed = get_object_or_404(
            TrnSlsOrdHed.objects.select_related('financial_year'),
            pk=pk,
        )
        fy = hed.financial_year
        if fy is not None and (not fy.is_open or fy.is_closed):
            messages.error(
                request,
                f'Cannot delete sales order in a closed financial year ({fy.fy_display}).',
            )
            return redirect('transactions:sales_order')
    return delete_object(request, TrnSlsOrdHed, pk, 'sales_order', 'cust_ord_id')


@login_required
@require_GET
def sales_order_product_meta_ajax(request):
    try:
        pk = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid prod_id'}, status=400)
    try:
        product = MstProd.objects.select_related('prod_type').get(pk=pk)
    except MstProd.DoesNotExist:
        return JsonResponse({'error': 'Product not found'}, status=404)

    styles = list(
        MstPkgStyle.objects.filter(pkg_type_id=product.prod_type_id)
        .order_by('pkg_style_name')
        .values('pkg_style_id', 'pkg_style_name', 'pkg_style_value')
    )
    return JsonResponse({
        'prod_id': product.pk,
        'hsn_code': (product.hsn_code or '').strip(),
        'item_type_id': product.prod_type_id,
        'packing_styles': styles,
    })


@login_required
@require_GET
def sales_order_customer_products_ajax(request):
    """
    Return products linked to the selected customer via MstCustProd.
    This drives the product dropdown so only customer-approved products are selectable.
    """
    try:
        cust_id = int(request.GET.get('cust_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid cust_id'}, status=400)

    prod_ids = (
        MstCustProd.objects.filter(customer_id=cust_id)
        .values_list('product_id', flat=True)
        .distinct()
    )
    rows = list(
        MstProd.objects.filter(prod_id__in=prod_ids)
        .order_by('prod_name')
        .values('prod_id', 'prod_name')
    )
    return JsonResponse({'products': rows})


def _batch_alloc_ajax_urls():
    return {
        'orders': reverse('transactions:batch_allocation_orders_ajax'),
        'orderDetail': reverse('transactions:batch_allocation_order_detail_ajax'),
        'products': reverse('transactions:batch_allocation_products_ajax'),
        'previousBatches': reverse('transactions:batch_allocation_previous_batches_ajax'),
    }

@login_required
def batch_allocation_view(request):
    try:
        edit_pk = int(request.GET.get('edit_pk') or request.POST.get('edit_pk') or 0)
    except (TypeError, ValueError):
        edit_pk = 0

    edit_instance = None
    if edit_pk:
        edit_instance = get_object_or_404(
            TrnBatchHed.objects.select_related('customer', 'order_line__order', 'order_line__product').prefetch_related('lines'),
            pk=edit_pk,
        )
        if edit_instance.lines.filter(log_sheet_flg='Y').exists():
            messages.error(request, 'Cannot edit: log sheet already created for one or more batches.')
            return redirect('transactions:batch_allocation')

    if request.method == 'POST':
        if edit_instance:
            with transaction.atomic():
                sp = transaction.savepoint()
                old_line_id = edit_instance.order_line_id
                edit_instance.lines.all().delete()
                edit_instance.delete()
                TrnSlsOrdDtl1.objects.filter(pk=old_line_id).update(is_completed=False)
                form = BatchAllocationForm(request.POST)
                if form.is_valid():
                    try:
                        form.save()
                    except django_forms.ValidationError as exc:
                        transaction.savepoint_rollback(sp)
                        if getattr(exc, 'error_dict', None):
                            for field, errs in exc.error_dict.items():
                                form.add_error(field if field in form.fields else None, errs)
                        else:
                            form.add_error(None, exc)
                    else:
                        messages.success(request, 'Batch allocation updated successfully.')
                        return redirect('transactions:batch_allocation')
                else:
                    transaction.savepoint_rollback(sp)
        else:
            form = BatchAllocationForm(request.POST)
            if form.is_valid():
                try:
                    form.save()
                except django_forms.ValidationError as exc:
                    if getattr(exc, 'error_dict', None):
                        for field, errs in exc.error_dict.items():
                            form.add_error(field if field in form.fields else None, errs)
                    else:
                        form.add_error(None, exc)
                else:
                    messages.success(request, 'Batches generated successfully.')
                    return redirect('transactions:batch_allocation')
    else:
        if edit_instance:
            form = BatchAllocationForm(initial={
                'customer': edit_instance.customer_id,
                'order_id': edit_instance.order_id,
                'order_line_id': edit_instance.order_line_id,
                'partial': (edit_instance.partial_yn == 'Y'),
                'partial_qty_l': edit_instance.partial_qty_l,
                'batch_start_no': edit_instance.batch_from,
                'batch_size_l': edit_instance.batch_size_l,
            })
        else:
            form = BatchAllocationForm()

    show_all = request.GET.get('show_all') == '1'
    recent_qs = (
        TrnBatchHed.objects.select_related(
            'customer', 'order_line__order', 'order_line__product',
        )
        .prefetch_related('lines')
    )
    if not show_all:
        start_dt, end_dt = _current_march_window()
        recent_qs = recent_qs.filter(
            order_line__order__ord_rec_dt__gte=start_dt,
            order_line__order__ord_rec_dt__lte=end_dt,
        )
    from django.core.paginator import Paginator

    page_obj = Paginator(recent_qs.order_by('-batch_id'), 50).get_page(request.GET.get('page'))

    return render(
        request,
        'transactions/batch_allocation_form.html',
        {
            'form': form,
            'edit_instance': edit_instance,
            'recent': page_obj,
            'page_obj': page_obj,
            'show_all': show_all,
            'batch_alloc_ajax_urls': _batch_alloc_ajax_urls(),
        },
    )


@login_required
@require_POST
def batch_allocation_delete_view(request, pk):
    hed = get_object_or_404(
        TrnBatchHed.objects.select_related('order_line').prefetch_related('lines'),
        pk=pk,
    )
    if hed.lines.filter(log_sheet_flg='Y').exists():
        messages.error(request, 'Cannot delete: log sheet already created for one or more batches.')
        return redirect('transactions:batch_allocation')
    with transaction.atomic():
        order_line_id = hed.order_line_id
        hed.lines.all().delete()
        hed.delete()
        TrnSlsOrdDtl1.objects.filter(pk=order_line_id).update(is_completed=False)
    messages.success(request, 'Batch allocation deleted successfully.')
    return redirect('transactions:batch_allocation')


@login_required
@require_GET
def batch_allocation_orders_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid cust_id'}, status=400)

    # Return only sales orders that have at least one unallocated product line
    orders_qs = (
        TrnSlsOrdHed.objects.filter(customer_id=cust_id)
        .prefetch_related(
            Prefetch(
                'lines',
                queryset=TrnSlsOrdDtl1.objects.select_related('product', 'packing_style').prefetch_related('batch_headers__lines')
            )
        )
        .order_by('-ord_rec_dt', '-order_id')
    )

    try:
        include_order_id = int(request.GET.get('include_order_id') or 0)
    except (TypeError, ValueError):
        include_order_id = 0

    rows = []
    for o in orders_qs:
        lines = list(o.lines.all())
        if not lines:
            continue
        has_pending_allocation = (o.order_id == include_order_id)
        for ln in lines:
            if getattr(ln, 'is_completed', False):
                continue
            rem_l, _ = batch_allocation_remaining_qty(ln)
            if rem_l > 0:
                has_pending_allocation = True
                break
        if has_pending_allocation:
            d = o.ord_rec_dt
            rows.append({
                'order_id': o.order_id,
                'cust_ord_id': o.cust_ord_id,
                'ord_rec_dt': d.isoformat() if d else '',
            })

    return JsonResponse({'orders': rows})



@login_required
@require_GET
def batch_allocation_order_detail_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        order_id = int(request.GET.get('order_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)
    try:
        o = TrnSlsOrdHed.objects.get(pk=order_id, customer_id=cust_id)
    except TrnSlsOrdHed.DoesNotExist:
        return JsonResponse({'error': 'Invalid order selection'}, status=404)
    return JsonResponse({
        'order_id': o.order_id,
        'cust_ord_id': o.cust_ord_id,
        'ord_rec_dt': o.ord_rec_dt.isoformat() if o.ord_rec_dt else '',
        'remarks': o.remarks or '',
    })


@login_required
@require_GET
def batch_allocation_products_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        order_id = int(request.GET.get('order_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)
    try:
        o = TrnSlsOrdHed.objects.get(pk=order_id, customer_id=cust_id)
    except TrnSlsOrdHed.DoesNotExist:
        return JsonResponse({'error': 'Invalid order selection'}, status=404)

    try:
        include_line_id = int(request.GET.get('include_line_id') or 0)
    except (TypeError, ValueError):
        include_line_id = 0

    lines = (
        TrnSlsOrdDtl1.objects.filter(order=o)
        .select_related('product', 'packing_style')
        .order_by('dtl1_id')
    )
    seen_lines = set()
    out = []
    for ln in lines:
        if ln.dtl1_id in seen_lines:
            continue
        seen_lines.add(ln.dtl1_id)
        remaining_qty_l, remaining_qty_n = batch_allocation_remaining_qty(ln)
        if remaining_qty_l <= 0 and ln.dtl1_id != include_line_id:
            continue
        if ln.dtl1_id == include_line_id and remaining_qty_l <= 0:
            remaining_qty_l = ln.order_qty
            remaining_qty_n = ln.ord_qty_nos
        cp = MstCustProd.objects.filter(customer_id=cust_id, product_id=ln.product_id).first()
        abbr = (cp.batch_abbr or '').strip().upper() if cp else None
        disp = list(
            TrnSlsOrdDtl2.objects.filter(order=o, product_id=ln.product_id)
            .order_by('disp_sche_dt')
            .values_list('disp_sche_dt', flat=True)[:12]
        )
        disp_s = [d.isoformat() for d in disp]
        out.append({
            'dtl1_id': ln.dtl1_id,
            'prod_id': ln.product_id,
            'prod_name': ln.product.prod_name,
            'packing_style': ln.packing_style.pkg_style_name if ln.packing_style else '',
            'rate': str(ln.rate),
            'no_of_tablets': str(ln.no_of_tablets),
            'remaining_qty_l': str(remaining_qty_l),
            'remaining_qty_n': str(remaining_qty_n),
            'export_type': ln.export_type,
            'batch_abbr': abbr,
            'abbr_ok': bool(abbr and len(abbr) == 3),
            'dispatch_dates': disp_s,
        })
    return JsonResponse({'lines': out})


@login_required
@require_GET
def batch_allocation_previous_batches_ajax(request):
    try:
        order_id = int(request.GET.get('order_id', ''))
        line_id = int(request.GET.get('line_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)
    rows = list(
        TrnBatchDtl.objects.filter(batch__order_id=order_id, batch__order_line_id=line_id)
        .select_related('batch')
        .order_by('-batch_no')
        .values(
            'batch_no',
            'mfg_dt',
            'exp_dt',
            'batch_qty_l',
            'batch_qty_n',
        )[:400]
    )
    for r in rows:
        r['batch_qty_l'] = str(r['batch_qty_l'])
        r['batch_qty_n'] = str(r['batch_qty_n'])
    return JsonResponse({'batches': rows})


LOGSHEET_SESSION_SECTION = 'logsheet_last_section_id'
LOGSHEET_SESSION_SHIFT = 'logsheet_last_shift'


def _logsheet_ajax_urls():
    return {
        'pendingBatches': reverse('transactions:logsheet_pending_batches_ajax'),
        'productMeta': reverse('transactions:logsheet_product_meta_ajax'),
        'listRows': reverse('transactions:logsheet_list_ajax'),
        'customerProducts': reverse('transactions:logsheet_customer_products_ajax'),
    }


@login_required
def log_sheet_view(request):
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = (
        get_object_or_404(
            TrnLogSheet.objects.select_related(
                'section',
                'customer',
                'product',
                'product__first_color',
                'product__second_color',
                'batch_line',
                'batch_line__batch',
                'batch_line__batch__order',
            ),
            pk=edit_pk,
        )
        if edit_pk
        else None
    )

    if request.method == 'POST':
        form = LogSheetForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                form.save()
            except django_forms.ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
            else:
                request.session[LOGSHEET_SESSION_SECTION] = form.cleaned_data['section'].pk
                request.session[LOGSHEET_SESSION_SHIFT] = form.cleaned_data['shift']
                messages.success(
                    request,
                    f'Log sheet {"updated" if instance else "saved"} successfully.',
                )
                return redirect('transactions:log_sheet')
    else:
        if instance:
            form = LogSheetForm(instance=instance)
            form.initial = {**form.get_initial(), **(form.initial or {})}
        else:
            initial = {'gran_dt': timezone.localdate()}
            sid = request.session.get(LOGSHEET_SESSION_SECTION)
            sh = request.session.get(LOGSHEET_SESSION_SHIFT)
            if sid:
                initial['section'] = sid
            if sh in (LOGSHEET_SHIFT_DAY, LOGSHEET_SHIFT_NIGHT):
                initial['shift'] = sh
            form = LogSheetForm(initial=initial)

    edit_payload = None
    if instance:
        b = instance.batch_line
        o = b.batch.order if b and b.batch else None
        p = instance.product
        layer = p.tablet_layer or MstProd.LAYER_SINGLE
        c1 = p.first_color.color_name if p.first_color else ''
        c2 = p.second_color.color_name if p.second_color else ''
        n1, n2, l1, l2 = logsheet_split_batch_qty(b.batch_qty_n, b.batch_qty_l) if b else (0, 0, 0, 0)
        ord_str = f'{o.cust_ord_id} / {o.ord_rec_dt.isoformat()}' if o and o.cust_ord_id and o.ord_rec_dt else (o.cust_ord_id if o else '')
        edit_payload = {
            'logsheet_id': instance.logsheet_id,
            'customer_id': instance.customer_id,
            'product_id': instance.product_id,
            'batch_dtl_id': instance.batch_line_id,
            'batch_no': b.batch_no if b else '',
            'mfg_dt': b.mfg_dt if b else '',
            'exp_dt': b.exp_dt if b else '',
            'batch_qty_l': str(b.batch_qty_l) if b else '',
            'batch_qty_n': str(b.batch_qty_n) if b else '',
            'tablet_layer': layer,
            'layer_slot': instance.layer_slot,
            'first_color': c1,
            'second_color': c2,
            'split_qty_l_first': str(l1),
            'split_qty_l_second': str(l2),
            'ord_display': ord_str,
        }

    end_d = timezone.localdate()
    if instance and instance.gran_dt:
        gd = instance.gran_dt
        if gd > end_d:
            start_d = gd - timedelta(days=30)
            end_d = gd
        else:
            start_d = min(end_d - timedelta(days=30), gd - timedelta(days=7))
    else:
        start_d = end_d - timedelta(days=30)

    return render(
        request,
        'transactions/log_sheet_form.html',
        {
            'form': form,
            'edit_instance': instance,
            'edit_payload': edit_payload,
            'logsheet_ajax_urls': _logsheet_ajax_urls(),
            'grid_defaults': {'start': start_d.isoformat(), 'end': end_d.isoformat()},
        },
    )


@login_required
def log_sheet_delete_view(request, pk):
    if request.method != 'POST':
        return redirect('transactions:log_sheet')
    ls = get_object_or_404(
        TrnLogSheet.objects.select_related(
            'batch_line', 'batch_line__batch', 'batch_line__batch__product'
        ),
        pk=pk,
    )
    name = f'Log sheet #{ls.logsheet_id} ({ls.batch_line.batch_no})'
    try:
        with transaction.atomic():
            bl = ls.batch_line
            ls.delete()
            pl = bl.batch.product.tablet_layer if (bl.batch and bl.batch.product) else None
            if pl == MstProd.LAYER_DOUBLE:
                has_first = TrnLogSheet.objects.filter(
                    batch_line=bl, layer_slot=LOGSHEET_LAYER_SLOT_FIRST
                ).exists()
                has_second = TrnLogSheet.objects.filter(
                    batch_line=bl, layer_slot=LOGSHEET_LAYER_SLOT_SECOND
                ).exists()
                bl.log_sheet_flg = 'Y' if (has_first and has_second) else 'N'
            else:
                bl.log_sheet_flg = 'Y' if TrnLogSheet.objects.filter(batch_line=bl).exists() else 'N'
            bl.save(update_fields=['log_sheet_flg'])
        messages.success(request, f'"{name}" deleted successfully.')
    except ProtectedError as e:
        blocking = ', '.join(sorted({rel.__class__.__name__ for rel in e.protected_objects}))
        messages.error(
            request,
            f'Cannot delete "{name}" — it is referenced by: {blocking}.',
        )
    return redirect('transactions:log_sheet')


@login_required
@require_GET
def logsheet_customer_products_ajax(request):
    """
    Products that have at least one pending batch line for this customer
    (same scope as logsheet_pending_batches_ajax). Log sheet UI only lists
    actionable customer + product pairs.
    """
    try:
        cust_id = int(request.GET.get('cust_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid cust_id'}, status=400)

    include_prod_id = request.GET.get('include_prod_id')
    q = models.Q(log_sheet_flg='N')
    if include_prod_id:
        try:
            q |= models.Q(batch__product_id=int(include_prod_id))
        except ValueError:
            pass

    prod_ids = (
        TrnBatchDtl.objects.filter(batch__customer_id=cust_id)
        .filter(q)
        .values_list('batch__product_id', flat=True)
        .distinct()
    )
    rows = list(
        MstProd.objects.filter(prod_id__in=prod_ids)
        .order_by('prod_name')
        .values('prod_id', 'prod_name')
    )
    return JsonResponse({'products': rows})


@login_required
@require_GET
def logsheet_pending_batches_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        prod_id = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid customer or product'}, status=400)

    include_dtl_id = request.GET.get('include_dtl_id')
    q = models.Q(log_sheet_flg='N')
    if include_dtl_id:
        try:
            q |= models.Q(dtl_id=int(include_dtl_id))
        except ValueError:
            pass

    out = []
    for ln in (
        TrnBatchDtl.objects.filter(
            batch__customer_id=cust_id,
            batch__product_id=prod_id,
        )
        .filter(q)
        .select_related(
            'batch',
            'batch__order',
            'batch__product',
            'batch__product__first_color',
            'batch__product__second_color',
        )
        .prefetch_related('log_sheets')
        .order_by('-dtl_id')[:500]
    ):
        o = ln.batch.order
        p = ln.batch.product
        layer = p.tablet_layer or MstProd.LAYER_SINGLE
        logged_slots = sorted(
            {s.layer_slot for s in ln.log_sheets.all() if s.layer_slot in ('S', '1', '2')}
        )
        n1, n2, l1, l2 = logsheet_split_batch_qty(ln.batch_qty_n, ln.batch_qty_l)
        c1 = p.first_color.color_name if p.first_color else ''
        c2 = p.second_color.color_name if p.second_color else ''
        out.append({
            'dtl_id': ln.dtl_id,
            'batch_no': ln.batch_no,
            'mfg_dt': ln.mfg_dt,
            'exp_dt': ln.exp_dt,
            'batch_qty_l': str(ln.batch_qty_l),
            'batch_qty_n': str(ln.batch_qty_n),
            'tablet_layer': layer,
            'first_color': c1,
            'second_color': c2,
            'logged_slots': logged_slots,
            'split_qty_n_first': n1,
            'split_qty_n_second': n2,
            'split_qty_l_first': str(l1),
            'split_qty_l_second': str(l2),
            'cust_ord_id': o.cust_ord_id if o else '',
            'ord_rec_dt': o.ord_rec_dt.isoformat() if o and o.ord_rec_dt else '',
        })
    return JsonResponse({'batches': out})


@login_required
@require_GET
def logsheet_product_meta_ajax(request):
    try:
        prod_id = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid prod_id'}, status=400)
    try:
        p = MstProd.objects.select_related('first_color', 'second_color').get(pk=prod_id)
    except MstProd.DoesNotExist:
        return JsonResponse({'error': 'Product not found'}, status=404)

    layer = p.tablet_layer or MstProd.LAYER_SINGLE
    c1 = p.first_color.color_name if p.first_color else ''
    c2 = p.second_color.color_name if p.second_color else ''
    if layer == MstProd.LAYER_DOUBLE:
        colour_display = ' / '.join(x for x in (c1, c2) if x) or '—'
    else:
        colour_display = c1 or '—'

    return JsonResponse({
        'prod_id': p.pk,
        'tablet_layer': layer,
        'colour_display': colour_display,
        'first_color': c1,
        'second_color': c2,
    })


@login_required
@require_GET
def logsheet_list_ajax(request):
    start_raw = (request.GET.get('start') or '').strip()
    end_raw = (request.GET.get('end') or '').strip()
    if start_raw and end_raw:
        start_d = parse_date(start_raw)
        end_d = parse_date(end_raw)
        if not start_d or not end_d:
            return JsonResponse({'error': 'Start and end dates are required (YYYY-MM-DD).'}, status=400)
        if end_d < start_d:
            return JsonResponse({'error': 'End date must be on or after start date.'}, status=400)
        if (end_d - start_d).days > 366:
            return JsonResponse({'error': 'Date range must not exceed 366 days.'}, status=400)
    else:
        start_d, end_d = _current_march_window()

    qs = (
        TrnLogSheet.objects.filter(gran_dt__range=(start_d, end_d))
        .select_related('section', 'product', 'batch_line', 'customer')
        .order_by('-gran_dt', '-logsheet_id')[:400]
    )
    rows = []
    for ls in qs:
        b = ls.batch_line
        slot = ls.layer_slot
        if slot == LOGSHEET_LAYER_SLOT_FIRST:
            slot_lbl = '1st colour'
        elif slot == LOGSHEET_LAYER_SLOT_SECOND:
            slot_lbl = '2nd colour'
        else:
            slot_lbl = '—'
        if slot in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
            n1, n2, l1, l2 = logsheet_split_batch_qty(b.batch_qty_n, b.batch_qty_l)
            if slot == LOGSHEET_LAYER_SLOT_FIRST:
                batch_summary = f'{b.batch_no} (L {l1} / Nos {n1})'
            else:
                batch_summary = f'{b.batch_no} (L {l2} / Nos {n2})'
        else:
            batch_summary = f'{b.batch_no} ({b.batch_qty_n})'
        delete_url = reverse('transactions:log_sheet_delete', args=[ls.logsheet_id])
        cust_display = (ls.customer.short_name or ls.customer.cust_name) if ls.customer else '—'
        rows.append({
            'logsheet_id': ls.logsheet_id,
            'section': ls.section.section_name,
            'gran_shift': f'{ls.gran_dt.strftime("%d-%m-%Y")}({ls.shift_id})',
            'product': ls.product.prod_name,
            'batch_summary': batch_summary,
            'layer_slot': slot_lbl,
            'mfg_exp': f'{b.mfg_dt} → {b.exp_dt}',
            'blend_dt': ls.blend_dt.strftime('%d-%m-%Y') if ls.blend_dt else '—',
            'customer': cust_display,
            'delete_url': delete_url,
        })
    return JsonResponse({'rows': rows})


def _rm_dispensing_ajax_urls():
    return {
        'customerProducts': reverse('transactions:rm_dispensing_customer_products_ajax'),
        'batches': reverse('transactions:rm_dispensing_batches_ajax'),
        'specs': reverse('transactions:rm_dispensing_specs_ajax'),
        'bomItems': reverse('transactions:rm_dispensing_bom_items_ajax'),
        'listRows': reverse('transactions:rm_dispensing_list_ajax'),
        # Reuse existing product meta endpoint for layer/colour display.
        'productMeta': reverse('transactions:logsheet_product_meta_ajax'),
    }

def get_rm_dispensing_edit_instance(pk):
    if not pk:
        return None
    lines_qs = TrnlssDtl.objects.select_related('stage', 'item').order_by('dtl_id')
    return get_object_or_404(
        TrnlssHed.objects.select_related(
            'customer', 'product', 'batch_line', 'batch_line__batch_line', 'specification', 'machine',
        ).prefetch_related(
            Prefetch('lines', queryset=lines_qs),
        ),
        pk=pk,
    )


@login_required
@require_POST
def rm_dispensing_delete_view(request, pk):
    from inventory.transaction_posting import reverse_rm_dispensing_from_inventory

    hed = get_object_or_404(
        TrnlssHed.objects.select_related('batch_line'),
        pk=pk,
    )
    try:
        with transaction.atomic():
            reverse_rm_dispensing_from_inventory(hed)
            batch_line_id = hed.batch_line_id
            hed.lines.all().delete()
            hed.delete()
            if batch_line_id:
                TrnLogSheet.objects.filter(pk=batch_line_id).update(is_rm_disp_complete=False)
        messages.success(request, 'RM dispensing deleted successfully.')
    except Exception as exc:
        messages.error(request, f'Cannot delete RM dispensing: {exc}')
    return redirect('transactions:rm_dispensing')


@login_required
def rm_dispensing_view(request):
    """
    RM dispensing entry.
    Uses JSON grid payload (lines_json) and server-side validation to maintain integrity.
    """
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = get_rm_dispensing_edit_instance(edit_pk) if edit_pk else None

    if request.method == 'POST':
        form = RmDispensingForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                hed = form.save()
            except ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
            else:
                messages.success(
                    request,
                    f'RM dispensing {"updated" if instance else "saved"} successfully. Internal ID {hed.dispensing_id}.',
                )
                return redirect('transactions:rm_dispensing')
    else:
        form = RmDispensingForm(instance=instance)
        form.initial = {**form.get_initial(), **(form.initial or {})}

    rm_edit_payload = None
    if instance:
        lines = []
        stage_ids = set()
        for ln in instance.lines.all():
            stage_ids.add(int(ln.stage_id))
            lines.append({
                'stage_id': int(ln.stage_id),
                'item_id': int(ln.item_id),
                'issue_qty': str(ln.issue_qty),
                'issue_add_qty': str(ln.issue_add_qty),
                'issue_date': ln.issue_date.isoformat() if ln.issue_date else '',
                'remarks': (ln.remarks or ''),
            })
        rm_edit_payload = {
            'dispensing_id': instance.dispensing_id,
            'selected_stage_ids': sorted(stage_ids),
            'lines': lines,
        }

    return render(
        request,
        'transactions/rm_dispensing_form.html',
        {
            'form': form,
            'edit_instance': instance,
            'rm_dispensing_ajax_urls': _rm_dispensing_ajax_urls(),
            'rm_edit_payload': rm_edit_payload,
        },
    )


@login_required
@require_GET
def rm_dispensing_customer_products_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid cust_id'}, status=400)

    prod_ids = (
        MstCustProd.objects.filter(customer_id=cust_id)
        .values_list('product_id', flat=True)
        .distinct()
    )
    rows = list(
        MstProd.objects.filter(prod_id__in=prod_ids)
        .order_by('prod_name')
        .values('prod_id', 'prod_name')
    )
    return JsonResponse({'products': rows})


@login_required
@require_GET
def rm_dispensing_batches_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        prod_id = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)

    out = []
    for ls in (
        TrnLogSheet.objects.filter(
            customer_id=cust_id,
            product_id=prod_id,
        )
        .select_related(
            'batch_line',
            'batch_line__batch',
            'batch_line__batch__order',
            'product',
            'product__first_color',
            'product__second_color',
        )
        .order_by('-gran_dt', '-logsheet_id')[:800]
    ):
        bl = ls.batch_line
        o = bl.batch.order if bl and bl.batch else None
        layer = (ls.product.tablet_layer if ls.product else None) or MstProd.LAYER_SINGLE
        c1 = ls.product.first_color.color_name if ls.product and ls.product.first_color else ''
        c2 = ls.product.second_color.color_name if ls.product and ls.product.second_color else ''
        n1, n2, l1, l2 = logsheet_split_batch_qty(bl.batch_qty_n, bl.batch_qty_l) if bl else (0, 0, 0, 0)
        if layer == MstProd.LAYER_DOUBLE and ls.layer_slot in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
            if ls.layer_slot == LOGSHEET_LAYER_SLOT_FIRST:
                qty_l = l1
                qty_n = n1
                slot_lbl = f'1st ({c1 or "First colour"})'
            else:
                qty_l = l2
                qty_n = n2
                slot_lbl = f'2nd ({c2 or "Second colour"})'
        else:
            qty_l = bl.batch_qty_l if bl else ''
            qty_n = bl.batch_qty_n if bl else ''
            slot_lbl = 'Single' if ls.layer_slot == LOGSHEET_LAYER_SLOT_SINGLE else (ls.layer_slot or '—')

        out.append({
            'logsheet_id': ls.logsheet_id,
            'batch_no': bl.batch_no if bl else '',
            'gran_dt': ls.gran_dt.isoformat() if ls.gran_dt else '',
            'layer_slot': ls.layer_slot,
            'slot_label': slot_lbl,
            'mfg_dt': bl.mfg_dt if bl else '',
            'exp_dt': bl.exp_dt if bl else '',
            'batch_qty_l': str(qty_l),
            'batch_qty_n': str(qty_n),
            'batch_size_display': _dpr_batch_size_display(qty_l, qty_n),
            'cust_ord_id': o.cust_ord_id if o else '',
            'ord_rec_dt': o.ord_rec_dt.isoformat() if o and o.ord_rec_dt else '',
        })
    return JsonResponse({'logsheets': out})


@login_required
@require_GET
def rm_dispensing_specs_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        prod_id = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)

    specs_qs = (
        MstBomRmHed.objects.filter(customer_id=cust_id, product_id=prod_id)
        .select_related('product')
        .order_by('-spec_id')
    )
    specs = [
        {
            'spec_id': s.spec_id,
            'spec_name': s.spec_display,
            'batch_size': str(s.batch_size or ''),
        }
        for s in specs_qs
    ]
    return JsonResponse({'specs': specs})


@login_required
@require_GET
def rm_dispensing_bom_items_ajax(request):
    try:
        spec_id = int(request.GET.get('spec_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid spec_id'}, status=400)

    cust_id_raw = (request.GET.get('cust_id') or '').strip()
    cust_id = None
    if cust_id_raw:
        try:
            cust_id = int(cust_id_raw)
        except ValueError:
            return JsonResponse({'error': 'Invalid cust_id'}, status=400)

    logsheet_id_raw = (request.GET.get('logsheet_id') or '').strip()
    logsheet = None
    try:
        logsheet_id = int(logsheet_id_raw) if logsheet_id_raw else None
    except ValueError:
        return JsonResponse({'error': 'Invalid logsheet_id'}, status=400)
    try:
        spec = MstBomRmHed.objects.get(pk=spec_id)
    except MstBomRmHed.DoesNotExist:
        return JsonResponse({'error': 'Specification not found'}, status=404)

    if not spec.batch_size or spec.batch_size <= 0:
        return JsonResponse({'error': 'Invalid BOM batch size on specification.'}, status=400)

    # Optional: compute standard dispensing qty per (stage,item) for selected logsheet + spec.
    batch_size_l = None
    if logsheet_id:
        try:
            logsheet = TrnLogSheet.objects.select_related('batch_line', 'product').get(pk=logsheet_id)
        except TrnLogSheet.DoesNotExist:
            return JsonResponse({'error': 'Log sheet not found'}, status=404)
        bl = logsheet.batch_line
        if bl:
            layer = getattr(getattr(logsheet, 'product', None), 'tablet_layer', None) or MstProd.LAYER_SINGLE
            if layer == MstProd.LAYER_DOUBLE and logsheet.layer_slot in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
                n1, n2, l1, l2 = logsheet_split_batch_qty(bl.batch_qty_n, bl.batch_qty_l)
                batch_size_l = l1 if logsheet.layer_slot == LOGSHEET_LAYER_SLOT_FIRST else l2
            else:
                batch_size_l = bl.batch_qty_l

    rows = []
    q3 = Decimal('0.001')
    for r in (
        MstBomRmDtl.objects.filter(spec_id=spec_id)
        .select_related('stage', 'item', 'item__uom', 'item__issue_uom')
        .order_by('dtl_id')
    ):
        qty_per_lakh = (r.qty / spec.batch_size) if spec.batch_size else 0
        eff_uom = (r.item.issue_uom or r.item.uom) if r.item else None
        uom = eff_uom.short_name if eff_uom else ''
        std_qty = None
        if batch_size_l is not None:
            try:
                std_qty = (Decimal(str(qty_per_lakh)) * Decimal(str(batch_size_l))).quantize(q3, rounding=ROUND_HALF_UP)
            except Exception:
                std_qty = qty_per_lakh * batch_size_l
        avail_qty = None
        if cust_id and r.item_id:
            from inventory.services import inventory_available_item_qty

            avail_qty = inventory_available_item_qty(cust_id, r.item_id)
        rows.append({
            'stage_id': r.stage_id,
            'stage_name': r.stage.stage_name if r.stage else '',
            'item_id': r.item_id,
            'item_name': r.item.item_name if r.item else '',
            'qty': str(r.qty),
            'qty_per_lakh': str(qty_per_lakh),
            'uom': uom,
            'std_qty': (str(std_qty) if std_qty is not None else None),
            'available_qty': (str(avail_qty) if avail_qty is not None else None),
        })
    return JsonResponse({'items': rows})


@login_required
@require_GET
def rm_dispensing_list_ajax(request):
    # Optional date range. If omitted, return latest rows (capped).
    start_raw = (request.GET.get('start') or '').strip()
    end_raw = (request.GET.get('end') or '').strip()
    start_d = parse_date(start_raw) if start_raw else None
    end_d = parse_date(end_raw) if end_raw else None
    if (start_raw or end_raw) and (not start_d or not end_d):
        return JsonResponse({'error': 'Invalid start/end dates (YYYY-MM-DD).'}, status=400)
    if start_d and end_d:
        if end_d < start_d:
            return JsonResponse({'error': 'End date must be on or after start date.'}, status=400)
        if (end_d - start_d).days > 180:
            return JsonResponse({'error': 'Date range must not exceed 180 days.'}, status=400)

    base_qs = (
        TrnlssHed.objects.all()
        .select_related(
            'customer',
            'product',
            'batch_line',
            'batch_line__batch_line',
            'specification',
        )
        .order_by('-dispensing_dt', '-dispensing_id')
    )
    if start_d and end_d:
        base_qs = base_qs.filter(dispensing_dt__range=(start_d, end_d))

    cust_id = (request.GET.get('cust_id') or '').strip()
    prod_id = (request.GET.get('prod_id') or '').strip()
    logsheet_id = (request.GET.get('logsheet_id') or '').strip()
    try:
        if cust_id:
            base_qs = base_qs.filter(customer_id=int(cust_id))
        if prod_id:
            base_qs = base_qs.filter(product_id=int(prod_id))
        if logsheet_id:
            base_qs = base_qs.filter(batch_line_id=int(logsheet_id))
    except ValueError:
        return JsonResponse({'error': 'Invalid filters.'}, status=400)

    # Apply a hard cap AFTER filtering. Important: avoid MySQL "LIMIT in subquery"
    # by not reusing this limited queryset inside an __in filter.
    qs = base_qs[:600]
    hed_ids = list(qs.values_list('dispensing_id', flat=True))

    # Stage summary per dispensing header.
    stage_counts = {}
    if hed_ids:
        stage_counts = {
            int(r['dispensing_id']): int(r['stages'] or 0)
            for r in (
                TrnlssDtl.objects.filter(dispensing_id__in=hed_ids)
                .values('dispensing_id')
                .annotate(stages=models.Count('stage_id', distinct=True))
            )
        }

    rows = []
    for hed in qs:
        bl = hed.batch_line.batch_line if hed.batch_line else None
        batch_no = getattr(bl, 'batch_no', '') if bl else ''
        slot = hed.batch_line.layer_slot if hed.batch_line else ''
        # Match label logic from rm_dispensing_batches_ajax.
        slot_lbl = 'Single' if slot == LOGSHEET_LAYER_SLOT_SINGLE else (slot or '—')
        cust_display = (hed.customer.short_name or hed.customer.cust_name) if hed.customer else ''
        rows.append({
            'dispensing_id': hed.dispensing_id,
            'dispensing_dt': hed.dispensing_dt.isoformat() if hed.dispensing_dt else '',
            'customer': cust_display,
            'customer_name': hed.customer.cust_name if hed.customer else '',
            'product': hed.product.prod_name if hed.product else '',
            'batch_no': batch_no,
            'slot_label': slot_lbl,
            'spec': hed.specification.spec_display if hed.specification else '',
            'stage_count': int(stage_counts.get(hed.dispensing_id) or 0),
            'rm_complete': (hed.batch_line.rm_disp_flg if hed.batch_line else 'N'),
        })

    return JsonResponse({'rows': rows})


# ── Daily Production Report (DPR) ───────────────────────────────────────────

DPR_SESSION_SECTION = 'dpr_last_section_id'
DPR_SESSION_SHIFT = 'dpr_last_shift'


def _dpr_ajax_urls():
    return {
        'machines': reverse('transactions:dpr_machines_ajax'),
        'operators': reverse('transactions:dpr_operators_ajax'),
        'customerProducts': reverse('transactions:dpr_customer_products_ajax'),
        'logsheets': reverse('transactions:dpr_logsheets_ajax'),
        'specs': reverse('transactions:dpr_specs_ajax'),
        'sectionStatus': reverse('transactions:dpr_section_status_ajax'),
        'listRows': reverse('transactions:dpr_list_ajax'),
        'productMeta': reverse('transactions:logsheet_product_meta_ajax'),
    }


def _dpr_multi_batch_section_ids():
    return [s.section_id for s in MstSection.objects.all() if dpr_is_multi_batch_section(s)]


def get_dpr_edit_instance(pk):
    if not pk:
        return None
    try:
        pk_int = int(pk)
    except (TypeError, ValueError):
        return None
    return get_object_or_404(
        TrnDpr.objects.select_related(
            'section',
            'machine',
            'customer',
            'product',
            'batch_line',
            'log_sheet',
            'specification',
            'operator1',
            'operator2',
        ).prefetch_related(
            'operators',
            Prefetch(
                'input_batches',
                queryset=TrnDprInputBatch.objects.select_related(
                    'log_sheet',
                    'log_sheet__batch_line',
                    'log_sheet__product',
                    'log_sheet__product__first_color',
                    'log_sheet__product__second_color',
                ),
            ),
        ),
        pk=pk_int,
    )


def _dpr_edit_payload(instance):
    if not instance:
        return None
    payload = {
        'trn_dpr_id': instance.pk,
        'machine_working': instance.machine_working,
        'cust_id': instance.customer_id,
        'prod_id': instance.product_id,
        'batch_dtl_id': instance.batch_line_id,
        'log_sheet_id': instance.log_sheet_id,
        'spec_id': instance.specification_id,
    }
    if instance.machine_working == DPR_MACHINE_WORKING:
        operator_ids = list(instance.operators.values_list('pk', flat=True))
        if not operator_ids:
            operator_ids = [operator_id for operator_id in (instance.operator1_id, instance.operator2_id) if operator_id]
        payload['operator_ids'] = operator_ids
    if (
        instance.machine_working == DPR_MACHINE_WORKING
        and not instance.batch_line_id
        and instance.section_id
        and dpr_is_multi_batch_section(instance.section)
    ):
        ids = list(instance.input_batches.values_list('log_sheet_id', flat=True).order_by('input_id'))
        if ids:
            payload['multi_batch'] = True
            payload['log_sheet_ids'] = ids
            if instance.batch_size_lakh is not None:
                payload['batch_size_lakh'] = str(instance.batch_size_lakh)
    return payload


@login_required
def dpr_view(request):
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = get_dpr_edit_instance(edit_pk) if edit_pk else None

    if request.method == 'POST':
        form = DprForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                form.save(user=request.user)
            except django_forms.ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
            else:
                request.session[DPR_SESSION_SECTION] = form.cleaned_data['section'].pk
                request.session[DPR_SESSION_SHIFT] = form.cleaned_data['shift']
                verb = 'updated' if instance else 'saved'
                messages.success(request, f'Daily production report {verb} successfully.')
                return redirect('transactions:dpr')
    else:
        if instance:
            form = DprForm(instance=instance)
        else:
            initial = {'trn_dpr_dt': timezone.localdate()}
            sid = request.session.get(DPR_SESSION_SECTION)
            sh = request.session.get(DPR_SESSION_SHIFT)
            if sid:
                try:
                    initial['section'] = int(sid)
                except (TypeError, ValueError):
                    pass
            if sh in ('Day', 'Night', 'General'):
                initial['shift'] = sh
            form = DprForm(initial=initial)

    end_d = timezone.localdate()
    start_d = end_d - timedelta(days=30)
    return render(
        request,
        'transactions/dpr.html',
        {
            'form': form,
            'edit_instance': instance,
            'dpr_edit_payload': _dpr_edit_payload(instance) or {},
            'dpr_ajax_urls': _dpr_ajax_urls(),
            'dpr_multi_batch_section_ids': _dpr_multi_batch_section_ids(),
            'grid_defaults': {'start': start_d.isoformat(), 'end': end_d.isoformat()},
        },
    )


@login_required
@require_GET
def dpr_machines_ajax(request):
    try:
        section_id = int(request.GET.get('section_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid section'}, status=400)
    rows = list(
        MstMachine.objects.filter(section_id=section_id)
        .order_by('machine_name')
        .values('machine_id', 'machine_name')
    )
    return JsonResponse({'machines': rows})


@login_required
@require_GET
def dpr_operators_ajax(request):
    try:
        section_id = int(request.GET.get('section_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid section'}, status=400)
    out = []
    for r in (
        MstOperator.objects.filter(section_links__section_id=section_id)
        .distinct()
        .order_by('opt_name')
        .values('opt_id', 'opt_name', 'designation')
    ):
        label = r['opt_name']
        des = (r['designation'] or '').strip()
        if des:
            label = f"{label} — {des}"
        out.append({'opt_id': r['opt_id'], 'opt_name': r['opt_name'], 'label': label})
    return JsonResponse({'operators': out})


@login_required
@require_GET
def dpr_customer_products_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid cust_id'}, status=400)
    prod_ids = (
        TrnSlsOrdDtl1.objects.filter(order__customer_id=cust_id)
        .values_list('product_id', flat=True)
        .distinct()
    )
    rows = list(
        MstProd.objects.filter(prod_id__in=prod_ids).order_by('prod_name').values('prod_id', 'prod_name')
    )
    return JsonResponse({'products': rows})


def _dpr_batch_size_display(qty_l, qty_n) -> str:
    """Human-readable batch size: ``1.000 L / 100000 nos`` (lac to 3 decimals, nos as integer)."""
    l_part = ''
    n_part = ''
    if qty_l not in (None, ''):
        try:
            d = qty_l if isinstance(qty_l, Decimal) else Decimal(str(qty_l))
            l_part = f'{d:.3f} L'
        except (InvalidOperation, TypeError, ValueError, ArithmeticError):
            l_part = f'{qty_l} L'
    if qty_n not in (None, ''):
        try:
            d = qty_n if isinstance(qty_n, Decimal) else Decimal(str(qty_n))
            n_part = f'{int(d)} nos'
        except (InvalidOperation, TypeError, ValueError, ArithmeticError):
            n_part = f'{qty_n} nos'
    if l_part and n_part:
        return f'{l_part} / {n_part}'
    return l_part or n_part or ''


def _dpr_logsheet_batch_slot_caption(ls: TrnLogSheet) -> str:
    """Batch no. + colour slot label (same convention as the single-batch DPR dropdown)."""
    bl = ls.batch_line
    if not bl:
        return ''
    prod = ls.product
    layer = (prod.tablet_layer if prod else None) or MstProd.LAYER_SINGLE
    c1 = prod.first_color.color_name if prod and prod.first_color else ''
    c2 = prod.second_color.color_name if prod and prod.second_color else ''
    _n1, _n2, _l1, _l2 = logsheet_split_batch_qty(bl.batch_qty_n, bl.batch_qty_l)
    if layer == MstProd.LAYER_DOUBLE and ls.layer_slot in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
        if ls.layer_slot == LOGSHEET_LAYER_SLOT_FIRST:
            slot_lbl = f'1st ({c1 or "First colour"})'
        else:
            slot_lbl = f'2nd ({c2 or "Second colour"})'
    else:
        slot_lbl = 'Single' if ls.layer_slot == LOGSHEET_LAYER_SLOT_SINGLE else (ls.layer_slot or '—')
    bn = bl.batch_no or ''
    s = (slot_lbl or '').strip()
    if s and s != 'Single':
        return f'{bn} — {slot_lbl}'
    return bn


@login_required
@require_GET
def dpr_logsheets_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        prod_id = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)

    out = []
    for ls in (
        TrnLogSheet.objects.filter(customer_id=cust_id, product_id=prod_id)
        .select_related(
            'batch_line',
            'batch_line__batch',
            'batch_line__batch__order',
            'product',
            'product__first_color',
            'product__second_color',
        )
        .order_by('-gran_dt', '-logsheet_id')[:800]
    ):
        bl = ls.batch_line
        o = bl.batch.order if bl and bl.batch else None
        layer = (ls.product.tablet_layer if ls.product else None) or MstProd.LAYER_SINGLE
        c1 = ls.product.first_color.color_name if ls.product and ls.product.first_color else ''
        c2 = ls.product.second_color.color_name if ls.product and ls.product.second_color else ''
        n1, n2, l1, l2 = logsheet_split_batch_qty(bl.batch_qty_n, bl.batch_qty_l) if bl else (0, 0, 0, 0)
        if layer == MstProd.LAYER_DOUBLE and ls.layer_slot in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
            if ls.layer_slot == LOGSHEET_LAYER_SLOT_FIRST:
                qty_l, qty_n, slot_lbl = l1, n1, f'1st ({c1 or "First colour"})'
            else:
                qty_l, qty_n, slot_lbl = l2, n2, f'2nd ({c2 or "Second colour"})'
        else:
            qty_l = bl.batch_qty_l if bl else ''
            qty_n = bl.batch_qty_n if bl else ''
            slot_lbl = 'Single' if ls.layer_slot == LOGSHEET_LAYER_SLOT_SINGLE else (ls.layer_slot or '—')

        out.append({
            'logsheet_id': ls.logsheet_id,
            'batch_dtl_id': bl.dtl_id if bl else None,
            'batch_no': bl.batch_no if bl else '',
            'gran_dt': ls.gran_dt.isoformat() if ls.gran_dt else '',
            'layer_slot': ls.layer_slot,
            'slot_label': slot_lbl,
            'mfg_dt': bl.mfg_dt if bl else '',
            'exp_dt': bl.exp_dt if bl else '',
            'batch_qty_l': str(qty_l),
            'batch_qty_n': str(qty_n),
            'batch_size_display': _dpr_batch_size_display(qty_l, qty_n),
            'cust_ord_id': o.cust_ord_id if o else '',
            'ord_rec_dt': o.ord_rec_dt.isoformat() if o and o.ord_rec_dt else '',
        })
    return JsonResponse({'logsheets': out})


@login_required
@require_GET
def dpr_specs_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        prod_id = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)
    specs_qs = (
        MstBomRmHed.objects.filter(customer_id=cust_id, product_id=prod_id)
        .select_related('product')
        .order_by('-spec_id')
    )
    specs = [
        {
            'spec_id': s.spec_id,
            'spec_name': s.spec_display,
            'batch_size': str(s.batch_size or ''),
        }
        for s in specs_qs
    ]
    return JsonResponse({'specs': specs})


@login_required
@require_GET
def dpr_section_status_ajax(request):
    try:
        dtl_id = int(request.GET.get('batch_dtl_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid batch'}, status=400)
    if not dtl_id:
        return JsonResponse({'sections': []})

    sums = {
        int(r['section_id']): int(r['qty'] or 0)
        for r in (
            TrnDpr.objects.filter(batch_line_id=dtl_id, machine_working=DPR_MACHINE_WORKING)
            .values('section_id')
            .annotate(qty=Sum('qty_nos'))
        )
    }
    sections = list(MstSection.objects.all().order_by('section_name'))
    out = [{'section': s.section_name, 'qty_nos': sums.get(s.section_id, 0)} for s in sections]
    return JsonResponse({'sections': out})


@login_required
@require_GET
def dpr_list_ajax(request):
    start_raw = (request.GET.get('start') or '').strip()
    end_raw = (request.GET.get('end') or '').strip()
    if start_raw and end_raw:
        start_d = parse_date(start_raw)
        end_d = parse_date(end_raw)
        if not start_d or not end_d:
            return JsonResponse({'error': 'Start and end dates are required (YYYY-MM-DD).'}, status=400)
        if end_d < start_d:
            return JsonResponse({'error': 'End date must be on or after start date.'}, status=400)
    else:
        start_d, end_d = _current_march_window()

    qs = (
        TrnDpr.objects.filter(trn_dpr_dt__range=(start_d, end_d))
        .select_related(
            'section',
            'machine',
            'customer',
            'product',
            'batch_line',
            'log_sheet',
        )
        .prefetch_related(
            Prefetch(
                'input_batches',
                queryset=TrnDprInputBatch.objects.select_related(
                    'log_sheet',
                    'log_sheet__batch_line',
                    'log_sheet__product',
                    'log_sheet__product__first_color',
                    'log_sheet__product__second_color',
                ),
            ),
        )
        .order_by('-trn_dpr_dt', '-trn_dpr_id')[:500]
    )
    rows = []
    for r in qs:
        if r.batch_line_id:
            batch_no = r.batch_line.batch_no
            qty_cell = r.qty_nos
        else:
            parts = [
                _dpr_logsheet_batch_slot_caption(ib.log_sheet)
                for ib in sorted(r.input_batches.all(), key=lambda x: x.input_id)
                if ib.log_sheet_id
            ]
            batch_no = ' / '.join(p for p in parts if p) if parts else '—'
            qty_cell = r.qty_nos
        rows.append({
            'trn_dpr_id': r.trn_dpr_id,
            'trn_dpr_dt': r.trn_dpr_dt.strftime('%d-%m-%Y') if r.trn_dpr_dt else '',
            'section': r.section.section_name if r.section else '',
            'machine': r.machine.machine_name if r.machine else '',
            'shift': r.shift_id,
            'working': r.machine_working,
            'customer': (r.customer.short_name or r.customer.cust_name) if r.customer else '—',
            'product': r.product.prod_name if r.product else '—',
            'batch_no': batch_no,
            'qty_nos': qty_cell,
            'total_time': r.total_time or '—',
        })
    return JsonResponse({'rows': rows})


def _pkg_cont_ajax_urls():
    return {
        'products': reverse('transactions:pkg_cont_products_ajax'),
        'logsheets': reverse('transactions:dpr_logsheets_ajax'),
        'styles': reverse('transactions:pkg_cont_styles_ajax'),
        'listRows': reverse('transactions:pkg_cont_list_ajax'),
    }


def get_pkg_cont_edit_instance(pk):
    if not pk:
        return None
    return get_object_or_404(
        TrnPkgCont.objects.select_related(
            'contractor',
            'log_sheet',
            'log_sheet__customer',
            'log_sheet__product',
            'log_sheet__batch_line',
            'pkg_style',
        ),
        pk=pk,
    )


@login_required
def pkg_cont_view(request):
    """Daily packing (contractors) — single-row entry with log sheet batch context."""
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = get_pkg_cont_edit_instance(edit_pk) if edit_pk else None

    if request.method == 'POST':
        form = PkgContForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                form.save()
            except ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
            else:
                messages.success(
                    request,
                    f'Daily packing (contractor) {"updated" if instance else "saved"} successfully.',
                )
                return redirect('transactions:pkg_cont')
    else:
        form = PkgContForm(instance=instance)
        form.initial = {**form.get_initial(), **(form.initial or {})}

    today = timezone.localdate()
    if instance and instance.pkgcont_date:
        pd = instance.pkgcont_date
        if pd > today:
            end_d = today
            start_d = end_d - timedelta(days=30)
        else:
            # 30-day window that includes the edited row (for list + Show data)
            end_d = min(today, pd + timedelta(days=14))
            start_d = end_d - timedelta(days=29)
            if pd < start_d:
                start_d = pd
                end_d = min(today, start_d + timedelta(days=29))
            if (end_d - start_d).days > 30:
                start_d = end_d - timedelta(days=30)
    else:
        end_d = today
        start_d = end_d - timedelta(days=30)
    return render(
        request,
        'transactions/pkg_cont_form.html',
        {
            'form': form,
            'edit_instance': instance,
            'pkg_cont_ajax_urls': _pkg_cont_ajax_urls(),
            'grid_defaults': {'start': start_d.isoformat(), 'end': end_d.isoformat()},
        },
    )


@login_required
def pkg_cont_delete_view(request, pk):
    return delete_object(request, TrnPkgCont, pk, 'transactions:pkg_cont', 'pkgcont_id')


@login_required
@require_GET
def pkg_cont_products_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid cust_id'}, status=400)
    prod_ids = (
        TrnLogSheet.objects.filter(customer_id=cust_id)
        .values_list('product_id', flat=True)
        .distinct()
    )
    rows = list(
        MstProd.objects.filter(prod_id__in=prod_ids).order_by('prod_name').values('prod_id', 'prod_name')
    )
    return JsonResponse({'products': rows})


@login_required
@require_GET
def pkg_cont_styles_ajax(request):
    try:
        prod_id = int(request.GET.get('prod_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid prod_id'}, status=400)
    try:
        prod = MstProd.objects.only('prod_type_id').get(pk=prod_id)
    except MstProd.DoesNotExist:
        return JsonResponse({'styles': []})
    rows = list(
        MstPkgStyle.objects.filter(pkg_type_id=prod.prod_type_id)
        .order_by('pkg_style_name')
        .values('pkg_style_id', 'pkg_style_name')
    )
    return JsonResponse({'styles': rows})


@login_required
@require_GET
def pkg_cont_list_ajax(request):
    start_raw = (request.GET.get('start') or '').strip()
    end_raw = (request.GET.get('end') or '').strip()
    start_d = parse_date(start_raw)
    end_d = parse_date(end_raw)
    if not start_d or not end_d:
        end_d = timezone.localdate()
        start_d = end_d - timedelta(days=30)
    if end_d < start_d:
        return JsonResponse({'error': 'End date must be on or after start date.'}, status=400)
    if (end_d - start_d).days > 30:
        return JsonResponse({'error': 'Date range must not exceed 30 days.'}, status=400)

    try:
        cust_id = int(request.GET.get('cust_id', '')) if (request.GET.get('cust_id') or '').strip() else None
    except ValueError:
        cust_id = None
    try:
        prod_id = int(request.GET.get('prod_id', '')) if (request.GET.get('prod_id') or '').strip() else None
    except ValueError:
        prod_id = None

    qs = (
        TrnPkgCont.objects.filter(pkgcont_date__range=(start_d, end_d))
        .select_related(
            'contractor',
            'pkg_style',
            'log_sheet',
            'log_sheet__product',
            'log_sheet__batch_line',
            'log_sheet__product__first_color',
            'log_sheet__product__second_color',
        )
        .order_by('-pkgcont_date', '-pkgcont_id')[:500]
    )
    if cust_id:
        qs = qs.filter(log_sheet__customer_id=cust_id)
    if prod_id:
        qs = qs.filter(log_sheet__product_id=prod_id)

    rows = []
    for r in qs:
        ls = r.log_sheet
        batch_display = _dpr_logsheet_batch_slot_caption(ls) if ls else ''
        rows.append({
            'pkgcont_id': r.pkgcont_id,
            'pkgcont_dt': r.pkgcont_date.strftime('%d-%m-%Y') if r.pkgcont_date else '',
            'contractor': r.contractor.opt_name if r.contractor_id else '',
            'product': ls.product.prod_name if ls and ls.product_id else '',
            'batch': batch_display,
            'pkg_style': r.pkg_style.pkg_style_name if r.pkg_style_id else '',
            'no_of_girls': r.no_of_girls if r.no_of_girls is not None else '',
            'shipper_no': r.shipper_no,
            'qty_nos': str(r.qty_nos or 0),
            'qty_loose': str(r.qty_loose) if r.qty_loose is not None else '',
            'remarks': (r.remarks or '')[:200],
            'delete_url': reverse('transactions:pkg_cont_delete', args=[r.pkgcont_id]),
            'delete_name': str(r.pkgcont_id),
        })
    return JsonResponse({'rows': rows})


def get_sales_invoice_edit_instance(pk):
    if not pk:
        return None
    batch_qs = TrnSlsDtl2.objects.select_related('log_sheet', 'log_sheet__batch_line').order_by('dtl2_id')
    lines_qs = (
        TrnSlsDtl1.objects.select_related('product', 'packing_style', 'order_line')
        .prefetch_related(Prefetch('batch_lines', queryset=batch_qs))
        .order_by('dtl1_id')
    )
    return get_object_or_404(
        TrnSlsHed.objects.select_related(
            'customer', 'transporter', 'financial_year', 'created_by', 'updated_by',
        ).prefetch_related(Prefetch('lines', queryset=lines_qs)),
        pk=pk,
    )


def _sales_invoice_recent_queryset():
    return (
        TrnSlsHed.objects.select_related('customer')
        .order_by('-invoice_id')
    )


def _sales_invoice_ajax_urls():
    return {
        'nextNumbers': reverse('transactions:sales_invoice_next_numbers_ajax'),
        'fgBatches': reverse('transactions:sales_invoice_fg_batches_ajax'),
        'orders': reverse('transactions:sales_invoice_orders_ajax'),
        'orderDetail': reverse('transactions:sales_invoice_order_detail_ajax'),
        'orderProducts': reverse('transactions:sales_invoice_order_products_ajax'),
    }


def _sales_invoice_number_suggest_payload():
    fy = get_or_create_financial_year_for_date(timezone.localdate())
    wy = fy.fy_display if fy else ''
    return {
        'invoice_no': suggested_sales_invoice_no(wy),
        'working_year': wy,
        'invoice_seq': max_invoice_sequence_for_fy(wy) + 1,
    }


@login_required
def sales_invoice_view(request):
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = get_sales_invoice_edit_instance(edit_pk) if edit_pk else None
    start_step = 1

    if request.method == 'POST':
        form = SalesInvoiceForm(request.POST, instance=instance, user=request.user)
        if form.is_valid():
            try:
                hed = form.save()
            except ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
                if 'lines_json' in form.errors:
                    start_step = 2
                elif 'reference_order' in form.errors:
                    start_step = 1
                messages.error(
                    request,
                    'The sales invoice could not be saved. Please correct the errors and try again.',
                )
            else:
                messages.success(
                    request,
                    f'Sales invoice {"updated" if instance else "saved"} successfully. '
                    f'Internal ID {hed.invoice_id}, {hed.invoice_no}.',
                )
                return redirect('transactions:sales_invoice')
        else:
            if 'lines_json' in form.errors:
                start_step = 2
            elif 'reference_order' in form.errors:
                start_step = 1
            messages.error(
                request,
                'The sales invoice could not be saved. Please correct the errors and try again.',
            )
    else:
        form = SalesInvoiceForm(instance=instance, user=request.user)
        if instance:
            form.initial = form.get_initial()
        else:
            form.initial = {**form.get_initial(), **(form.initial or {})}

    sales_invoice_page_data = {
        'startStep': start_step,
        'isEdit': bool(instance),
        'editPk': instance.pk if instance else None,
        'numberSuggest': _sales_invoice_number_suggest_payload(),
    }
    ctx = {
        'form': form,
        'recent': _sales_invoice_recent_queryset(),
        'edit_instance': instance,
        'start_step': start_step,
        'sales_invoice_ajax_urls': _sales_invoice_ajax_urls(),
        'sales_invoice_page_data': sales_invoice_page_data,
    }
    return render(request, 'transactions/sales_invoice_form.html', ctx)


@login_required
def sales_invoice_delete_view(request, pk):
    if request.method != 'POST':
        return redirect('transactions:sales_invoice')
    hed = get_object_or_404(
        TrnSlsHed.objects.select_related('financial_year').prefetch_related(
            'lines__order_line',
        ),
        pk=pk,
    )
    fy = hed.financial_year
    if fy is not None and (not fy.is_open or fy.is_closed):
        messages.error(
            request,
            f'Cannot delete sales invoice in a closed financial year ({fy.fy_display}).',
        )
        return redirect('transactions:sales_invoice')
    name = hed.invoice_no
    try:
        with transaction.atomic():
            reverse_sales_invoice_from_inventory(hed)
            affected = {
                ol_id for ol_id in hed.lines.values_list('order_line_id', flat=True) if ol_id
            }
            hed.delete()
            for ol_id in affected:
                refresh_order_line_sale_completed(ol_id)
        messages.success(request, f'"{name}" deleted successfully.')
    except ProtectedError as e:
        blocking = ', '.join(sorted({rel.__class__.__name__ for rel in e.protected_objects}))
        messages.error(
            request,
            f'Cannot delete "{name}" — it is referenced by: {blocking}.',
        )
    return redirect('transactions:sales_invoice')


@login_required
@require_GET
def sales_invoice_next_numbers_ajax(request):
    raw = (request.GET.get('invoice_dt') or '').strip()
    d = parse_date(raw) if raw else None
    if not d:
        d = timezone.localdate()
    fy = get_or_create_financial_year_for_date(d)
    wy = fy.fy_display if fy else ''
    return JsonResponse({
        'working_year': wy,
        'invoice_seq': max_invoice_sequence_for_fy(wy) + 1,
        'invoice_no': suggested_sales_invoice_no(wy),
    })


@login_required
@require_GET
def sales_invoice_fg_batches_ajax(request):
    from .forms.sales_invoice import _batch_dtl_remaining_qty_l

    try:
        cust_id = int(request.GET.get('cust_id', ''))
        order_id = int(request.GET.get('order_id', ''))
        order_line_id = int(request.GET.get('order_line_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)

    exclude_inv = (request.GET.get('exclude_invoice_id') or '').strip()
    exclude_inv_id = int(exclude_inv) if exclude_inv.isdigit() else None

    try:
        TrnSlsOrdDtl1.objects.select_related('order').get(
            pk=order_line_id,
            order_id=order_id,
            order__customer_id=cust_id,
        )
    except TrnSlsOrdDtl1.DoesNotExist:
        return JsonResponse({'error': 'Invalid order line'}, status=404)

    batch_lines = (
        TrnBatchDtl.objects.filter(
            batch__order_id=order_id,
            batch__order_line_id=order_line_id,
            batch__customer_id=cust_id,
            log_sheet_flg='Y',
            log_sheets__isnull=False,
        )
        .select_related('batch')
        .prefetch_related('log_sheets')
        .distinct()
        .order_by('-batch_no')[:400]
    )
    rows = []
    for bl in batch_lines:
        ls_count = len(bl.log_sheets.all())
        if ls_count < 1:
            continue
        remain = _batch_dtl_remaining_qty_l(bl, exclude_invoice_id=exclude_inv_id)
        if remain <= 0:
            continue
        label = bl.batch_no
        if ls_count > 1:
            label = f'{bl.batch_no} ({ls_count} colour runs)'
        rows.append({
            'batch_dtl_id': bl.dtl_id,
            'batch_no': bl.batch_no,
            'label': label,
            'mfg': bl.mfg_dt or '',
            'exp': bl.exp_dt or '',
            'batch_qty': str(remain),
            'log_sheet_count': ls_count,
        })
    return JsonResponse({'batches': rows})


@login_required
@require_GET
def sales_invoice_order_detail_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        order_id = int(request.GET.get('order_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)
    try:
        o = TrnSlsOrdHed.objects.get(pk=order_id, customer_id=cust_id)
    except TrnSlsOrdHed.DoesNotExist:
        return JsonResponse({'error': 'Invalid order selection'}, status=404)
    return JsonResponse({
        'order_id': o.order_id,
        'cust_ord_id': o.cust_ord_id,
        'ord_rec_dt': o.ord_rec_dt.isoformat() if o.ord_rec_dt else '',
        'pkg_fwd_amt': str(o.pkg_fwd_amt or 0),
        'freight_amt': str(o.frieght_amt or 0),
        'oth_charges': str(o.oth_charges or 0),
    })


@login_required
@require_GET
def sales_invoice_order_products_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
        order_id = int(request.GET.get('order_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid parameters'}, status=400)
    try:
        TrnSlsOrdHed.objects.get(pk=order_id, customer_id=cust_id)
    except TrnSlsOrdHed.DoesNotExist:
        return JsonResponse({'error': 'Invalid order selection'}, status=404)

    lines = (
        TrnSlsOrdDtl1.objects.filter(order_id=order_id)
        .select_related('product', 'packing_style')
        .order_by('dtl1_id')
    )
    out = []
    for ln in lines:
        out.append({
            'order_line_id': ln.dtl1_id,
            'prod_id': ln.product_id,
            'prod_name': ln.product.prod_name,
            'hsn_code': (ln.hsn_no or '').strip(),
            'pkg_style_id': ln.packing_style_id,
            'pkg_style_name': ln.packing_style.pkg_style_name if ln.packing_style else '',
            'pkg_style_value': ln.packing_style.pkg_style_value if ln.packing_style else None,
            'rate': str(ln.rate),
            'export_type': ln.export_type or '',
            'gst_type': ln.gst_type,
            'gst_per': str(ln.gst_per),
            'is_sale_completed': bool(ln.is_sale_completed),
        })
    return JsonResponse({'lines': out})


@login_required
@require_GET
def sales_invoice_orders_ajax(request):
    try:
        cust_id = int(request.GET.get('cust_id', ''))
    except ValueError:
        return JsonResponse({'error': 'Invalid cust_id'}, status=400)
    rows = list(
        TrnSlsOrdHed.objects.filter(customer_id=cust_id)
        .order_by('-ord_rec_dt', '-order_id')[:200]
        .values('order_id', 'cust_ord_id', 'ord_rec_dt')
    )
    inc = (request.GET.get('include_order_id') or '').strip()
    if inc:
        try:
            oid = int(inc)
        except ValueError:
            oid = None
        if oid is not None and not any(r['order_id'] == oid for r in rows):
            extra = (
                TrnSlsOrdHed.objects.filter(customer_id=cust_id, pk=oid)
                .values('order_id', 'cust_ord_id', 'ord_rec_dt')[:1]
            )
            rows = list(extra) + rows
    return JsonResponse({'orders': rows})


# =============================================================================
# RM DISPENSING BULK EXCEL IMPORT & TEMPLATE DOWNLOAD VIEWS
# =============================================================================

def _download_template_file(filename):
    file_path = os.path.join(settings.BASE_DIR, 'import_templates', filename)
    if not os.path.exists(file_path):
        raise Http404(f"Template file {filename} not found.")
    return FileResponse(
        open(file_path, 'rb'),
        as_attachment=True,
        filename=filename,
        content_type='application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
    )


@login_required
def rm_dispensing_bulk_import_view(request):
    if request.method != 'POST':
        return redirect('transactions:rm_dispensing')
    excel_file = request.FILES.get('excel_file')
    if not excel_file:
        messages.error(request, 'Please select an Excel file (.xlsx) to import.')
        return redirect('transactions:rm_dispensing')
    if not excel_file.name.lower().endswith(('.xlsx', '.xlsm')):
        messages.error(request, 'Invalid file format. Please upload a standard Excel workbook (.xlsx).')
        return redirect('transactions:rm_dispensing')
    try:
        importer = RMDispensingExcelImporter(excel_file)
        ok, msgs = importer.run()
        if ok:
            for m in msgs:
                messages.success(request, m)
        else:
            for m in msgs:
                messages.error(request, m)
    except Exception as exc:
        messages.error(request, f'Failed to process RM Dispensing Excel file: {exc}')
    return redirect('transactions:rm_dispensing')


@login_required
@require_GET
def rm_dispensing_template_download_view(request):
    return _download_template_file('RM_Dispensing_Import_Template.xlsx')


# =============================================================================
# CERTIFICATE OF ANALYSIS (COA) — FP / RM / PM
# =============================================================================

def _coa_ajax_urls():
    return {
        'nextReportNo': reverse('transactions:coa_next_report_no_ajax'),
        'subjectOptions': reverse('transactions:coa_subject_options_ajax'),
        'subjectMeta': reverse('transactions:coa_subject_meta_ajax'),
        'listRows': reverse('transactions:coa_list_ajax'),
    }


def _get_coa_edit_instance(pk):
    if not pk:
        return None
    try:
        pk_int = int(pk)
    except (TypeError, ValueError):
        return None
    return get_object_or_404(
        TrnCoaHed.objects.select_related(
            'customer', 'product', 'batch_line', 'inward', 'inward_batch', 'item', 'supplier', 'financial_year'
        ).prefetch_related('test_lines', 'assay_lines'),
        pk=pk_int,
    )


@login_required
def coa_view(request):
    edit_pk = request.GET.get('edit_pk') or request.POST.get('edit_pk')
    instance = _get_coa_edit_instance(edit_pk) if edit_pk else None

    if request.method == 'POST':
        form = CoaForm(request.POST, instance=instance)
        if form.is_valid():
            try:
                hed = form.save(user=request.user)
            except ValidationError as exc:
                if getattr(exc, 'error_dict', None):
                    for field, errs in exc.error_dict.items():
                        form.add_error(field if field in form.fields else None, errs)
                else:
                    form.add_error(None, exc)
            else:
                verb = 'updated' if instance else 'saved'
                messages.success(request, f'COA "{hed.report_no}" {verb} successfully.')
                return redirect('transactions:coa')
    else:
        if instance:
            form = CoaForm(instance=instance)
        else:
            today = timezone.localdate()
            fy = get_or_create_financial_year_for_date(today)
            form = CoaForm(initial={
                'coa_type': COA_TYPE_FP,
                'report_dt': today,
                'report_no': next_coa_report_no(COA_TYPE_FP, fy),
                'manufacturer': 'RENUMED Pharmaceutical Labs',
                'license_no': 'KD/2554-A',
                'spec_ref': 'AS PER BP / I.H.S SPECIFICATION',
            })

    end_d = timezone.localdate()
    start_d = end_d - timedelta(days=90)
    return render(
        request,
        'transactions/coa_form.html',
        {
            'form': form,
            'edit_instance': instance,
            'coa_ajax_urls': _coa_ajax_urls(),
            'grid_defaults': {'start': start_d.isoformat(), 'end': end_d.isoformat()},
        },
    )


@login_required
def coa_delete_view(request, pk):
    obj = get_object_or_404(TrnCoaHed, pk=pk)
    if request.method == 'POST':
        label = obj.report_no
        obj.delete()
        messages.success(request, f'COA "{label}" deleted successfully.')
    return redirect('transactions:coa')


@login_required
@require_GET
def coa_print_view(request, pk):
    coa = get_object_or_404(
        TrnCoaHed.objects.select_related(
            'customer', 'product', 'batch_line', 'inward', 'inward_batch', 'item', 'supplier', 'financial_year'
        ).prefetch_related('test_lines', 'assay_lines'),
        pk=pk,
    )
    return render(request, 'transactions/coa_print.html', {'coa': coa})


@login_required
@require_GET
def coa_next_report_no_ajax(request):
    coa_type = (request.GET.get('coa_type') or COA_TYPE_FP).strip().upper()
    dt_raw = (request.GET.get('report_dt') or '').strip()
    dt = parse_date(dt_raw) if dt_raw else timezone.localdate()
    if not dt:
        dt = timezone.localdate()
    fy = get_or_create_financial_year_for_date(dt)
    return JsonResponse({'report_no': next_coa_report_no(coa_type, fy)})


@login_required
@require_GET
def coa_subject_options_ajax(request):
    coa_type = (request.GET.get('coa_type') or COA_TYPE_FP).strip().upper()
    pit_cat = MstProdItemTestHed.CAT_FG if coa_type == COA_TYPE_FP else coa_type
    default_limitations = {}
    for d in (
        MstProdItemTestDtl.objects.filter(header__category=pit_cat)
        .values('test_id', 'limitation')
        .order_by('dtl_id')
    ):
        tid_s = str(d['test_id'])
        if tid_s not in default_limitations and d['limitation']:
            default_limitations[tid_s] = d['limitation']

    if coa_type == COA_TYPE_FP:
        tests_qs = MstTest.objects.filter(is_fg=True).order_by('test_name')
        batches = []
        for b in (
            TrnBatchDtl.objects.select_related('batch', 'batch__customer', 'batch__product')
            .order_by('-dtl_id')[:300]
        ):
            batches.append({
                'batch_line_id': b.dtl_id,
                'batch_no': b.batch_no,
                'prod_id': b.batch.product_id,
                'prod_name': b.batch.product.prod_name,
                'cust_id': b.batch.customer_id,
                'cust_name': b.batch.customer.cust_name,
                'label': f'{b.batch_no} — {b.batch.product.prod_name} ({b.batch.customer.short_name or b.batch.customer.cust_name})',
            })
        return JsonResponse({
            'coa_type': coa_type,
            'batches': batches,
            'tests': [{'test_id': t.test_id, 'test_name': t.test_name} for t in tests_qs],
            'limitations_map': default_limitations,
        })

    # RM or PM
    if coa_type == COA_TYPE_RM:
        tests_qs = MstTest.objects.filter(is_rm=True).order_by('test_name')
    else:
        tests_qs = MstTest.objects.filter(is_pm=True).order_by('test_name')

    inward_batches = []
    for b in (
        TrnInwDtl2.objects.select_related(
            'inward', 'inward__supplier', 'inward__customer', 'inward__grn_category', 'item', 'item__uom'
        )
        .filter(inward__grn_category__prod_cat_id=coa_type)
        .order_by('-dtl2_id')[:300]
    ):
        inward_batches.append({
            'inward_batch_id': b.dtl2_id,
            'inward_id': b.inward_id,
            'grn_no': b.inward.grn_no,
            'item_id': b.item_id,
            'item_name': b.item.item_name,
            'batch_no': b.batch_no,
            'supl_name': b.inward.supplier.supl_name if b.inward.supplier else '',
            'label': f'{b.inward.grn_no} | {b.batch_no} — {b.item.item_name}',
        })

    items = [
        {'item_id': it.item_id, 'item_name': it.item_name}
        for it in MstItem.objects.filter(item_category_id=coa_type).order_by('item_name')
    ]
    return JsonResponse({
        'coa_type': coa_type,
        'inward_batches': inward_batches,
        'items': items,
        'tests': [{'test_id': t.test_id, 'test_name': t.test_name} for t in tests_qs],
        'limitations_map': default_limitations,
    })


@login_required
@require_GET
def coa_subject_meta_ajax(request):
    coa_type = (request.GET.get('coa_type') or COA_TYPE_FP).strip().upper()
    batch_line_id = request.GET.get('batch_line_id')
    inward_batch_id = request.GET.get('inward_batch_id')
    prod_id = request.GET.get('prod_id')
    item_id = request.GET.get('item_id')

    meta = {}
    test_rows = []
    assay_rows = []
    limitations_map = {}

    if coa_type == COA_TYPE_FP:
        if batch_line_id:
            b = TrnBatchDtl.objects.select_related(
                'batch', 'batch__customer', 'batch__product', 'batch__product__uom'
            ).filter(pk=batch_line_id).first()
            if b:
                prod_id = b.batch.product_id
                uom_name = b.batch.product.uom.uom_name if b.batch.product and b.batch.product.uom else 'Tablets'
                qty_n = int(b.batch_qty_n or 0)
                meta = {
                    'cust_id': b.batch.customer_id,
                    'prod_id': b.batch.product_id,
                    'batch_line_id': b.dtl_id,
                    'batch_no': b.batch_no,
                    'batch_size': f'{qty_n:,} {uom_name}',
                    'mfg_dt': b.mfg_dt or '',
                    'exp_dt': b.exp_dt or '',
                    'manufacturer': 'RENUMED Pharmaceutical Labs',
                    'license_no': 'KD/2554-A',
                }
        if prod_id:
            hdr = MstProdItemTestHed.objects.filter(category=MstProdItemTestHed.CAT_FG, product_id=prod_id).first()
            if hdr:
                for idx, d in enumerate(
                    MstProdItemTestDtl.objects.filter(header=hdr).select_related('test').order_by('dtl_id'), start=1
                ):
                    limitations_map[str(d.test_id)] = d.limitation
                    test_rows.append({
                        'sr_no': idx,
                        'test_id': d.test_id,
                        'test_name': d.test.test_name,
                        'result': '',
                        'specification': d.limitation,
                    })
            # Suggest assay active ingredients from BOM RM if available
            cust_id_val = meta.get('cust_id')
            bom_qs = MstBomRmHed.objects.filter(product_id=prod_id)
            if cust_id_val:
                bom_qs = bom_qs.filter(customer_id=cust_id_val)
            bom = bom_qs.order_by('-spec_id').first()
            if bom:
                for b_it in MstBomRmDtl.objects.filter(spec=bom).select_related('item')[:6]:
                    assay_rows.append({
                        'ingredient_name': b_it.item.item_name,
                        'labeled_amount': '',
                        'observed_amount': '',
                        'percent_labeled': '',
                        'limit': '90.0% to 110.0%',
                    })
        return JsonResponse({'meta': meta, 'test_lines': test_rows, 'assay_lines': assay_rows, 'limitations_map': limitations_map})

    # RM or PM
    if inward_batch_id:
        ib = TrnInwDtl2.objects.select_related(
            'inward', 'inward__supplier', 'inward__customer', 'item', 'item__uom'
        ).filter(pk=inward_batch_id).first()
        if ib:
            item_id = ib.item_id
            uom_s = ib.item.uom.short_name if ib.item and ib.item.uom else ''
            meta = {
                'inward_id': ib.inward_id,
                'inward_batch_id': ib.dtl2_id,
                'item_id': ib.item_id,
                'supl_id': ib.inward.supplier_id or '',
                'cust_id': ib.inward.customer_id or '',
                'batch_no': ib.batch_no,
                'qty_received': f'{ib.batch_qty} {uom_s}'.strip(),
                'mfg_dt': ib.mfg_dt.strftime('%d/%m/%Y') if ib.mfg_dt else '',
                'exp_dt': ib.exp_dt.strftime('%d/%m/%Y') if ib.exp_dt else '',
                'grn_no': ib.inward.grn_no or '',
                'grn_dt': ib.inward.inward_dt.isoformat() if ib.inward.inward_dt else '',
                'challan_no': ib.inward.inv_no or '',
                'challan_dt': ib.inward.inv_dt.isoformat() if ib.inward.inv_dt else '',
                'receipt_dt': ib.inward.inward_dt.isoformat() if ib.inward.inward_dt else '',
            }
    if item_id:
        hdr = MstProdItemTestHed.objects.filter(category=coa_type, item_id=item_id).first()
        if hdr:
            for idx, d in enumerate(
                MstProdItemTestDtl.objects.filter(header=hdr).select_related('test').order_by('dtl_id'), start=1
            ):
                limitations_map[str(d.test_id)] = d.limitation
                test_rows.append({
                    'sr_no': idx,
                    'test_id': d.test_id,
                    'test_name': d.test.test_name,
                    'result': '',
                    'specification': d.limitation,
                })
    return JsonResponse({'meta': meta, 'test_lines': test_rows, 'assay_lines': [], 'limitations_map': limitations_map})


@login_required
@require_GET
def coa_list_ajax(request):
    coa_type = (request.GET.get('coa_type') or '').strip().upper()
    q = (request.GET.get('q') or '').strip()
    qs = TrnCoaHed.objects.select_related('product', 'item', 'customer', 'supplier').order_by('-report_dt', '-coa_id')
    if coa_type in (COA_TYPE_FP, COA_TYPE_RM, COA_TYPE_PM):
        qs = qs.filter(coa_type=coa_type)
    if q:
        qs = qs.filter(
            models.Q(report_no__icontains=q)
            | models.Q(batch_no__icontains=q)
            | models.Q(product__prod_name__icontains=q)
            | models.Q(item__item_name__icontains=q)
            | models.Q(grn_no__icontains=q)
        )
    rows = []
    for c in qs[:150]:
        rows.append({
            'coa_id': c.coa_id,
            'coa_type': c.coa_type,
            'report_no': c.report_no,
            'report_dt': c.report_dt.strftime('%d/%m/%Y') if c.report_dt else '',
            'subject': c.subject_label,
            'batch_no': c.batch_no,
            'party_or_supplier': (
                (c.customer.short_name or c.customer.cust_name)
                if c.coa_type == COA_TYPE_FP and c.customer
                else (c.supplier.supl_name if c.supplier else ((c.customer.short_name or c.customer.cust_name) if c.customer else '—'))
            ),
            'opinion': 'Complies' if c.opinion == 'COMPLIES' else 'Does Not Comply',
            'is_complies': c.opinion == 'COMPLIES',
            'edit_url': f"{reverse('transactions:coa')}?edit_pk={c.coa_id}",
            'print_url': reverse('transactions:coa_print', args=[c.coa_id]),
            'delete_url': reverse('transactions:coa_delete', args=[c.coa_id]),
        })
    return JsonResponse({'rows': rows})




