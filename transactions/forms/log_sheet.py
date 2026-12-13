"""Granulation log sheet entry."""
import json
import os
import re
from collections import defaultdict
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation

from django import forms
from django.conf import settings
from django.core.exceptions import ValidationError
from django.core.validators import FileExtensionValidator
from django.db import IntegrityError, models
from django.db import transaction as db_transaction
from django.utils import timezone
from django.utils.dateparse import parse_date

from masters.models import (
    MstCust,
    MstCustProd,
    MstItem,
    MstMachine,
    MstPkgStyle,
    MstProd,
    MstProdCat,
    MstSection,
    MstSupplier,
    MstTransport,
    MstBomRmHed,
    MstBomRmDtl,
)

from ..constants import (
    GRN_CATEGORY_IDS,
    GRN_NO_PATTERN,
    GST_TYPE_EXEMPTED,
    GST_TYPE_IGST,
    GST_TYPE_IDS,
    QTY_DECIMAL_PLACES,
    REGISTER_NO_PATTERN,
    SO_QTY_DECIMAL_PLACES,
)
from ..models import (
    LOGSHEET_LAYER_SLOT_CHOICES,
    LOGSHEET_LAYER_SLOT_FIRST,
    LOGSHEET_LAYER_SLOT_SECOND,
    LOGSHEET_LAYER_SLOT_SINGLE,
    LOGSHEET_SHIFT_CHOICES,
    TrnBatchDtl,
    TrnBatchHed,
    TrnInwDtl1,
    TrnInwDtl2,
    TrnInwHed,
    TrnLogSheet,
    TrnSlsOrdDtl1,
    TrnSlsOrdDtl2,
    TrnSlsOrdHed,
    TrnlssDtl,
    TrnlssHed,
    logsheet_split_batch_qty,
)
from .shared_utils import (
    _granulation_section_key,
    _parse_mmm_yyyy,
    _ym_key,
    validate_transaction_in_open_fy,
)

class LogSheetForm(forms.Form):
    """Create one granulation log sheet row; set batch log_sheet_flg when fully logged."""

    gran_dt = forms.DateField(
        label='Granulation date',
        error_messages={'required': 'Granulation date is required.'},
        widget=forms.DateInput(attrs={'class': 'cu-input', 'type': 'date', 'id': 'lsGranDt'}),
    )
    section = forms.ModelChoiceField(
        queryset=MstSection.objects.none(),
        label='Section',
        empty_label='— Select section —',
        error_messages={'required': 'Section is required.'},
        widget=forms.Select(attrs={'class': 'cu-select searchable-dropdown', 'id': 'lsSection'}),
    )
    shift = forms.ChoiceField(
        choices=LOGSHEET_SHIFT_CHOICES,
        label='Shift',
        error_messages={'required': 'Shift is required.'},
        widget=forms.Select(attrs={'class': 'cu-select', 'id': 'lsShift'}),
    )
    customer = forms.ModelChoiceField(
        queryset=MstCust.objects.none(),
        label='Customer',
        empty_label='— Select customer —',
        error_messages={'required': 'Customer is required.'},
        widget=forms.Select(attrs={'class': 'cu-select searchable-dropdown', 'id': 'lsCustomer'}),
    )
    product = forms.ModelChoiceField(
        queryset=MstProd.objects.none(),
        label='Product',
        empty_label='— Select product —',
        error_messages={'required': 'Product is required.'},
        widget=forms.Select(attrs={'class': 'cu-select searchable-dropdown', 'id': 'lsProduct'}),
    )
    batch_dtl_id = forms.IntegerField(
        label='Batch',
        error_messages={'required': 'Select a pending batch.', 'invalid': 'Invalid batch selection.'},
        widget=forms.HiddenInput(attrs={'id': 'lsBatchDtlId'}),
    )
    batch_dtl_ids = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'lsBatchDtlIds'}),
    )
    mfg_dt = forms.CharField(
        max_length=8,
        label='MFG date',
        widget=forms.TextInput(attrs={
            'class': 'cu-input',
            'id': 'lsMfgValue',
            'type': 'hidden',
            'placeholder': 'MMM-YYYY',
            'autocomplete': 'off',
        }),
    )
    exp_dt = forms.CharField(
        max_length=8,
        label='EXP date',
        widget=forms.TextInput(attrs={
            'class': 'cu-input',
            'id': 'lsExpValue',
            'type': 'hidden',
            'placeholder': 'MMM-YYYY',
            'autocomplete': 'off',
        }),
    )
    layer_slot = forms.ChoiceField(
        label='Layer / colour',
        choices=LOGSHEET_LAYER_SLOT_CHOICES,
        initial=LOGSHEET_LAYER_SLOT_SINGLE,
        widget=forms.HiddenInput(attrs={'id': 'lsLayerSlot'}),
    )
    blend_dt = forms.DateField(
        required=False,
        label='Blending date',
        widget=forms.DateInput(attrs={'class': 'cu-input', 'type': 'date', 'id': 'lsBlendDt'}),
    )

    def __init__(self, *args, **kwargs):
        self.instance = kwargs.pop('instance', None)
        super().__init__(*args, **kwargs)
        self.fields['customer'].queryset = MstCust.objects.all().order_by('cust_name')
        self.fields['product'].queryset = MstProd.objects.all().order_by('prod_name')
        gran_ids = [
            s.section_id
            for s in MstSection.objects.all().only('section_id', 'section_name').order_by('section_name')
            if _granulation_section_key(s.section_name)
        ]
        self.fields['section'].queryset = MstSection.objects.filter(section_id__in=gran_ids).order_by(
            'section_name',
        )
        if self.instance and not self.is_bound:
            self.initial.update(self.get_initial())

    def get_initial(self):
        if not self.instance:
            return {}
        ls = self.instance
        b = ls.batch_line
        return {
            'gran_dt': ls.gran_dt,
            'section': ls.section_id,
            'shift': ls.shift_id,
            'customer': ls.customer_id,
            'product': ls.product_id,
            'batch_dtl_id': ls.batch_line_id,
            'mfg_dt': b.mfg_dt if b else '',
            'exp_dt': b.exp_dt if b else '',
            'layer_slot': ls.layer_slot,
            'blend_dt': ls.blend_dt,
        }

    def clean_section(self):
        sec = self.cleaned_data.get('section')
        if sec and not _granulation_section_key(sec.section_name):
            raise forms.ValidationError('Section must be Granulation-I or Granulation-II.')
        return sec

    def clean_gran_dt(self):
        d = self.cleaned_data.get('gran_dt')
        if d:
            try:
                validate_transaction_in_open_fy(d)
            except ValidationError as e:
                raise forms.ValidationError(list(e.messages))
            if d > timezone.localdate():
                raise forms.ValidationError('Granulation date cannot be in the future.')
        return d

    def clean_mfg_dt(self):
        raw = self.cleaned_data.get('mfg_dt')
        _y, _m, norm = _parse_mmm_yyyy(raw, 'Manufacturing')
        return norm

    def clean_exp_dt(self):
        raw = self.cleaned_data.get('exp_dt')
        _y, _m, norm = _parse_mmm_yyyy(raw, 'Expiry')
        return norm

    def clean(self):
        cd = super().clean()
        cust = cd.get('customer')
        prod = cd.get('product')
        bpk = cd.get('batch_dtl_id')
        if not cust or not prod or bpk is None:
            return cd

        if not MstCustProd.objects.filter(customer=cust, product=prod).exists():
            self.add_error('product', 'This product is not linked to the selected customer.')

        try:
            line = (
                TrnBatchDtl.objects.select_related('batch', 'batch__customer', 'batch__product', 'batch__order')
                .get(pk=int(bpk))
            )
        except (TrnBatchDtl.DoesNotExist, TypeError, ValueError):
            self.add_error('batch_dtl_id', 'Invalid batch allocation line.')
            return cd

        if line.batch.customer_id != cust.pk:
            self.add_error('batch_dtl_id', 'Batch does not belong to the selected customer.')
        if line.batch.product_id != prod.pk:
            self.add_error('batch_dtl_id', 'Batch does not belong to the selected product.')

        if line.log_sheet_flg == 'Y':
            if not self.instance or self.instance.batch_line_id != line.pk:
                self.add_error('batch_dtl_id', 'This batch is already fully logged.')

        line_prod = line.batch.product
        pl = line_prod.tablet_layer
        slot = (cd.get('layer_slot') or LOGSHEET_LAYER_SLOT_SINGLE).strip()
        if pl == MstProd.LAYER_SINGLE:
            if slot != LOGSHEET_LAYER_SLOT_SINGLE:
                self.add_error('layer_slot', 'Single-layer batches use one log sheet only.')
            else:
                qs_single = TrnLogSheet.objects.filter(batch_line=line, layer_slot=LOGSHEET_LAYER_SLOT_SINGLE)
                if self.instance:
                    qs_single = qs_single.exclude(pk=self.instance.pk)
                if qs_single.exists():
                    self.add_error('batch_dtl_id', 'This batch is already used on a log sheet.')
        elif pl == MstProd.LAYER_DOUBLE:
            if slot not in (LOGSHEET_LAYER_SLOT_FIRST, LOGSHEET_LAYER_SLOT_SECOND):
                self.add_error('layer_slot', 'Choose first or second colour for this double-layer batch.')
            else:
                qs_double = TrnLogSheet.objects.filter(batch_line=line, layer_slot=slot)
                if self.instance:
                    qs_double = qs_double.exclude(pk=self.instance.pk)
                if qs_double.exists():
                    self.add_error('batch_dtl_id', 'This colour is already logged for this batch.')
        else:
            self.add_error('batch_dtl_id', 'Unsupported tablet layer on product.')

        mfg = cd.get('mfg_dt')
        exp = cd.get('exp_dt')
        if mfg and exp:
            y1, m1, _ = _parse_mmm_yyyy(mfg, 'Manufacturing')
            y2, m2, _ = _parse_mmm_yyyy(exp, 'Expiry')
            if _ym_key(y2, m2) <= _ym_key(y1, m1):
                self.add_error('exp_dt', 'Batch expiry must be after manufacturing month.')

        cd['_batch_line'] = line
        return cd

    def save(self):
        cd = self.cleaned_data
        line = cd['_batch_line']
        slot = cd['layer_slot']
        try:
            with db_transaction.atomic():
                locked = (
                    TrnBatchDtl.objects.select_for_update()
                    .select_related('batch__product')
                    .get(pk=line.pk)
                )
                if not self.instance or self.instance.batch_line_id != locked.pk:
                    if locked.log_sheet_flg != 'N':
                        raise forms.ValidationError({'batch_dtl_id': 'This batch was just completed by another user.'})

                pl = locked.batch.product.tablet_layer
                if pl == MstProd.LAYER_SINGLE:
                    qs_chk = TrnLogSheet.objects.filter(batch_line_id=locked.pk, layer_slot=LOGSHEET_LAYER_SLOT_SINGLE)
                    if self.instance:
                        qs_chk = qs_chk.exclude(pk=self.instance.pk)
                    if qs_chk.exists():
                        raise forms.ValidationError({'batch_dtl_id': 'This batch is already used on a log sheet.'})
                else:
                    qs_chk = TrnLogSheet.objects.filter(batch_line_id=locked.pk, layer_slot=slot)
                    if self.instance:
                        qs_chk = qs_chk.exclude(pk=self.instance.pk)
                    if qs_chk.exists():
                        raise forms.ValidationError({'batch_dtl_id': 'This colour is already logged for this batch.'})

                mfg = cd['mfg_dt']
                exp = cd['exp_dt']
                y1, m1, _ = _parse_mmm_yyyy(mfg, 'Manufacturing')
                y2, m2, _ = _parse_mmm_yyyy(exp, 'Expiry')
                if _ym_key(y2, m2) <= _ym_key(y1, m1):
                    raise forms.ValidationError({'exp_dt': 'Batch expiry must be after manufacturing month.'})
                locked.mfg_dt = mfg
                locked.exp_dt = exp

                if self.instance:
                    row = self.instance
                    old_bl_id = row.batch_line_id
                    row.section = cd['section']
                    row.gran_dt = cd['gran_dt']
                    row.customer = cd['customer']
                    row.shift_id = cd['shift']
                    row.product = cd['product']
                    row.batch_line = locked
                    row.blend_dt = cd.get('blend_dt')
                    row.layer_slot = slot
                    row.save()
                    if old_bl_id and old_bl_id != locked.pk:
                        old_bl = TrnBatchDtl.objects.filter(pk=old_bl_id).first()
                        if old_bl:
                            old_pl = old_bl.batch.product.tablet_layer if old_bl.batch and old_bl.batch.product else None
                            if old_pl == MstProd.LAYER_DOUBLE:
                                h1 = TrnLogSheet.objects.filter(batch_line_id=old_bl.pk, layer_slot=LOGSHEET_LAYER_SLOT_FIRST).exists()
                                h2 = TrnLogSheet.objects.filter(batch_line_id=old_bl.pk, layer_slot=LOGSHEET_LAYER_SLOT_SECOND).exists()
                                old_bl.log_sheet_flg = 'Y' if (h1 and h2) else 'N'
                            else:
                                old_bl.log_sheet_flg = 'Y' if TrnLogSheet.objects.filter(batch_line_id=old_bl.pk).exists() else 'N'
                            old_bl.save(update_fields=['log_sheet_flg'])
                else:
                    row = TrnLogSheet(
                        section=cd['section'],
                        gran_dt=cd['gran_dt'],
                        customer=cd['customer'],
                        shift_id=cd['shift'],
                        product=cd['product'],
                        batch_line=locked,
                        blend_dt=cd.get('blend_dt'),
                        dpr_flg='N',
                        layer_slot=slot,
                    )
                    row.save()

                if pl == MstProd.LAYER_SINGLE:
                    locked.log_sheet_flg = 'Y'
                else:
                    has_first = TrnLogSheet.objects.filter(
                        batch_line_id=locked.pk,
                        layer_slot=LOGSHEET_LAYER_SLOT_FIRST,
                    ).exists()
                    has_second = TrnLogSheet.objects.filter(
                        batch_line_id=locked.pk,
                        layer_slot=LOGSHEET_LAYER_SLOT_SECOND,
                    ).exists()
                    locked.log_sheet_flg = 'Y' if has_first and has_second else 'N'
                locked.save(update_fields=['mfg_dt', 'exp_dt', 'log_sheet_flg'])

                # If multiple batches were selected on create, save the remaining batches too.
                if not self.instance:
                    raw_ids = (cd.get('batch_dtl_ids') or '').strip()
                    extra_ids = []
                    for part in raw_ids.split(','):
                        part = part.strip()
                        if part.isdigit() and int(part) != locked.pk:
                            extra_ids.append(int(part))
                    for eid in extra_ids:
                        elocked = (
                            TrnBatchDtl.objects.select_for_update()
                            .select_related('batch__customer', 'batch__product')
                            .filter(pk=eid, batch__customer=cd['customer'], batch__product=cd['product'])
                            .first()
                        )
                        if not elocked:
                            continue
                        if pl == MstProd.LAYER_SINGLE and TrnLogSheet.objects.filter(batch_line_id=elocked.pk, layer_slot=LOGSHEET_LAYER_SLOT_SINGLE).exists():
                            continue
                        if pl == MstProd.LAYER_DOUBLE and TrnLogSheet.objects.filter(batch_line_id=elocked.pk, layer_slot=slot).exists():
                            continue
                        TrnLogSheet(
                            section=cd['section'],
                            gran_dt=cd['gran_dt'],
                            customer=cd['customer'],
                            shift_id=cd['shift'],
                            product=cd['product'],
                            batch_line=elocked,
                            blend_dt=cd.get('blend_dt'),
                            dpr_flg='N',
                            layer_slot=slot,
                        ).save()
                        if pl == MstProd.LAYER_SINGLE:
                            elocked.log_sheet_flg = 'Y'
                        else:
                            h1 = TrnLogSheet.objects.filter(batch_line_id=elocked.pk, layer_slot=LOGSHEET_LAYER_SLOT_FIRST).exists()
                            h2 = TrnLogSheet.objects.filter(batch_line_id=elocked.pk, layer_slot=LOGSHEET_LAYER_SLOT_SECOND).exists()
                            elocked.log_sheet_flg = 'Y' if h1 and h2 else 'N'
                        elocked.save(update_fields=['log_sheet_flg'])
                return row
        except IntegrityError:
            raise forms.ValidationError(
                'Could not save: this batch may already be on a log sheet, or a database constraint failed.'
            ) from None
