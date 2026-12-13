"""Certificate of Analysis (COA) form for FP, RM, and PM."""
import json

from django import forms
from django.core.exceptions import ValidationError
from django.db import IntegrityError
from django.db import transaction as db_transaction
from django.utils import timezone

from masters.models import (
    MstCust,
    MstItem,
    MstProd,
    MstSupplier,
    MstTest,
)

from ..models import (
    COA_OPINION_CHOICES,
    COA_OPINION_COMPLIES,
    COA_TYPE_CHOICES,
    COA_TYPE_FP,
    COA_TYPE_PM,
    COA_TYPE_RM,
    TrnBatchDtl,
    TrnCoaAssayDtl,
    TrnCoaHed,
    TrnCoaTestDtl,
    TrnInwDtl2,
    TrnInwHed,
)
from .shared_utils import validate_transaction_in_open_fy


def next_coa_report_no(coa_type: str, fy) -> str:
    """Suggest next report number like AR/FP/26-27/0001."""
    cat = coa_type if coa_type in (COA_TYPE_FP, COA_TYPE_RM, COA_TYPE_PM) else COA_TYPE_FP
    fy_code = '26-27'
    if fy and getattr(fy, 'fy_start_year', None) and getattr(fy, 'fy_end_year', None):
        fy_code = f'{str(fy.fy_start_year)[-2:]}-{str(fy.fy_end_year)[-2:]}'
    prefix = f'AR/{cat}/{fy_code}/'
    existing = TrnCoaHed.objects.filter(report_no__startswith=prefix).values_list('report_no', flat=True)
    max_seq = 0
    for rno in existing:
        tail = rno[len(prefix):].strip()
        if tail.isdigit():
            max_seq = max(max_seq, int(tail))
    return f'{prefix}{max_seq + 1:04d}'


class CoaForm(forms.Form):
    """Create or edit TrnCoaHed + TrnCoaTestDtl + TrnCoaAssayDtl."""

    coa_type = forms.ChoiceField(
        label='COA Type',
        choices=COA_TYPE_CHOICES,
        initial=COA_TYPE_FP,
        widget=forms.Select(attrs={'class': 'cu-select', 'id': 'coaType'}),
    )
    report_no = forms.CharField(
        max_length=50,
        label='Report / A.R. No.',
        error_messages={'required': 'Report / A.R. No. is required.'},
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaReportNo', 'autocomplete': 'off'}),
    )
    report_dt = forms.DateField(
        label='Date of Report / Analysis',
        error_messages={'required': 'Date of Report / Analysis is required.'},
        widget=forms.DateInput(attrs={'class': 'cu-input', 'type': 'date', 'id': 'coaReportDt'}),
    )
    receipt_dt = forms.DateField(
        required=False,
        label='Date of Receipt / Sampling',
        widget=forms.DateInput(attrs={'class': 'cu-input', 'type': 'date', 'id': 'coaReceiptDt'}),
    )
    release_dt = forms.DateField(
        required=False,
        label='Date of Release',
        widget=forms.DateInput(attrs={'class': 'cu-input', 'type': 'date', 'id': 'coaReleaseDt'}),
    )

    # FP links
    customer = forms.ModelChoiceField(
        queryset=MstCust.objects.none(),
        required=False,
        label='Customer / Party',
        empty_label='— Select customer / party —',
        widget=forms.Select(attrs={'class': 'cu-select searchable-dropdown', 'id': 'coaCustomer'}),
    )
    product = forms.ModelChoiceField(
        queryset=MstProd.objects.none(),
        required=False,
        label='Product Name (FP)',
        empty_label='— Select product —',
        widget=forms.Select(attrs={'class': 'cu-select searchable-dropdown', 'id': 'coaProduct'}),
    )
    batch_line_id = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'coaBatchLineId'}),
    )

    # RM / PM links
    inward_id = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'coaInwardId'}),
    )
    inward_batch_id = forms.IntegerField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'coaInwardBatchId'}),
    )
    item = forms.ModelChoiceField(
        queryset=MstItem.objects.none(),
        required=False,
        label='Item Name (RM / PM)',
        empty_label='— Select item —',
        widget=forms.Select(attrs={'class': 'cu-select searchable-dropdown', 'id': 'coaItem'}),
    )
    supplier = forms.ModelChoiceField(
        queryset=MstSupplier.objects.none(),
        required=False,
        label='Supplier',
        empty_label='— Select supplier —',
        widget=forms.Select(attrs={'class': 'cu-select searchable-dropdown', 'id': 'coaSupplier'}),
    )

    batch_no = forms.CharField(
        max_length=40,
        label='Batch No.',
        error_messages={'required': 'Batch No. is required.'},
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaBatchNo', 'autocomplete': 'off'}),
    )
    batch_size = forms.CharField(
        required=False,
        max_length=60,
        label='Batch Size',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaBatchSize', 'autocomplete': 'off'}),
    )
    qty_received = forms.CharField(
        required=False,
        max_length=60,
        label='Qty. Received',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaQtyReceived', 'autocomplete': 'off'}),
    )
    mfg_dt = forms.CharField(
        required=False,
        max_length=20,
        label='Mfg. Date',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaMfgDt', 'placeholder': 'MM/YYYY or YYYY-MM-DD', 'autocomplete': 'off'}),
    )
    exp_dt = forms.CharField(
        required=False,
        max_length=20,
        label='Exp. Date',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaExpDt', 'placeholder': 'MM/YYYY or YYYY-MM-DD', 'autocomplete': 'off'}),
    )
    sampled_qty = forms.CharField(
        required=False,
        max_length=80,
        label='Sampled Qty / Qty. Spl',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaSampledQty', 'placeholder': 'e.g. 10X10 Tablets / 1X1 meter', 'autocomplete': 'off'}),
    )
    sampled_by = forms.CharField(
        required=False,
        max_length=80,
        label='Sampled By',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaSampledBy', 'autocomplete': 'off'}),
    )
    manufacturer = forms.CharField(
        required=False,
        max_length=150,
        label='Manufacturer',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaManufacturer', 'autocomplete': 'off'}),
    )
    license_no = forms.CharField(
        required=False,
        max_length=80,
        label='License Code',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaLicenseNo', 'autocomplete': 'off'}),
    )
    spec_ref = forms.CharField(
        required=False,
        max_length=150,
        label='Specification / PMS No.',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaSpecRef', 'placeholder': 'e.g. AS PER BP / I.H.S / I.P. / PMS NO', 'autocomplete': 'off'}),
    )
    challan_no = forms.CharField(
        required=False,
        max_length=60,
        label='Challan No.',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaChallanNo', 'autocomplete': 'off'}),
    )
    challan_dt = forms.DateField(
        required=False,
        label='Challan Date',
        widget=forms.DateInput(attrs={'class': 'cu-input', 'type': 'date', 'id': 'coaChallanDt'}),
    )
    grn_no = forms.CharField(
        required=False,
        max_length=40,
        label='G.R.N. No.',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaGrnNo', 'autocomplete': 'off'}),
    )
    grn_dt = forms.DateField(
        required=False,
        label='G.R.N. Date',
        widget=forms.DateInput(attrs={'class': 'cu-input', 'type': 'date', 'id': 'coaGrnDt'}),
    )
    ptl_ref = forms.CharField(
        required=False,
        max_length=120,
        label='P.T.L. R. No. & Date',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaPtlRef', 'autocomplete': 'off'}),
    )

    opinion = forms.ChoiceField(
        label='Opinion / Compliance',
        choices=COA_OPINION_CHOICES,
        initial=COA_OPINION_COMPLIES,
        widget=forms.Select(attrs={'class': 'cu-select', 'id': 'coaOpinion'}),
    )
    remarks = forms.CharField(
        required=False,
        max_length=500,
        label='Remarks',
        widget=forms.Textarea(attrs={'class': 'cu-textarea', 'id': 'coaRemarks', 'rows': '2', 'maxlength': '500'}),
    )

    analysed_by = forms.CharField(
        required=False,
        max_length=100,
        label='Analysed By (QC Assistant Chemist)',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaAnalysedBy', 'autocomplete': 'off'}),
    )
    reviewed_by = forms.CharField(
        required=False,
        max_length=100,
        label='Review By (QC Executive)',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaReviewedBy', 'autocomplete': 'off'}),
    )
    checked_by = forms.CharField(
        required=False,
        max_length=100,
        label='Checked By (QC In-Charge)',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaCheckedBy', 'autocomplete': 'off'}),
    )
    approved_by = forms.CharField(
        required=False,
        max_length=100,
        label='Approved By (QA Manager)',
        widget=forms.TextInput(attrs={'class': 'cu-input', 'id': 'coaApprovedBy', 'autocomplete': 'off'}),
    )

    test_lines_json = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'coaTestLinesJson'}),
    )
    assay_lines_json = forms.CharField(
        required=False,
        widget=forms.HiddenInput(attrs={'id': 'coaAssayLinesJson'}),
    )

    def __init__(self, *args, instance=None, **kwargs):
        self._instance = instance
        user_initial = kwargs.pop('initial', None) or {}
        inst_initial = {}
        if instance is not None:
            test_rows = [
                {
                    'sr_no': r.sr_no,
                    'test_id': r.test_id or '',
                    'test_name': r.test_name,
                    'result': r.result,
                    'specification': r.specification,
                }
                for r in instance.test_lines.all().order_by('sr_no', 'dtl_id')
            ]
            assay_rows = [
                {
                    'ingredient_name': a.ingredient_name,
                    'labeled_amount': a.labeled_amount,
                    'observed_amount': a.observed_amount,
                    'percent_labeled': a.percent_labeled,
                    'limit': a.limit,
                }
                for a in instance.assay_lines.all().order_by('assay_id')
            ]
            inst_initial = {
                'coa_type': instance.coa_type,
                'report_no': instance.report_no,
                'report_dt': instance.report_dt,
                'receipt_dt': instance.receipt_dt,
                'release_dt': instance.release_dt,
                'customer': instance.customer_id,
                'product': instance.product_id,
                'batch_line_id': instance.batch_line_id,
                'inward_id': instance.inward_id,
                'inward_batch_id': instance.inward_batch_id,
                'item': instance.item_id,
                'supplier': instance.supplier_id,
                'batch_no': instance.batch_no,
                'batch_size': instance.batch_size,
                'qty_received': instance.qty_received,
                'mfg_dt': instance.mfg_dt,
                'exp_dt': instance.exp_dt,
                'sampled_qty': instance.sampled_qty,
                'sampled_by': instance.sampled_by,
                'manufacturer': instance.manufacturer,
                'license_no': instance.license_no,
                'spec_ref': instance.spec_ref,
                'challan_no': instance.challan_no,
                'challan_dt': instance.challan_dt,
                'grn_no': instance.grn_no,
                'grn_dt': instance.grn_dt,
                'ptl_ref': instance.ptl_ref,
                'opinion': instance.opinion,
                'remarks': instance.remarks,
                'analysed_by': instance.analysed_by,
                'reviewed_by': instance.reviewed_by,
                'checked_by': instance.checked_by,
                'approved_by': instance.approved_by,
                'test_lines_json': json.dumps(test_rows),
                'assay_lines_json': json.dumps(assay_rows),
            }
        kwargs['initial'] = {**inst_initial, **user_initial}
        super().__init__(*args, **kwargs)
        self.fields['customer'].queryset = MstCust.objects.all().order_by('cust_name')
        self.fields['product'].queryset = MstProd.objects.all().order_by('prod_name')
        self.fields['item'].queryset = MstItem.objects.all().order_by('item_name')
        self.fields['supplier'].queryset = MstSupplier.objects.all().order_by('supl_name')

    def clean_report_no(self):
        rno = (self.cleaned_data.get('report_no') or '').strip()
        if not rno:
            raise forms.ValidationError('Report / A.R. No. is required.')
        qs = TrnCoaHed.objects.filter(report_no__iexact=rno)
        if self._instance and getattr(self._instance, 'pk', None):
            qs = qs.exclude(pk=self._instance.pk)
        if qs.exists():
            raise forms.ValidationError(f'Report No. "{rno}" already exists.')
        return rno

    def clean_report_dt(self):
        d = self.cleaned_data.get('report_dt')
        if d:
            try:
                fy = validate_transaction_in_open_fy(d)
            except ValidationError as e:
                raise forms.ValidationError(list(e.messages))
            if d > timezone.localdate():
                raise forms.ValidationError('Report date cannot be in the future.')
            self.cleaned_data['_fy'] = fy
        return d

    def clean(self):
        cd = super().clean()
        coa_type = cd.get('coa_type') or COA_TYPE_FP

        if coa_type == COA_TYPE_FP:
            if not cd.get('product'):
                self.add_error('product', 'Product (FP) is required for Finished Product COA.')
        else:
            if not cd.get('item'):
                self.add_error('item', f'Item is required for {coa_type} COA.')

        # Parse test lines JSON
        raw_tests = (cd.get('test_lines_json') or '').strip()
        try:
            test_rows = json.loads(raw_tests) if raw_tests else []
        except json.JSONDecodeError:
            self.add_error('test_lines_json', 'Invalid test lines data.')
            return cd
        if not isinstance(test_rows, list) or not test_rows:
            self.add_error('test_lines_json', 'Add at least one Test Applied row.')
            return cd

        clean_tests = []
        for idx, row in enumerate(test_rows, start=1):
            tname = str((row or {}).get('test_name') or '').strip()
            tid_raw = (row or {}).get('test_id')
            test_obj = None
            if tid_raw not in (None, ''):
                try:
                    test_obj = MstTest.objects.filter(pk=int(tid_raw)).first()
                except (ValueError, TypeError):
                    test_obj = None
                if test_obj and not tname:
                    tname = test_obj.test_name
            if not tname:
                self.add_error('test_lines_json', f'Test row {idx}: Test name is required.')
                return cd
            clean_tests.append({
                'sr_no': int((row or {}).get('sr_no') or idx),
                'test': test_obj,
                'test_name': tname[:200],
                'result': str((row or {}).get('result') or '').strip()[:300],
                'specification': str((row or {}).get('specification') or '').strip()[:300],
            })
        cd['_clean_tests'] = clean_tests

        # Parse assay lines JSON (optional, primarily for FP)
        raw_assay = (cd.get('assay_lines_json') or '').strip()
        try:
            assay_rows = json.loads(raw_assay) if raw_assay else []
        except json.JSONDecodeError:
            self.add_error('assay_lines_json', 'Invalid assay ingredient lines data.')
            return cd
        clean_assays = []
        if isinstance(assay_rows, list):
            for row in assay_rows:
                ing = str((row or {}).get('ingredient_name') or '').strip()
                if not ing:
                    continue
                clean_assays.append({
                    'ingredient_name': ing[:200],
                    'labeled_amount': str((row or {}).get('labeled_amount') or '').strip()[:60],
                    'observed_amount': str((row or {}).get('observed_amount') or '').strip()[:60],
                    'percent_labeled': str((row or {}).get('percent_labeled') or '').strip()[:40],
                    'limit': str((row or {}).get('limit') or '').strip()[:80],
                })
        cd['_clean_assays'] = clean_assays

        # Resolve optional transaction foreign keys safely
        bl_id = cd.get('batch_line_id')
        cd['_batch_line'] = TrnBatchDtl.objects.filter(pk=bl_id).first() if bl_id else None
        inw_id = cd.get('inward_id')
        cd['_inward'] = TrnInwHed.objects.filter(pk=inw_id).first() if inw_id else None
        inw_b_id = cd.get('inward_batch_id')
        cd['_inward_batch'] = TrnInwDtl2.objects.filter(pk=inw_b_id).first() if inw_b_id else None

        return cd

    def save(self, user=None) -> TrnCoaHed:
        cd = self.cleaned_data
        fy = cd.get('_fy')
        if not fy and cd.get('report_dt'):
            fy = validate_transaction_in_open_fy(cd['report_dt'])

        try:
            with db_transaction.atomic():
                if self._instance and getattr(self._instance, 'pk', None):
                    hed = TrnCoaHed.objects.select_for_update().get(pk=self._instance.pk)
                else:
                    hed = TrnCoaHed()
                    if user and getattr(user, 'is_authenticated', False):
                        hed.created_by = user

                hed.coa_type = cd['coa_type']
                hed.report_no = cd['report_no']
                hed.financial_year = fy
                hed.customer = cd.get('customer')
                hed.product = cd.get('product') if cd['coa_type'] == COA_TYPE_FP else None
                hed.batch_line = cd.get('_batch_line') if cd['coa_type'] == COA_TYPE_FP else None
                hed.inward = cd.get('_inward') if cd['coa_type'] in (COA_TYPE_RM, COA_TYPE_PM) else None
                hed.inward_batch = cd.get('_inward_batch') if cd['coa_type'] in (COA_TYPE_RM, COA_TYPE_PM) else None
                hed.item = cd.get('item') if cd['coa_type'] in (COA_TYPE_RM, COA_TYPE_PM) else None
                hed.supplier = cd.get('supplier') if cd['coa_type'] in (COA_TYPE_RM, COA_TYPE_PM) else None

                hed.batch_no = (cd.get('batch_no') or '').strip()
                hed.batch_size = (cd.get('batch_size') or '').strip()
                hed.qty_received = (cd.get('qty_received') or '').strip()
                hed.mfg_dt = (cd.get('mfg_dt') or '').strip()
                hed.exp_dt = (cd.get('exp_dt') or '').strip()
                hed.sampled_qty = (cd.get('sampled_qty') or '').strip()
                hed.sampled_by = (cd.get('sampled_by') or '').strip()
                hed.receipt_dt = cd.get('receipt_dt')
                hed.report_dt = cd['report_dt']
                hed.release_dt = cd.get('release_dt')
                hed.manufacturer = (cd.get('manufacturer') or '').strip()
                hed.license_no = (cd.get('license_no') or '').strip()
                hed.spec_ref = (cd.get('spec_ref') or '').strip()
                hed.challan_no = (cd.get('challan_no') or '').strip()
                hed.challan_dt = cd.get('challan_dt')
                hed.grn_no = (cd.get('grn_no') or '').strip()
                hed.grn_dt = cd.get('grn_dt')
                hed.ptl_ref = (cd.get('ptl_ref') or '').strip()
                hed.opinion = cd['opinion']
                hed.remarks = (cd.get('remarks') or '').strip()
                hed.analysed_by = (cd.get('analysed_by') or '').strip()
                hed.reviewed_by = (cd.get('reviewed_by') or '').strip()
                hed.checked_by = (cd.get('checked_by') or '').strip()
                hed.approved_by = (cd.get('approved_by') or '').strip()
                hed.save()

                hed.test_lines.all().delete()
                TrnCoaTestDtl.objects.bulk_create([
                    TrnCoaTestDtl(
                        coa=hed,
                        sr_no=row['sr_no'],
                        test=row['test'],
                        test_name=row['test_name'],
                        result=row['result'],
                        specification=row['specification'],
                    )
                    for row in cd['_clean_tests']
                ])

                hed.assay_lines.all().delete()
                if cd['coa_type'] == COA_TYPE_FP and cd['_clean_assays']:
                    TrnCoaAssayDtl.objects.bulk_create([
                        TrnCoaAssayDtl(
                            coa=hed,
                            ingredient_name=row['ingredient_name'],
                            labeled_amount=row['labeled_amount'],
                            observed_amount=row['observed_amount'],
                            percent_labeled=row['percent_labeled'],
                            limit=row['limit'],
                        )
                        for row in cd['_clean_assays']
                    ])
                return hed
        except IntegrityError as exc:
            raise forms.ValidationError(f'Could not save COA: {exc}') from exc
