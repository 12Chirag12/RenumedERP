from datetime import date
from decimal import Decimal

from django.core.exceptions import ValidationError
from django.test import TestCase
from django.urls import reverse

from masters.models import FinancialYear, MstCust, MstProdCat, MstState, MstSupplier, MstTransport
from transactions.models import TrnInwHed
from transactions.numbering import max_grn_sequence_for_fy, suggested_grn_no
from transactions.utils import (
    get_financial_year_from_date,
    get_working_year_for_date,
    rollover_financial_year,
    validate_fy_closure,
    validate_transaction_in_open_fy,
)


class WorkingYearForDateTests(TestCase):
    def test_mar_31_uses_prior_start_year(self):
        self.assertEqual(get_working_year_for_date(date(2026, 3, 31)), (2025, 2026))

    def test_apr_1_uses_current_start_year(self):
        self.assertEqual(get_working_year_for_date(date(2026, 4, 1)), (2026, 2027))

    def test_leap_feb_in_fy(self):
        self.assertEqual(get_working_year_for_date(date(2024, 2, 29)), (2023, 2024))


class FinancialYearLookupAndFormRulesTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )

    def test_get_financial_year_from_date(self):
        fy = get_financial_year_from_date(date(2026, 1, 15))
        self.assertEqual(fy.fy_display, '2025-26')

    def test_validate_transaction_creates_fy_if_missing(self):
        self.assertFalse(FinancialYear.objects.filter(fy_start_year=2010).exists())
        fy = validate_transaction_in_open_fy(date(2010, 6, 1))
        self.assertTrue(FinancialYear.objects.filter(fy_start_year=2010).exists())
        self.assertEqual(fy.fy_start_year, 2010)
        self.assertTrue(fy.is_open)

    def test_validate_transaction_closed_fy(self):
        # Cannot mark the current FY closed at DB level; clear current first.
        FinancialYear.objects.filter(fy_start_year=2025).update(is_current=False)
        FinancialYear.objects.filter(fy_start_year=2025).update(is_open=False, is_closed=True)
        with self.assertRaises(ValidationError):
            validate_transaction_in_open_fy(date(2026, 1, 15))


class RolloverAndClosureTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        FinancialYear.objects.create(
            fy_start_year=2024,
            fy_end_year=2025,
            fy_display='2024-25',
            start_date=date(2024, 4, 1),
            end_date=date(2025, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=False,
            is_open=True,
            is_closed=False,
        )

    def test_rollover_marks_new_current_and_opens(self):
        rollover_financial_year(2025)
        old = FinancialYear.objects.get(fy_start_year=2024)
        new = FinancialYear.objects.get(fy_start_year=2025)
        self.assertFalse(old.is_current)
        self.assertTrue(new.is_current)
        self.assertTrue(new.is_open)
        self.assertFalse(new.is_closed)

    def test_validate_fy_closure_blocks_current_before_end(self):
        FinancialYear.objects.all().delete()
        fy = FinancialYear.objects.create(
            fy_start_year=2030,
            fy_end_year=2031,
            fy_display='2030-31',
            start_date=date(2030, 4, 1),
            end_date=date(2031, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        with self.assertRaises(ValidationError):
            validate_fy_closure(fy)


class TrnInwHedFinancialYearAssignmentTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        st = MstState.objects.create(state_name='Test State FY', gst_code='99')
        cls.cat = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cls.customer = MstCust.objects.create(
            cust_name='Cust FY',
            short_name='CFY',
            address='Addr',
            state=st,
        )
        cls.supplier = MstSupplier.objects.create(
            supl_name='Supl FY',
            short_name='SFY',
            address='Addr',
            state=st,
            pin_code='400001',
        )
        cls.transport = MstTransport.objects.create(transport_name='Trans FY')
        FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )

    def test_save_sets_financial_year_and_working_year(self):
        hed = TrnInwHed(
            inward_dt=date(2026, 1, 10),
            customer=self.customer,
            register_no='R-99001',
            grn_category=self.cat,
            grn_no='RM-99001',
            supplier=self.supplier,
            inv_no='INV-1',
            inv_dt=date(2026, 1, 5),
            transporter=self.transport,
            vehicle_no='MH01AB1234',
        )
        hed.save()
        hed.refresh_from_db()
        self.assertEqual(hed.working_year, '2025-26')
        self.assertEqual(hed.financial_year.fy_start_year, 2025)


class GrnNumberingPerFinancialYearTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        st = MstState.objects.create(state_name='Test State GRN', gst_code='98')
        cls.cat = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cls.customer = MstCust.objects.create(
            cust_name='Cust GRN',
            short_name='CGRN',
            address='Addr',
            state=st,
        )
        cls.supplier = MstSupplier.objects.create(
            supl_name='Supl GRN',
            short_name='SGRN',
            address='Addr',
            state=st,
            pin_code='400001',
        )
        cls.transport = MstTransport.objects.create(transport_name='Trans GRN')
        FinancialYear.objects.create(
            fy_start_year=2024,
            fy_end_year=2025,
            fy_display='2024-25',
            start_date=date(2024, 4, 1),
            end_date=date(2025, 3, 31),
            is_current=False,
            is_open=True,
            is_closed=False,
        )
        FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=False,
            is_open=True,
            is_closed=False,
        )

    def _mk(self, inward_dt, grn_no):
        # Register no. is globally unique (not FY-scoped), so keep it unique across rows.
        reg_n = 99000 + TrnInwHed.objects.count() + 1
        return TrnInwHed.objects.create(
            inward_dt=inward_dt,
            customer=self.customer,
            register_no=f'R-{reg_n}',
            grn_category=self.cat,
            grn_no=grn_no,
            supplier=self.supplier,
            inv_no='INV-1',
            inv_dt=inward_dt,
            transporter=self.transport,
            vehicle_no='MH01AB1234',
        )

    def test_grn_can_repeat_across_fys(self):
        self._mk(date(2025, 3, 31), 'RM-00001')  # FY 2024-25
        self._mk(date(2025, 4, 1), 'RM-00001')   # FY 2025-26
        self.assertEqual(TrnInwHed.objects.filter(grn_no='RM-00001').count(), 2)

    def test_grn_unique_within_same_fy(self):
        self._mk(date(2025, 4, 1), 'RM-00001')
        with self.assertRaises(Exception):
            self._mk(date(2025, 4, 2), 'RM-00001')

    def test_sequential_generation_per_fy(self):
        self._mk(date(2025, 3, 31), 'RM-00001')  # FY 2024-25
        self._mk(date(2025, 3, 31), 'RM-00002')
        self.assertEqual(max_grn_sequence_for_fy('2024-25'), 2)
        self.assertEqual(suggested_grn_no('RM', '2024-25'), 'RM-00003')

        # FY 2025-26 empty → reset to 00001
        self.assertEqual(max_grn_sequence_for_fy('2025-26'), 0)
    def test_inward_transporter_optional(self):
        reg_n = 99000 + TrnInwHed.objects.count() + 1
        hed = TrnInwHed.objects.create(
            inward_dt=date(2025, 4, 1),
            customer=self.customer,
            register_no=f'R-{reg_n}',
            grn_category=self.cat,
            grn_no=f'RM-{reg_n}',
            supplier=self.supplier,
            inv_no='INV-OPTIONAL-TRANS',
            inv_dt=date(2025, 4, 1),
            transporter=None,
            vehicle_no='',
        )
        self.assertIsNone(hed.transporter)
        self.assertIsNone(hed.transporter_id)



class FinancialYearModelConstraintTests(TestCase):
    def test_only_one_current(self):
        FinancialYear.objects.create(
            fy_start_year=2024,
            fy_end_year=2025,
            fy_display='2024-25',
            start_date=date(2024, 4, 1),
            end_date=date(2025, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        dup = FinancialYear(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        with self.assertRaises(ValidationError):
            dup.save()

class InwardProductsDisplayTests(TestCase):
    def test_products_display_property(self):
        hed = TrnInwHed()
        self.assertEqual(hed.products_display, '')


class LogSheetViewAndAjaxTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        from masters.models import (
            MstCustProd,
            MstDepartment,
            MstItemType,
            MstPkgStyle,
            MstProd,
            MstSection,
            MstUom,
        )
        from transactions.constants import GST_TYPE_EXEMPTED
        from transactions.models import (
            LOGSHEET_LAYER_SLOT_SINGLE,
            LOGSHEET_SHIFT_DAY,
            LOGSHEET_SHIFT_NIGHT,
            TrnBatchDtl,
            TrnBatchHed,
            TrnLogSheet,
            TrnSlsOrdDtl1,
            TrnSlsOrdHed,
        )
        from decimal import Decimal

        cls.user = get_user_model().objects.create_superuser('lsadmin', 'ls@example.com', 'adminpass')
        cls.fy = FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        cls.state = MstState.objects.create(state_name='Maharashtra', gst_code='27')
        cls.cat = MstProdCat.objects.create(prod_cat_id='TB', prod_cat_name='Tablet')
        cls.item_type = MstItemType.objects.create(item_type_name='Finished Good', item_category=cls.cat)
        cls.uom = MstUom.objects.create(uom_name='Tablet', short_name='TAB')
        cls.pkg_style = MstPkgStyle.objects.create(
            pkg_style_name='10x10 Blister',
            pkg_style_value=100,
            pkg_type=cls.item_type,
        )
        cls.dept = MstDepartment.objects.create(dept_name='Production')
        cls.section = MstSection.objects.create(section_name='Granulation-I', department=cls.dept)
        cls.customer = MstCust.objects.create(
            cust_name='Aura Laboratories Pvt Ltd',
            short_name='AURA',
            address='123 Test Park',
            state=cls.state,
            pin_code='400001',
        )
        cls.product = MstProd.objects.create(
            prod_name='Paracetamol 500mg',
            generic_name='Paracetamol',
            prod_type=cls.item_type,
            prod_category=cls.cat,
            uom=cls.uom,
            tablet_layer=MstProd.LAYER_SINGLE,
        )
        MstCustProd.objects.create(
            customer=cls.customer,
            product=cls.product,
            adv_license='N',
            batch_abbr='AUR',
        )
        cls.order = TrnSlsOrdHed.objects.create(
            ord_rec_dt=date(2025, 5, 10),
            customer=cls.customer,
            cust_ord_id='ORD-001',
            cust_ord_date=date(2025, 5, 10),
        )
        cls.order_line = TrnSlsOrdDtl1.objects.create(
            order=cls.order,
            product=cls.product,
            hsn_no='300490',
            packing_style=cls.pkg_style,
            order_qty=Decimal('100.00'),
            remaining_qty=Decimal('100.00'),
            ord_qty_nos=Decimal('100000'),
            rate=Decimal('1.50'),
            taxable_amt=Decimal('150.00'),
            gst_type=GST_TYPE_EXEMPTED,
            gst_per=Decimal('0.00'),
            prod_amt=Decimal('150.00'),
            export_type='DOMESTIC',
        )
        cls.batch_hed = TrnBatchHed.objects.create(
            customer=cls.customer,
            order=cls.order,
            order_line=cls.order_line,
            product=cls.product,
            batch_size_l=Decimal('1.00000'),
            batch_size_n=Decimal('100000'),
            batch_abbr='AUR',
            batch_from=1,
            batch_to=1,
        )
        cls.batch_line = TrnBatchDtl.objects.create(
            batch=cls.batch_hed,
            batch_no='AUR001',
            batch_qty_l=Decimal('1.00000'),
            batch_qty_n=Decimal('100000'),
            mfg_dt='MAY-2025',
            exp_dt='APR-2028',
            log_sheet_flg='N',
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_logsheet_list_ajax_returns_customer_short_name_and_delete_url(self):
        from transactions.models import (
            LOGSHEET_LAYER_SLOT_SINGLE,
            LOGSHEET_SHIFT_DAY,
            TrnLogSheet,
        )
        logsheet = TrnLogSheet.objects.create(
            section=self.section,
            gran_dt=date(2025, 5, 12),
            customer=self.customer,
            shift_id=LOGSHEET_SHIFT_DAY,
            product=self.product,
            batch_line=self.batch_line,
            layer_slot=LOGSHEET_LAYER_SLOT_SINGLE,
            dpr_flg='N',
            rm_disp_flg='N',
        )
        self.batch_line.log_sheet_flg = 'Y'
        self.batch_line.save(update_fields=['log_sheet_flg'])

        from django.urls import reverse
        url = reverse('transactions:logsheet_list_ajax')
        resp = self.client.get(url, {'start': '2025-05-01', 'end': '2025-05-31'})
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('rows', data)
        self.assertEqual(len(data['rows']), 1)
        row = data['rows'][0]
        # Verify customer short name is returned
        self.assertEqual(row['customer'], 'AURA')
        # Verify delete_url is returned
        expected_delete_url = reverse('transactions:log_sheet_delete', args=[logsheet.pk])
        self.assertEqual(row['delete_url'], expected_delete_url)

    def test_logsheet_view_get_with_edit_pk(self):
        from transactions.models import (
            LOGSHEET_LAYER_SLOT_SINGLE,
            LOGSHEET_SHIFT_DAY,
            TrnLogSheet,
        )
        logsheet = TrnLogSheet.objects.create(
            section=self.section,
            gran_dt=date(2025, 5, 12),
            customer=self.customer,
            shift_id=LOGSHEET_SHIFT_DAY,
            product=self.product,
            batch_line=self.batch_line,
            layer_slot=LOGSHEET_LAYER_SLOT_SINGLE,
            dpr_flg='N',
            rm_disp_flg='N',
        )
        from django.urls import reverse
        url = reverse('transactions:log_sheet')
        resp = self.client.get(url, {'edit_pk': logsheet.pk})
        self.assertEqual(resp.status_code, 200)
        self.assertIn('edit_instance', resp.context)
        self.assertEqual(resp.context['edit_instance'].pk, logsheet.pk)
        payload = resp.context['edit_payload']
        self.assertIsNotNone(payload)
        self.assertEqual(payload['customer_id'], self.customer.pk)
        self.assertEqual(payload['product_id'], self.product.pk)
        self.assertEqual(payload['batch_dtl_id'], self.batch_line.pk)
        self.assertEqual(payload['batch_no'], 'AUR001')

    def test_logsheet_view_post_edit_updates_record(self):
        from transactions.models import (
            LOGSHEET_LAYER_SLOT_SINGLE,
            LOGSHEET_SHIFT_DAY,
            LOGSHEET_SHIFT_NIGHT,
            TrnLogSheet,
        )
        logsheet = TrnLogSheet.objects.create(
            section=self.section,
            gran_dt=date(2025, 5, 12),
            customer=self.customer,
            shift_id=LOGSHEET_SHIFT_DAY,
            product=self.product,
            batch_line=self.batch_line,
            layer_slot=LOGSHEET_LAYER_SLOT_SINGLE,
            dpr_flg='N',
            rm_disp_flg='N',
        )
        self.batch_line.log_sheet_flg = 'Y'
        self.batch_line.save(update_fields=['log_sheet_flg'])

        from django.urls import reverse
        url = reverse('transactions:log_sheet') + f'?edit_pk={logsheet.pk}'
        data = {
            'edit_pk': logsheet.pk,
            'gran_dt': '2025-05-13',
            'section': self.section.pk,
            'shift': LOGSHEET_SHIFT_NIGHT,
            'customer': self.customer.pk,
            'product': self.product.pk,
            'batch_dtl_id': self.batch_line.pk,
            'mfg_dt': 'MAY-2025',
            'exp_dt': 'APR-2028',
            'layer_slot': LOGSHEET_LAYER_SLOT_SINGLE,
        }
        resp = self.client.post(url, data)
        self.assertEqual(resp.status_code, 302)
        logsheet.refresh_from_db()
        self.assertEqual(logsheet.shift_id, LOGSHEET_SHIFT_NIGHT)
        self.assertEqual(logsheet.gran_dt, date(2025, 5, 13))
        self.batch_line.refresh_from_db()
        self.assertEqual(self.batch_line.log_sheet_flg, 'Y')

    def test_logsheet_delete_resets_batch_flag(self):
        from transactions.models import (
            LOGSHEET_LAYER_SLOT_SINGLE,
            LOGSHEET_SHIFT_DAY,
            TrnLogSheet,
        )
        logsheet = TrnLogSheet.objects.create(
            section=self.section,
            gran_dt=date(2025, 5, 12),
            customer=self.customer,
            shift_id=LOGSHEET_SHIFT_DAY,
            product=self.product,
            batch_line=self.batch_line,
            layer_slot=LOGSHEET_LAYER_SLOT_SINGLE,
            dpr_flg='N',
            rm_disp_flg='N',
        )
        self.batch_line.log_sheet_flg = 'Y'
        self.batch_line.save(update_fields=['log_sheet_flg'])

        from django.urls import reverse
        delete_url = reverse('transactions:log_sheet_delete', args=[logsheet.pk])
        resp = self.client.post(delete_url)
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(TrnLogSheet.objects.filter(pk=logsheet.pk).exists())
        self.batch_line.refresh_from_db()
        self.assertEqual(self.batch_line.log_sheet_flg, 'N')


class InwardAndSalesOrderCustomerShortNameTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth import get_user_model
        from masters.models import (
            FinancialYear,
            MstCust,
            MstProdCat,
            MstState,
            MstSupplier,
        )
        from transactions.models import TrnInwHed, TrnSlsOrdHed

        cls.user = get_user_model().objects.create_superuser('test_user', 'u@example.com', 'pass123')
        cls.fy = FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        cls.state = MstState.objects.create(state_name='Maharashtra ShortName', gst_code='27')
        cls.customer = MstCust.objects.create(
            cust_name='Aura Pharmaceuticals Pvt Ltd',
            short_name='AURA',
            address='Industrial Estate',
            state=cls.state,
            pin_code='400001',
        )
        cls.supplier = MstSupplier.objects.create(
            supl_name='Sigma Chemicals',
            short_name='SIGMA',
            address='Chemical Zone',
            state=cls.state,
            pin_code='400002',
        )
        cls.cat = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')

        cls.inward = TrnInwHed.objects.create(
            inward_dt=date(2025, 5, 10),
            customer=cls.customer,
            register_no='R-88001',
            grn_category=cls.cat,
            grn_no='RM-88001',
            supplier=cls.supplier,
            inv_no='INV-88001',
            inv_dt=date(2025, 5, 9),
            financial_year=cls.fy,
            working_year='2025-26',
        )

        cls.sales_order = TrnSlsOrdHed.objects.create(
            ord_rec_dt=date(2025, 5, 10),
            customer=cls.customer,
            cust_ord_id='SO-88001',
            cust_ord_date=date(2025, 5, 9),
            financial_year=cls.fy,
            working_year='2025-26',
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_inward_table_displays_customer_short_name(self):
        from django.urls import reverse
        resp = self.client.get(reverse('transactions:inward') + '?show_all=1')
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')
        # Check that the customer column in the inward table displays short_name with tooltip
        expected_cell = f'<td title="{self.customer.cust_name}">{self.customer.short_name}</td>'
        self.assertIn(expected_cell, content)

    def test_sales_order_table_displays_customer_short_name(self):
        from django.urls import reverse
        resp = self.client.get(reverse('transactions:sales_order') + '?show_all=1')
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')
        # Check that the customer column in the sales order table displays short_name with tooltip
        expected_cell = f'<td title="{self.customer.cust_name}">{self.customer.short_name}</td>'
        self.assertIn(expected_cell, content)


class DispensingAndSalesInvoiceCustomerShortNameTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from decimal import Decimal
        from django.contrib.auth import get_user_model
        from masters.models import (
            FinancialYear,
            MstBomRmHed,
            MstCust,
            MstCustProd,
            MstDepartment,
            MstItemType,
            MstMachine,
            MstPkgStyle,
            MstProd,
            MstProdCat,
            MstSection,
            MstState,
            MstTransport,
            MstUom,
        )
        from transactions.constants import GST_TYPE_EXEMPTED
        from transactions.models import (
            LOGSHEET_LAYER_SLOT_SINGLE,
            LOGSHEET_SHIFT_DAY,
            TrnBatchDtl,
            TrnBatchHed,
            TrnLogSheet,
            TrnlssHed,
            TrnSlsHed,
            TrnSlsOrdDtl1,
            TrnSlsOrdHed,
        )

        cls.user = get_user_model().objects.create_superuser('disp_si_admin', 'admin@example.com', 'adminpass')
        cls.fy = FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        cls.state = MstState.objects.create(state_name='Maharashtra Test', gst_code='27')
        cls.customer_with_short = MstCust.objects.create(
            cust_name='Aura Pharmaceuticals Pvt Ltd',
            short_name='AURA',
            address='123 Test Park',
            state=cls.state,
            pin_code='400001',
        )
        cls.customer_without_short = MstCust.objects.create(
            cust_name='Lyphochem Pharmaceutical',
            short_name='',
            address='456 Test Street',
            state=cls.state,
            pin_code='400002',
        )
        cls.transport = MstTransport.objects.create(transport_name='Test Express')
        cls.cat = MstProdCat.objects.create(prod_cat_id='TB', prod_cat_name='Tablet')
        cls.item_type = MstItemType.objects.create(item_type_name='Finished Good', item_category=cls.cat)
        cls.uom = MstUom.objects.create(uom_name='Tablet', short_name='TAB')
        cls.product = MstProd.objects.create(
            prod_name='Paracetamol 500mg',
            generic_name='Paracetamol',
            prod_type=cls.item_type,
            prod_category=cls.cat,
            uom=cls.uom,
            tablet_layer=MstProd.LAYER_SINGLE,
        )
        cls.dept = MstDepartment.objects.create(dept_name='Production')
        cls.section = MstSection.objects.create(section_name='Granulation-I', department=cls.dept)
        cls.machine = MstMachine.objects.create(machine_name='Machine 01', section=cls.section)
        cls.pkg_style = MstPkgStyle.objects.create(
            pkg_style_name='10x10 Blister',
            pkg_style_value=100,
            pkg_type=cls.item_type,
        )
        MstCustProd.objects.create(
            customer=cls.customer_with_short,
            product=cls.product,
            adv_license='N',
            batch_abbr='AUR',
        )
        cls.order = TrnSlsOrdHed.objects.create(
            ord_rec_dt=date(2025, 5, 10),
            customer=cls.customer_with_short,
            cust_ord_id='ORD-001',
            cust_ord_date=date(2025, 5, 10),
        )
        cls.order_line = TrnSlsOrdDtl1.objects.create(
            order=cls.order,
            product=cls.product,
            hsn_no='300490',
            packing_style=cls.pkg_style,
            order_qty=Decimal('100.00'),
            remaining_qty=Decimal('100.00'),
            ord_qty_nos=Decimal('100000'),
            rate=Decimal('1.50'),
            taxable_amt=Decimal('150.00'),
            gst_type=GST_TYPE_EXEMPTED,
            gst_per=Decimal('0.00'),
            prod_amt=Decimal('150.00'),
            export_type='DOMESTIC',
        )
        cls.batch_hed = TrnBatchHed.objects.create(
            customer=cls.customer_with_short,
            order=cls.order,
            order_line=cls.order_line,
            product=cls.product,
            batch_size_l=Decimal('1.00000'),
            batch_size_n=Decimal('100000'),
            batch_abbr='AUR',
            batch_from=1,
            batch_to=1,
        )
        cls.batch_line = TrnBatchDtl.objects.create(
            batch=cls.batch_hed,
            batch_no='AUR001',
            batch_qty_l=Decimal('1.00000'),
            batch_qty_n=Decimal('100000'),
            mfg_dt='MAY-2025',
            exp_dt='APR-2028',
            log_sheet_flg='Y',
        )
        cls.logsheet = TrnLogSheet.objects.create(
            section=cls.section,
            gran_dt=date(2025, 5, 12),
            customer=cls.customer_with_short,
            shift_id=LOGSHEET_SHIFT_DAY,
            product=cls.product,
            batch_line=cls.batch_line,
            layer_slot=LOGSHEET_LAYER_SLOT_SINGLE,
            dpr_flg='N',
            rm_disp_flg='N',
        )
        cls.bom_spec = MstBomRmHed.objects.create(
            spec_name='Paracetamol Spec',
            machine=cls.machine,
            customer=cls.customer_with_short,
            product=cls.product,
            no_of_lots=Decimal('1'),
            batch_size=Decimal('1.00'),
            batch_nos=100000,
        )
        cls.dispensing = TrnlssHed.objects.create(
            dispensing_dt=date(2025, 5, 12),
            customer=cls.customer_with_short,
            product=cls.product,
            batch_line=cls.logsheet,
            specification=cls.bom_spec,
            machine=cls.machine,
            lot_no=1,
            dispensed_by='Dispenser A',
            worker_name='Worker A',
        )
        cls.invoice_short = TrnSlsHed.objects.create(
            invoice_no='SI-00001',
            invoice_dt=date(2025, 5, 10),
            financial_year=cls.fy,
            working_year='2025-26',
            customer=cls.customer_with_short,
            transporter=cls.transport,
            delivery_add='123 Test Park',
            taxable_val=Decimal('1000.00'),
            total_amt=Decimal('1180.00'),
        )
        cls.invoice_no_short = TrnSlsHed.objects.create(
            invoice_no='SI-00002',
            invoice_dt=date(2025, 5, 11),
            financial_year=cls.fy,
            working_year='2025-26',
            customer=cls.customer_without_short,
            transporter=cls.transport,
            delivery_add='456 Test Street',
            taxable_val=Decimal('2000.00'),
            total_amt=Decimal('2360.00'),
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_sales_invoice_table_displays_customer_short_name(self):
        from django.urls import reverse
        resp = self.client.get(reverse('transactions:sales_invoice'))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')
        # Check that invoice with short_name shows short_name and full name tooltip
        expected_cell_short = f'<td title="{self.customer_with_short.cust_name}">{self.customer_with_short.short_name}</td>'
        self.assertIn(expected_cell_short, content)
        # Check that invoice without short_name falls back to cust_name
        expected_cell_fallback = f'<td title="{self.customer_without_short.cust_name}">{self.customer_without_short.cust_name}</td>'
        self.assertIn(expected_cell_fallback, content)

    def test_rm_dispensing_list_ajax_returns_customer_short_name(self):
        from django.urls import reverse
        resp = self.client.get(reverse('transactions:rm_dispensing_list_ajax'))
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('rows', data)
        self.assertTrue(len(data['rows']) >= 1)
        # Find dispensing row
        match = next((r for r in data['rows'] if r['dispensing_id'] == self.dispensing.pk), None)
        self.assertIsNotNone(match)
        self.assertEqual(match['customer'], 'AURA')
        self.assertEqual(match['customer_name'], 'Aura Pharmaceuticals Pvt Ltd')


class BatchAllocationBatchStartNoTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from decimal import Decimal
        from django.contrib.auth import get_user_model
        from masters.models import (
            FinancialYear,
            MstCust,
            MstCustProd,
            MstItemType,
            MstPkgStyle,
            MstProd,
            MstProdCat,
            MstState,
            MstUom,
        )
        from transactions.constants import GST_TYPE_EXEMPTED
        from transactions.models import TrnSlsOrdDtl1, TrnSlsOrdHed

        cls.user = get_user_model().objects.create_superuser('ba_admin', 'ba@example.com', 'pass123')
        cls.fy = FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        cls.state = MstState.objects.create(state_name='Maharashtra State BA', gst_code='27')
        cls.customer = MstCust.objects.create(
            cust_name='Aura Labs BA',
            short_name='AB',
            address='Addr',
            state=cls.state,
            pin_code='400001',
        )
        cls.cat = MstProdCat.objects.create(prod_cat_id='TB', prod_cat_name='Tablet BA')
        cls.item_type = MstItemType.objects.create(item_type_name='Finished Good BA', item_category=cls.cat)
        cls.uom = MstUom.objects.create(uom_name='Tablet BA', short_name='TAB')
        cls.product = MstProd.objects.create(
            prod_name='Paracetamol BA',
            generic_name='Paracetamol',
            prod_type=cls.item_type,
            prod_category=cls.cat,
            uom=cls.uom,
            tablet_layer=MstProd.LAYER_SINGLE,
        )
        cls.pkg_style = MstPkgStyle.objects.create(
            pkg_style_name='10x10 Blister BA',
            pkg_style_value=100,
            pkg_type=cls.item_type,
        )
        MstCustProd.objects.create(
            customer=cls.customer,
            product=cls.product,
            adv_license='N',
            batch_abbr='ABR',
        )
        cls.order = TrnSlsOrdHed.objects.create(
            ord_rec_dt=date(2025, 5, 10),
            customer=cls.customer,
            cust_ord_id='ORD-BA-01',
            cust_ord_date=date(2025, 5, 10),
        )
        cls.order_line = TrnSlsOrdDtl1.objects.create(
            order=cls.order,
            product=cls.product,
            hsn_no='300490',
            packing_style=cls.pkg_style,
            order_qty=Decimal('1.00'),
            remaining_qty=Decimal('1.00'),
            ord_qty_nos=Decimal('1000'),
            rate=Decimal('2.00'),
            taxable_amt=Decimal('2000.00'),
            gst_type=GST_TYPE_EXEMPTED,
            gst_per=Decimal('0.00'),
            prod_amt=Decimal('2000.00'),
            export_type='DOMESTIC',
        )

    def setUp(self):
        self.client.force_login(self.user)

    def test_batch_allocation_page_renders_batch_start_no_field(self):
        from django.urls import reverse
        resp = self.client.get(reverse('transactions:batch_allocation'))
        self.assertEqual(resp.status_code, 200)
        content = resp.content.decode('utf-8')
        self.assertIn('Batch No. Starts', content)
        self.assertIn('id="baBatchStartNo"', content)

    def test_batch_allocation_form_with_custom_start_no(self):
        from transactions.forms import BatchAllocationForm
        from transactions.models import TrnBatchHed, TrnBatchDtl
        form_data = {
            'customer': self.customer.pk,
            'order_id': self.order.pk,
            'order_line_id': self.order_line.pk,
            'batch_start_no': 55,
            'batch_size_l': '1.00',
            'mfg_dt': '2025-05',
            'exp_dt': '2028-04',
        }
        form = BatchAllocationForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        hed = TrnBatchHed.objects.filter(customer=self.customer, order=self.order).first()
        self.assertIsNotNone(hed)
        self.assertEqual(hed.batch_from, 55)
        dtl = TrnBatchDtl.objects.filter(batch=hed).first()
        self.assertIsNotNone(dtl)
        self.assertEqual(dtl.batch_no, 'ABR55')

    def test_batch_allocation_form_without_start_no_uses_auto_sequence(self):
        from decimal import Decimal
        from transactions.constants import GST_TYPE_EXEMPTED
        from transactions.forms import BatchAllocationForm
        from transactions.models import TrnBatchHed, TrnSlsOrdDtl1, TrnSlsOrdHed
        order2 = TrnSlsOrdHed.objects.create(
            ord_rec_dt=date(2025, 5, 11),
            customer=self.customer,
            cust_ord_id='ORD-BA-02',
            cust_ord_date=date(2025, 5, 11),
        )
        order_line2 = TrnSlsOrdDtl1.objects.create(
            order=order2,
            product=self.product,
            hsn_no='300490',
            packing_style=self.pkg_style,
            order_qty=Decimal('1.00'),
            remaining_qty=Decimal('1.00'),
            ord_qty_nos=Decimal('1000'),
            rate=Decimal('2.00'),
            taxable_amt=Decimal('2000.00'),
            gst_type=GST_TYPE_EXEMPTED,
            gst_per=Decimal('0.00'),
            prod_amt=Decimal('2000.00'),
            export_type='DOMESTIC',
        )
        form_data = {
            'customer': self.customer.pk,
            'order_id': order2.pk,
            'order_line_id': order_line2.pk,
            'batch_start_no': '',
            'batch_size_l': '1.00',
            'mfg_dt': '2025-05',
            'exp_dt': '2028-04',
        }
        form = BatchAllocationForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)
        form.save()
        hed2 = TrnBatchHed.objects.filter(customer=self.customer, order=order2).first()
        self.assertIsNotNone(hed2)
        self.assertTrue(hed2.batch_from >= 1)

    def test_batch_allocation_products_ajax_unique_lines(self):
        from django.urls import reverse
        resp = self.client.get(
            reverse('transactions:batch_allocation_products_ajax'),
            {'cust_id': self.customer.pk, 'order_id': self.order.pk},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertIn('lines', data)
        line_ids = [ln['dtl1_id'] for ln in data['lines']]
        self.assertEqual(len(line_ids), len(set(line_ids)))
        self.assertIn(self.order_line.pk, line_ids)


class InwardSameItemAndBrandNameTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        import json
        from decimal import Decimal
        from masters.models import FinancialYear, MstCust, MstItem, MstItemType, MstProdCat, MstState, MstSupplier, MstTransport, MstUom

        cls.fy = FinancialYear.objects.create(
            fy_start_year=2025,
            fy_end_year=2026,
            fy_display='2025-26',
            start_date=date(2025, 4, 1),
            end_date=date(2026, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        cls.state = MstState.objects.create(state_name='Maharashtra', gst_code='27')
        cls.cust = MstCust.objects.create(
            cust_name='Test Pharma Corp',
            short_name='TPC',
            state=cls.state,
            gst_no='27AAAAA0000A1Z5',
        )
        cls.supplier = MstSupplier.objects.create(
            supl_name='Test Supplier',
            state=cls.state,
            gst_no='27BBBBB0000B1Z6',
        )
        cls.cat = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cls.uom = MstUom.objects.create(uom_name='Kilogram', short_name='KG')
        cls.item_type = MstItemType.objects.create(item_category=cls.cat, item_type_name='Raw Material Type')
        cls.item = MstItem.objects.create(
            item_name='Paracetamol Powder',
            item_category=cls.cat,
            item_type=cls.item_type,
            uom=cls.uom,
            maintain_batch='Y',
            mfg_date='N',
            exp_date='N',
        )
        cls.item2 = MstItem.objects.create(
            item_name='Ibuprofen Powder',
            item_category=cls.cat,
            item_type=cls.item_type,
            uom=cls.uom,
            maintain_batch='Y',
            mfg_date='N',
            exp_date='N',
        )

    def test_allow_same_item_multiple_times_unbatched(self):
        import json
        from transactions.forms.inward import InwardForm
        from transactions.models import TrnInwHed, TrnInwDtl1

        form_data = {
            'inward_dt': '2025-05-10',
            'register_no': 'R-88001',
            'grn_category': self.cat.pk,
            'grn_no': 'RM-88001',
            'customer': self.cust.pk,
            'supplier': self.supplier.pk,
            'inv_no': 'INV-SAME-01',
            'inv_dt': '2025-05-10',
            'lines_json': json.dumps([
                {
                    'item_id': self.item.pk,
                    'pkg_style': 'Drum 25kg',
                    'qty': '50.000',
                    'rate': '350.00',
                    'use_batches': False,
                    'batches': [],
                },
                {
                    'item_id': self.item.pk,
                    'pkg_style': 'Bag 50kg',
                    'qty': '100.000',
                    'rate': '340.00',
                    'use_batches': False,
                    'batches': [],
                },
            ]),
        }
        form = InwardForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)
        hed = form.save()
        self.assertIsNotNone(hed)
        lines = list(TrnInwDtl1.objects.filter(inward=hed).order_by('dtl1_id'))
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].item_id, self.item.pk)
        self.assertEqual(lines[1].item_id, self.item.pk)
        self.assertEqual(lines[0].quantity, Decimal('50.000'))
        self.assertEqual(lines[1].quantity, Decimal('100.000'))

    def test_allow_same_item_with_batches_and_optional_brand_name(self):
        import json
        from transactions.forms.inward import InwardForm
        from transactions.models import TrnInwHed, TrnInwDtl1, TrnInwDtl2

        form_data = {
            'inward_dt': '2025-05-12',
            'register_no': 'R-88002',
            'grn_category': self.cat.pk,
            'grn_no': 'RM-88002',
            'customer': self.cust.pk,
            'supplier': self.supplier.pk,
            'inv_no': 'INV-SAME-02',
            'inv_dt': '2025-05-12',
            'lines_json': json.dumps([
                {
                    'item_id': self.item.pk,
                    'pkg_style': 'Drum',
                    'qty': '50.000',
                    'rate': '350.00',
                    'use_batches': True,
                    'batches': [
                        {
                            'batch_no': 'BATCH-A1',
                            'arn_no': 'ARN-01',
                            'brand_name': 'Brand Alpha',
                            'pack_style': '25kg Drum',
                            'batch_qty': '50.000',
                        }
                    ],
                },
                {
                    'item_id': self.item.pk,
                    'pkg_style': 'Bag',
                    'qty': '40.000',
                    'rate': '345.00',
                    'use_batches': True,
                    'batches': [
                        {
                            'batch_no': 'BATCH-B1',
                            'arn_no': '',
                            'brand_name': '',  # Optional — empty should succeed without error
                            'pack_style': '40kg Bag',
                            'batch_qty': '40.000',
                        }
                    ],
                },
            ]),
        }
        form = InwardForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)
        hed = form.save()
        self.assertIsNotNone(hed)

        # Check detail lines
        lines = list(TrnInwDtl1.objects.filter(inward=hed).order_by('dtl1_id'))
        self.assertEqual(len(lines), 2)

        batches = list(TrnInwDtl2.objects.filter(inward=hed).order_by('dtl2_id'))
        self.assertEqual(len(batches), 2)

        # Check line 1 batch
        self.assertEqual(batches[0].inward_dtl1_id, lines[0].pk)
        self.assertEqual(batches[0].batch_no, 'BATCH-A1')
        self.assertEqual(batches[0].brand_name, 'Brand Alpha')
        self.assertEqual(batches[0].batch_qty, Decimal('50.000'))

        # Check line 2 batch
        self.assertEqual(batches[1].inward_dtl1_id, lines[1].pk)
        self.assertEqual(batches[1].batch_no, 'BATCH-B1')
        self.assertEqual(batches[1].brand_name, '')
        self.assertEqual(batches[1].batch_qty, Decimal('40.000'))

        # Test editing: get_initial separates batches per line cleanly
        edit_form = InwardForm(instance=hed)
        initial = edit_form.get_initial()
        parsed_lines = json.loads(initial['lines_json'])
        self.assertEqual(len(parsed_lines), 2)
        self.assertEqual(len(parsed_lines[0]['batches']), 1)
        self.assertEqual(parsed_lines[0]['batches'][0]['batch_no'], 'BATCH-A1')
        self.assertEqual(parsed_lines[0]['batches'][0]['brand_name'], 'Brand Alpha')

        self.assertEqual(len(parsed_lines[1]['batches']), 1)
        self.assertEqual(parsed_lines[1]['batches'][0]['batch_no'], 'BATCH-B1')
        self.assertEqual(parsed_lines[1]['batches'][0]['brand_name'], '')

    def test_same_item_same_packing_style_raises_validation_error(self):
        import json
        from transactions.forms.inward import InwardForm

        form_data = {
            'inward_dt': '2025-05-15',
            'register_no': 'R-88003',
            'grn_category': self.cat.pk,
            'grn_no': 'RM-88003',
            'customer': self.cust.pk,
            'supplier': self.supplier.pk,
            'inv_no': 'INV-SAME-03',
            'inv_dt': '2025-05-15',
            'lines_json': json.dumps([
                {
                    'item_id': self.item.pk,
                    'pkg_style': 'Drum 25kg',
                    'qty': '50.000',
                    'rate': '350.00',
                    'use_batches': False,
                    'batches': [],
                },
                {
                    'item_id': self.item.pk,
                    'pkg_style': 'drum 25kg',  # Case-insensitive duplicate
                    'qty': '25.000',
                    'rate': '350.00',
                    'use_batches': False,
                    'batches': [],
                },
            ]),
        }
        form = InwardForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn('lines_json', form.errors)
        self.assertTrue(
            any('The same item cannot have the same packing style' in err for err in form.errors['lines_json'])
        )

    def test_same_item_same_empty_packing_style_raises_validation_error(self):
        import json
        from transactions.forms.inward import InwardForm

        form_data = {
            'inward_dt': '2025-05-16',
            'register_no': 'R-88004',
            'grn_category': self.cat.pk,
            'grn_no': 'RM-88004',
            'customer': self.cust.pk,
            'supplier': self.supplier.pk,
            'inv_no': 'INV-SAME-04',
            'inv_dt': '2025-05-16',
            'lines_json': json.dumps([
                {
                    'item_id': self.item.pk,
                    'pkg_style': '',
                    'qty': '50.000',
                    'rate': '350.00',
                    'use_batches': False,
                    'batches': [],
                },
            ]),
        }
        form = InwardForm(data=form_data)
        self.assertFalse(form.is_valid())
        self.assertIn('lines_json', form.errors)
        self.assertTrue(
            any('packing style is required' in err for err in form.errors['lines_json'])
        )

    def test_different_items_same_packing_style_is_allowed(self):
        import json
        from transactions.forms.inward import InwardForm
        from transactions.models import TrnInwDtl1

        form_data = {
            'inward_dt': '2025-05-17',
            'register_no': 'R-88005',
            'grn_category': self.cat.pk,
            'grn_no': 'RM-88005',
            'customer': self.cust.pk,
            'supplier': self.supplier.pk,
            'inv_no': 'INV-DIFF-05',
            'inv_dt': '2025-05-17',
            'lines_json': json.dumps([
                {
                    'item_id': self.item.pk,
                    'pkg_style': 'Drum 25kg',
                    'qty': '50.000',
                    'rate': '350.00',
                    'use_batches': False,
                    'batches': [],
                },
                {
                    'item_id': self.item2.pk,
                    'pkg_style': 'Drum 25kg',  # Different item with same packing style is allowed!
                    'qty': '100.000',
                    'rate': '500.00',
                    'use_batches': False,
                    'batches': [],
                },
            ]),
        }
        form = InwardForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)
        hed = form.save()
        self.assertIsNotNone(hed)
        lines = list(TrnInwDtl1.objects.filter(inward=hed).order_by('dtl1_id'))
        self.assertEqual(len(lines), 2)
        self.assertEqual(lines[0].item_id, self.item.pk)
        self.assertEqual(lines[1].item_id, self.item2.pk)
        self.assertEqual(lines[0].pkg_style, 'Drum 25kg')
        self.assertEqual(lines[1].pkg_style, 'Drum 25kg')

    def test_model_clean_same_item_same_packing_style(self):
        from django.core.exceptions import ValidationError
        from transactions.models import TrnInwHed, TrnInwDtl1

        hed = TrnInwHed.objects.create(
            inward_dt=date(2025, 5, 18),
            register_no='R-88006',
            grn_category=self.cat,
            grn_no='RM-88006',
            customer=self.cust,
            supplier=self.supplier,
            inv_no='INV-TEST-06',
            inv_dt=date(2025, 5, 18),
        )
        line1 = TrnInwDtl1.objects.create(
            inward=hed,
            item=self.item,
            pkg_style='Box 20kg',
            quantity=Decimal('10.000'),
            uom=self.uom,
            rate=Decimal('100.00'),
        )
        line2 = TrnInwDtl1(
            inward=hed,
            item=self.item,
            pkg_style='box 20kg',  # Same item + same packing style
            quantity=Decimal('5.000'),
            uom=self.uom,
            rate=Decimal('100.00'),
        )
        with self.assertRaises(ValidationError) as ctx:
            line2.clean()
        self.assertIn('pkg_style', ctx.exception.message_dict)


class SalesOrderGstCalculationTests(TestCase):
    """Ensure Sales Order GST is computed on Taxable value, not on Product amount."""

    def setUp(self):
        from masters.models import FinancialYear, MstCust, MstProd, MstProdCat, MstState, MstItemType, MstUom, MstPkgStyle
        from transactions.forms.sales_order import SalesOrderForm, _line_gst_amounts
        import json

        self.fy = FinancialYear.objects.create(
            fy_start_year=2026,
            fy_end_year=2027,
            fy_display='2026-27',
            start_date=date(2026, 4, 1),
            end_date=date(2027, 3, 31),
            is_current=True,
            is_open=True,
        )
        self.state = MstState.objects.create(state_name='Maharashtra', gst_code='27')
        self.cust = MstCust.objects.create(cust_id=1, cust_name='Test Cust', short_name='TC', state=self.state)
        self.cat = MstProdCat.objects.create(prod_cat_id='TB', prod_cat_name='Tablets')
        self.item_type = MstItemType.objects.create(item_category=self.cat, item_type_name='Tablets')
        self.uom = MstUom.objects.create(uom_name='Nos', short_name='nos')
        self.prod = MstProd.objects.create(
            prod_name='Aceclofenac Tablet 100mg',
            prod_category=self.cat,
            prod_type=self.item_type,
            uom=self.uom,
            hsn_code='30049066',
        )
        self.pkg = MstPkgStyle.objects.create(
            pkg_type=self.item_type,
            pkg_style_name='10X10',
            pkg_style_value=Decimal('100'),
        )

    def test_line_gst_amounts_calculated_on_taxable(self):
        """_line_gst_amounts computes tax as taxable * gst_per / 100."""
        from transactions.forms.sales_order import _line_gst_amounts
        from transactions.constants import GST_TYPE_CGST_SGST

        taxable = Decimal('1000.00')
        gst_per = Decimal('1.00')
        cgst, sgst, igst = _line_gst_amounts(taxable, gst_per, GST_TYPE_CGST_SGST)
        self.assertEqual(cgst, Decimal('5.00'))
        self.assertEqual(sgst, Decimal('5.00'))
        self.assertEqual(igst, Decimal('0.00'))

    def test_sales_order_form_calculates_gst_on_taxable_value(self):
        """SalesOrderForm must calculate line GST on taxable_amt, not prod_amt."""
        import json
        from transactions.forms.sales_order import SalesOrderForm
        from transactions.constants import GST_TYPE_CGST_SGST

        lines_payload = [
            {
                'prod_id': str(self.prod.pk),
                'pkg_style_id': str(self.pkg.pk),
                'order_qty': '1.00',  # 1 Lakh = 100,000 nos
                'rate': '1.00',
                'gst_type': GST_TYPE_CGST_SGST,
                'gst_per': '1.00',
                'export_type': 'Ex',
                'dispatches': [
                    {'disp_sche_dt': '2026-10-24', 'disp_qty': '1.00', 'remarks': ''}
                ],
            }
        ]

        form_data = {
            'ord_rec_dt': '2026-10-01',
            'customer': str(self.cust.pk),
            'cust_ord_id': 'SO-GST-TEST-01',
            'cust_ord_date': '2026-10-01',
            'delivery_add': 'Warehouse 1',
            'pkg_fwd_amt': '0.00',
            'frieght_amt': '0.00',
            'oth_charges': '0.00',
            'round_off': '0.00',
            'lines_json': json.dumps(lines_payload),
        }

        form = SalesOrderForm(data=form_data)
        self.assertTrue(form.is_valid(), form.errors)
        order = form.save()

        # Check header totals
        self.assertEqual(order.taxable_val, Decimal('1000.00'))
        self.assertEqual(order.cgst_amt, Decimal('5.00'))
        self.assertEqual(order.sgst_amt, Decimal('5.00'))
        self.assertEqual(order.igst_amt, Decimal('0.00'))
        # Total = 1000.00 (taxable) + 5.00 + 5.00 = 1010.00
        self.assertEqual(order.total_amt, Decimal('1010.00'))

        # Check line details
        line = order.lines.first()
        self.assertEqual(line.ord_qty_nos, Decimal('100000'))
        self.assertEqual(line.prod_amt, Decimal('100000.00'))
        self.assertEqual(line.taxable_amt, Decimal('1000.00'))
        self.assertEqual(line.cgst_amt, Decimal('5.00'))
        self.assertEqual(line.sgst_amt, Decimal('5.00'))


class InwardFormValidationAndStepNavigationTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        import json
        from django.contrib.auth import get_user_model
        from masters.models import (
            FinancialYear,
            MstCust,
            MstItem,
            MstItemType,
            MstProdCat,
            MstState,
            MstSupplier,
            MstTransport,
            MstUom,
        )

        cls.user = get_user_model().objects.create_superuser('inw_admin', 'inw@example.com', 'adminpass')
        cls.fy = FinancialYear.objects.create(
            fy_start_year=2026,
            fy_end_year=2027,
            fy_display='2026-27',
            start_date=date(2026, 4, 1),
            end_date=date(2027, 3, 31),
            is_current=True,
            is_open=True,
            is_closed=False,
        )
        cls.state = MstState.objects.create(state_name='Maharashtra', gst_code='27')
        cls.cat_rm = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cls.item_type = MstItemType.objects.create(item_type_name='Raw Material Type', item_category=cls.cat_rm)
        cls.uom_kg = MstUom.objects.create(uom_name='Kilogram', short_name='KG')
        cls.cust = MstCust.objects.create(
            cust_name='Inward Test Cust',
            short_name='ITC',
            address='123 Test Street',
            state=cls.state,
            pin_code='400001',
        )
        cls.supl = MstSupplier.objects.create(
            supl_name='Inward Test Supplier',
            short_name='ITS',
            address='456 Supplier Road',
            state=cls.state,
            pin_code='400001',
        )
        cls.trans = MstTransport.objects.create(transport_name='Test Cargo')
        cls.item = MstItem.objects.create(
            item_name='Paracetamol Active IP',
            item_category=cls.cat_rm,
            item_type=cls.item_type,
            uom=cls.uom_kg,
            mfg_date='Y',
            exp_date='Y',
        )

    def setUp(self):
        self.client.force_login(self.user)

    def _valid_header_data(self):
        return {
            'inward_dt': '2026-10-15',
            'register_no': 'R-00101',
            'grn_category': str(self.cat_rm.pk),
            'grn_no': 'RM-00101',
            'customer': str(self.cust.pk),
            'supplier': str(self.supl.pk),
            'inv_no': 'INV-999',
            'inv_dt': '2026-10-15',
            'transporter': str(self.trans.pk),
            'vehicle_no': 'MH04AB1234',
        }

    def test_inward_view_get_initial_step(self):
        from django.urls import reverse
        resp = self.client.get(reverse('transactions:inward'))
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['start_step'], 1)

    def test_inward_view_post_header_error_stays_step1(self):
        import json
        from django.urls import reverse
        data = self._valid_header_data()
        data['customer'] = ''  # missing customer
        data['lines_json'] = json.dumps([
            {'item_id': self.item.pk, 'pkg_style': 'Bag', 'qty': '10.000', 'rate': '100.00', 'use_batches': False}
        ])
        resp = self.client.post(reverse('transactions:inward'), data)
        self.assertEqual(resp.status_code, 200)
        self.assertEqual(resp.context['start_step'], 1)
        self.assertIn('customer', resp.context['form'].errors)

    def test_inward_view_post_lines_error_redirects_step2(self):
        from django.urls import reverse
        data = self._valid_header_data()
        data['lines_json'] = '[]'  # empty lines
        resp = self.client.post(reverse('transactions:inward'), data)
        self.assertEqual(resp.status_code, 200)
        # Should redirect wizard to Step 2 so user sees the Items error!
        self.assertEqual(resp.context['start_step'], 2)
        self.assertIn('lines_json', resp.context['form'].errors)

    def test_inward_view_post_both_errors_stays_step1(self):
        from django.urls import reverse
        data = self._valid_header_data()
        data['inv_no'] = ''  # header error
        data['lines_json'] = '[]'  # lines error
        resp = self.client.post(reverse('transactions:inward'), data)
        self.assertEqual(resp.status_code, 200)
        # Header errors take precedence: stay on Step 1 so user fixes header first
        self.assertEqual(resp.context['start_step'], 1)
        self.assertIn('inv_no', resp.context['form'].errors)
        self.assertIn('lines_json', resp.context['form'].errors)

    def test_inward_view_post_successful_redirects_with_inw_form_hash(self):
        import json
        from django.urls import reverse
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {'item_id': self.item.pk, 'pkg_style': 'Bag', 'qty': '10.000', 'rate': '100.00', 'use_batches': False}
        ])
        resp = self.client.post(reverse('transactions:inward'), data)
        self.assertEqual(resp.status_code, 302)
        expected_url = reverse('transactions:inward') + '#inwForm'
        self.assertEqual(resp.url, expected_url)

    def test_inward_form_validation_empty_lines(self):
        from transactions.forms.inward import InwardForm
        data = self._valid_header_data()
        data['lines_json'] = '[]'
        form = InwardForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('Add at least one item.', form.errors.get('lines_json', []))

    def test_inward_form_validation_line_missing_item(self):
        import json
        from transactions.forms.inward import InwardForm
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {'item_id': '', 'pkg_style': 'Box', 'qty': '5.000', 'rate': '50.00'}
        ])
        form = InwardForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('Line 1: item is required.', form.errors.get('lines_json', []))

    def test_inward_form_validation_line_missing_pkg_style(self):
        import json
        from transactions.forms.inward import InwardForm
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {'item_id': self.item.pk, 'pkg_style': '', 'qty': '5.000', 'rate': '50.00', 'use_batches': False}
        ])
        form = InwardForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('Line 1: packing style is required.', form.errors.get('lines_json', []))

    def test_inward_form_validation_line_zero_or_negative_qty(self):
        import json
        from transactions.forms.inward import InwardForm
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {'item_id': self.item.pk, 'pkg_style': 'Drum', 'qty': '0', 'rate': '50.00', 'use_batches': False}
        ])
        form = InwardForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('Line 1: quantity must be greater than zero.', form.errors.get('lines_json', []))

    def test_inward_form_validation_duplicate_item_packing_style(self):
        import json
        from transactions.forms.inward import InwardForm
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {'item_id': self.item.pk, 'pkg_style': '25kg Drum', 'qty': '10.000', 'rate': '50.00', 'use_batches': False},
            {'item_id': self.item.pk, 'pkg_style': '25kg Drum', 'qty': '20.000', 'rate': '50.00', 'use_batches': False},
        ])
        form = InwardForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertTrue(any('duplicate item' in e for e in form.errors.get('lines_json', [])))

    def test_inward_form_validation_batch_sum_mismatch(self):
        import json
        from transactions.forms.inward import InwardForm
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {
                'item_id': self.item.pk,
                'pkg_style': 'Bag',
                'qty': '20.000',
                'rate': '50.00',
                'use_batches': True,
                'batches': [
                    {
                        'batch_no': 'B-101',
                        'arn_no': 'ARN-1',
                        'brand_name': 'Brand X',
                        'pack_style': 'Bag',
                        'mfg_dt': '2026-05-01',
                        'exp_dt': '2028-04-30',
                        'batch_qty': '15.000',  # 15 != 20
                    }
                ],
            }
        ])
        form = InwardForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertTrue(any('sum of batch quantities' in e for e in form.errors.get('lines_json', [])))

    def test_inward_form_validation_valid_with_batches(self):
        import json
        from transactions.forms.inward import InwardForm
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {
                'item_id': self.item.pk,
                'pkg_style': 'Bag',
                'qty': '20.000',
                'rate': '50.00',
                'use_batches': True,
                'batches': [
                    {
                        'batch_no': 'B-101',
                        'arn_no': 'ARN-1',
                        'brand_name': 'Brand X',
                        'pack_style': 'Bag',
                        'mfg_dt': '2026-05-01',
                        'exp_dt': '2028-04-30',
                        'batch_qty': '20.000',
                    }
                ],
            }
        ])
        form = InwardForm(data=data)
        self.assertTrue(form.is_valid(), form.errors)
        hed = form.save()
        self.assertEqual(hed.grn_no, 'RM-00101')
        self.assertEqual(hed.lines.count(), 1)
        self.assertEqual(hed.batch_lines.count(), 1)
        self.assertEqual(hed.batch_lines.first().batch_no, 'B-101')


class SalesOrderValidationAndStepNavigationTests(TestCase):
    """Test step navigation, redirect anchor, and line validation for Sales Order."""

    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.urls import reverse
        from masters.models import FinancialYear, MstCust, MstProd, MstProdCat, MstState, MstItemType, MstUom, MstPkgStyle
        from transactions.constants import GST_TYPE_CGST_SGST

        User = get_user_model()
        self.user = User.objects.create_user(username='so_tester', password='pw')
        self.client.force_login(self.user)

        self.fy = FinancialYear.objects.create(
            fy_start_year=2026,
            fy_end_year=2027,
            fy_display='2026-27',
            start_date=date(2026, 4, 1),
            end_date=date(2027, 3, 31),
            is_current=True,
            is_open=True,
        )
        self.state = MstState.objects.create(state_name='Maharashtra', gst_code='27')
        self.cust = MstCust.objects.create(cust_id=1, cust_name='Apex Health', short_name='APEX', state=self.state)
        self.cat = MstProdCat.objects.create(prod_cat_id='TB', prod_cat_name='Tablets')
        self.item_type = MstItemType.objects.create(item_category=self.cat, item_type_name='Tablets')
        self.uom = MstUom.objects.create(uom_name='Nos', short_name='nos')
        self.prod = MstProd.objects.create(
            prod_name='Paracetamol 500mg',
            prod_category=self.cat,
            prod_type=self.item_type,
            uom=self.uom,
            hsn_code='30049066',
        )
        self.pkg = MstPkgStyle.objects.create(
            pkg_type=self.item_type,
            pkg_style_name='10X10',
            pkg_style_value=Decimal('100'),
        )

    def _valid_header_data(self):
        return {
            'ord_rec_dt': '2026-10-01',
            'customer': str(self.cust.pk),
            'cust_ord_id': 'ORD-TEST-001',
            'cust_ord_date': '2026-10-01',
            'delivery_add': 'Plot 4, MIDC Area',
            'pkg_fwd_amt': '0.00',
            'frieght_amt': '0.00',
            'oth_charges': '0.00',
            'round_off': '0.00',
            'terms_cond': 'Net 30',
            'remarks': 'Urgent dispatch',
        }

    def test_sales_order_view_get_initial_step(self):
        url = reverse('transactions:sales_order')
        response = self.client.get(url)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['start_step'], 1)

    def test_sales_order_view_header_error_keeps_step_1(self):
        url = reverse('transactions:sales_order')
        data = self._valid_header_data()
        data['cust_ord_id'] = ''  # missing required header field
        data['lines_json'] = '[]'  # also empty lines
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['start_step'], 1)

    def test_sales_order_view_lines_error_navigates_to_step_2(self):
        url = reverse('transactions:sales_order')
        data = self._valid_header_data()
        data['lines_json'] = '[]'  # Header is completely valid, but lines missing
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['start_step'], 2)
        self.assertEqual(response.context['sales_order_page_data']['startStep'], 2)

    def test_sales_order_view_header_error_precedence_over_lines_error(self):
        url = reverse('transactions:sales_order')
        data = self._valid_header_data()
        data['cust_ord_date'] = ''  # missing header field
        data['lines_json'] = '[]'
        response = self.client.post(url, data)
        self.assertEqual(response.status_code, 200)
        self.assertEqual(response.context['start_step'], 1)

    def test_sales_order_view_successful_save_redirects_to_soform(self):
        import json
        from transactions.constants import GST_TYPE_CGST_SGST

        url = reverse('transactions:sales_order')
        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {
                'prod_id': str(self.prod.pk),
                'pkg_style_id': str(self.pkg.pk),
                'order_qty': '1.00',
                'rate': '10.00',
                'gst_type': GST_TYPE_CGST_SGST,
                'gst_per': '12.00',
                'export_type': 'Ex',
                'dispatches': [
                    {'disp_sche_dt': '2026-10-15', 'disp_qty': '1.00', 'remarks': 'Slot 1'}
                ],
            }
        ])
        response = self.client.post(url, data)
        expected_redirect = reverse('transactions:sales_order') + '#soForm'
        self.assertRedirects(response, expected_redirect)

    def test_sales_order_form_dispatches_sum_mismatch_error(self):
        import json
        from transactions.forms.sales_order import SalesOrderForm
        from transactions.constants import GST_TYPE_CGST_SGST

        data = self._valid_header_data()
        data['lines_json'] = json.dumps([
            {
                'prod_id': str(self.prod.pk),
                'pkg_style_id': str(self.pkg.pk),
                'order_qty': '1.00',  # 1.00 lakh
                'rate': '10.00',
                'gst_type': GST_TYPE_CGST_SGST,
                'gst_per': '12.00',
                'export_type': 'Ex',
                'dispatches': [
                    {'disp_sche_dt': '2026-10-15', 'disp_qty': '0.50', 'remarks': ''}  # only 0.50 lakh
                ],
            }
        ])
        form = SalesOrderForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('lines_json', form.errors)
        self.assertIn('sum of dispatch quantities', form.errors['lines_json'][0])

    def test_sales_order_form_dispatch_date_before_order_date_error(self):
        import json
        from transactions.forms.sales_order import SalesOrderForm
        from transactions.constants import GST_TYPE_CGST_SGST

        data = self._valid_header_data()
        data['ord_rec_dt'] = '2026-10-10'
        data['lines_json'] = json.dumps([
            {
                'prod_id': str(self.prod.pk),
                'pkg_style_id': str(self.pkg.pk),
                'order_qty': '1.00',
                'rate': '10.00',
                'gst_type': GST_TYPE_CGST_SGST,
                'gst_per': '12.00',
                'export_type': 'Ex',
                'dispatches': [
                    {'disp_sche_dt': '2026-10-05', 'disp_qty': '1.00', 'remarks': ''}  # before 2026-10-10
                ],
            }
        ])
        form = SalesOrderForm(data=data)
        self.assertFalse(form.is_valid())
        self.assertIn('lines_json', form.errors)
        self.assertIn('must not be before order record date', form.errors['lines_json'][0])









