from datetime import date, timedelta
from decimal import Decimal
from types import SimpleNamespace
from unittest.mock import patch

from django.test import SimpleTestCase, TestCase
from inventory.models import StockHed, StockDtl

from .transaction_posting import (
    _inward_item_inventory_postings,
    post_inward_to_inventory,
    reverse_inward_from_inventory,
)


class _Lines:
    def __init__(self, *lines):
        self._lines = lines

    def select_related(self, *_fields):
        return list(self._lines)


class InwardInventoryPostingTests(SimpleTestCase):
    def _objects(self, *, quantity='20', sample_qty='0'):
        item = SimpleNamespace(
            pk=34,
            item_category_id='RM',
            sample_qty=Decimal(sample_qty),
        )
        line = SimpleNamespace(
            item=item,
            item_id=item.pk,
            quantity=Decimal(quantity),
        )
        inward = SimpleNamespace(
            pk=9,
            customer_id=8,
            inward_dt=date(2026, 9, 12),
            lines=_Lines(line),
        )
        return line, inward

    def test_item_quantity_posts_once_without_batch(self):
        line, inward = self._objects(quantity='20', sample_qty='0')

        self.assertEqual(
            list(_inward_item_inventory_postings(line, inward)),
            [(None, Decimal('20.000'))],
        )

    def test_sample_quantity_is_deducted_from_item_total(self):
        line, inward = self._objects(quantity='20', sample_qty='0.250')

        self.assertEqual(
            list(_inward_item_inventory_postings(line, inward)),
            [(None, Decimal('19.750'))],
        )

    @patch('inventory.transaction_posting.reverse_inward_ledger')
    @patch('inventory.transaction_posting.post_inward_ledger')
    @patch('inventory.transaction_posting.inventory_apply_batch_delta')
    def test_post_and_reverse_use_the_same_unbatched_bucket(self, apply_delta, mock_post, mock_rev):
        _line, inward = self._objects(quantity='20', sample_qty='0')

        post_inward_to_inventory(inward)
        reverse_inward_from_inventory(inward)

        self.assertEqual(apply_delta.call_count, 2)
        posted, reversed_call = apply_delta.call_args_list
        self.assertEqual(posted.kwargs['batch_no'], '')
        self.assertIsNone(posted.kwargs['mfg_date'])
        self.assertIsNone(posted.kwargs['exp_date'])
        self.assertEqual(posted.kwargs['qty_delta'], Decimal('20.000'))
        self.assertEqual(reversed_call.kwargs['batch_no'], '')
        self.assertEqual(reversed_call.kwargs['qty_delta'], Decimal('-20.000'))

    def test_conversion_factor_multiplies_inward_quantity(self):
        # 1 kg inward with conversion factor 1000 -> 1000 grams in inventory
        item = SimpleNamespace(
            pk=35,
            item_category_id='RM',
            sample_qty=Decimal('0'),
            conversion_factor=Decimal('1000.0000'),
        )
        line = SimpleNamespace(
            item=item,
            item_id=item.pk,
            quantity=Decimal('1.000'),
        )
        inward = SimpleNamespace(
            pk=10,
            customer_id=8,
            inward_dt=date(2026, 9, 12),
            lines=_Lines(line),
        )
        self.assertEqual(
            list(_inward_item_inventory_postings(line, inward)),
            [(None, Decimal('1000.000'))],
        )

    def test_conversion_factor_with_sample_qty(self):
        # 2 kg inward with 0.1 kg sample -> 1.9 kg net * 1000 = 1900 grams
        item = SimpleNamespace(
            pk=36,
            item_category_id='RM',
            sample_qty=Decimal('0.100'),
            conversion_factor=Decimal('1000.0000'),
        )
        line = SimpleNamespace(
            item=item,
            item_id=item.pk,
            quantity=Decimal('2.000'),
        )
        inward = SimpleNamespace(
            pk=11,
            customer_id=8,
            inward_dt=date(2026, 9, 12),
            lines=_Lines(line),
        )
        self.assertEqual(
            list(_inward_item_inventory_postings(line, inward)),
            [(None, Decimal('1900.000'))],
        )


class InventoryStockLifecycleAjaxTests(TestCase):
    def setUp(self):
        from django.contrib.auth import get_user_model
        from django.test import Client
        from masters.models import FinancialYear, MstCust, MstItem, MstProdCat, MstState, MstItemType, MstUom
        from inventory.models import StockHed, StockDtl

        User = get_user_model()
        self.user = User.objects.create_user(
            username='inv_test_user',
            password='Password123!',
        )
        self.client = Client()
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
        self.cust = MstCust.objects.create(cust_id=1, cust_name='Test Cust', short_name='TC', state=self.state)
        self.cat = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Materials')
        self.uom = MstUom.objects.create(uom_name='Kilogram', short_name='kg')
        self.item_type = MstItemType.objects.create(item_category=self.cat, item_type_name='Raw Material')
        self.item = MstItem.objects.create(
            item_name='Chemical A',
            item_category=self.cat,
            item_type=self.item_type,
            uom=self.uom,
        )

        self.hed = StockHed.objects.create(
            financial_year=self.fy,
            customer=self.cust,
            item=self.item,
            item_category=self.cat,
            op_date=date(2026, 4, 1),
            opn_qty=Decimal('0.000'),
            rcpt_qty=Decimal('50.000'),
            issue_qty=Decimal('30.000'),
            closing_qty=Decimal('20.000'),
        )

        # Movement 1: Inward on 2026-05-10 (+50)
        StockDtl.objects.create(
            stock=self.hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='1',
            trn_date=date(2026, 5, 10),
            quantity=Decimal('50.000'),
            source_line_id='INW-1-1',
        )

        # Movement 2: Dispense on 2026-06-15 (-30)
        StockDtl.objects.create(
            stock=self.hed,
            tran_id=StockDtl.TRAN_DIS,
            trn_type=StockDtl.TYPE_ISSUE,
            trn_no='2',
            trn_date=date(2026, 6, 15),
            quantity=Decimal('30.000'),
            source_line_id='DIS-2-1',
        )

    def test_missing_inv_id_returns_400(self):
        from django.urls import reverse
        resp = self.client.get(reverse('inventory:inventory_stock_lifecycle_ajax'))
        self.assertEqual(resp.status_code, 400)

    def test_all_time_lifecycle(self):
        from django.urls import reverse
        resp = self.client.get(
            reverse('inventory:inventory_stock_lifecycle_ajax'),
            {'inv_id': self.hed.stock_lnkno},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertEqual(data['all_time_events_count'], 2)
        self.assertEqual(len(data['events']), 2)
        self.assertFalse(data['is_periodic'])

    def test_periodic_lifecycle_filter(self):
        from django.urls import reverse
        # Filter for June only: Movement 1 (May) is prior -> opening bal 50. Movement 2 (June) is in-period -> issue 30.
        resp = self.client.get(
            reverse('inventory:inventory_stock_lifecycle_ajax'),
            {
                'inv_id': self.hed.stock_lnkno,
                'from_date': '2026-06-01',
                'to_date': '2026-06-30',
            },
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()
        self.assertTrue(data['is_periodic'])
        self.assertEqual(data['period_opening_bal'], '50.000')
        self.assertEqual(data['period_rcpt_qty'], '0.000')
        self.assertEqual(data['period_issue_qty'], '30.000')
        self.assertEqual(data['period_closing_bal'], '20.000')
        self.assertEqual(data['period_net_change'], '-30.000')
        self.assertEqual(len(data['events']), 1)
        self.assertEqual(data['events'][0]['doc_id'], '2')

    def test_stock_movement_reversal_consolidation(self):
        """
        Verify that multiple reversal/post pairs from document edits are consolidated
        into net amendment events (+delta in green, -delta in red) and that zero-delta
        edits are completely suppressed.
        """
        from datetime import datetime
        from django.utils import timezone
        from django.urls import reverse

        from masters.models import MstItem
        item2 = MstItem.objects.create(
            item_name='Chemical B',
            item_category=self.cat,
            item_type=self.item_type,
            uom=self.uom,
        )

        # Create a new StockHed
        hed = StockHed.objects.create(
            financial_year=self.fy,
            customer=self.cust,
            item=item2,
            item_category=self.cat,
            op_date=date(2026, 4, 1),
            batch_no='BATCH-CONSOLIDATE-TEST',
            opn_qty=Decimal('0.000'),
            rcpt_qty=Decimal('29.500'),
            issue_qty=Decimal('0.000'),
            closing_qty=Decimal('29.500'),
        )

        base_t = timezone.now()

        # Step 1: Initial inward of 29.500 kg (Main record)
        m1 = StockDtl.objects.create(
            stock=hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='INW-100',
            trn_date=date(2026, 9, 1),
            quantity=Decimal('29.500'),
            is_reversal=False,
            source_line_id='INW-100-1',
        )
        StockDtl.objects.filter(pk=m1.pk).update(created_at=base_t - timedelta(days=2))

        # Step 2: User edits Inward, changing qty from 29.500 to 30.500 (+1.000 kg)
        t_edit1 = base_t - timedelta(days=1)
        m2_rev = StockDtl.objects.create(
            stock=hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='INW-100',
            trn_date=date(2026, 9, 1),
            quantity=Decimal('29.500'),
            is_reversal=True,
            source_line_id='INW-100-REV1',
        )
        m2_post = StockDtl.objects.create(
            stock=hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='INW-100',
            trn_date=date(2026, 9, 1),
            quantity=Decimal('30.500'),
            is_reversal=False,
            source_line_id='INW-100-POST1',
        )
        StockDtl.objects.filter(pk__in=[m2_rev.pk, m2_post.pk]).update(created_at=t_edit1)

        # Step 3: User edits Inward metadata only (qty unchanged: 30.500 -> 30.500)
        t_edit2 = base_t - timedelta(hours=12)
        m3_rev = StockDtl.objects.create(
            stock=hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='INW-100',
            trn_date=date(2026, 9, 1),
            quantity=Decimal('30.500'),
            is_reversal=True,
            source_line_id='INW-100-REV2',
        )
        m3_post = StockDtl.objects.create(
            stock=hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='INW-100',
            trn_date=date(2026, 9, 1),
            quantity=Decimal('30.500'),
            is_reversal=False,
            source_line_id='INW-100-POST2',
        )
        StockDtl.objects.filter(pk__in=[m3_rev.pk, m3_post.pk]).update(created_at=t_edit2)

        # Step 4: User edits Inward, reducing qty from 30.500 to 28.500 (-2.000 kg)
        t_edit3 = base_t - timedelta(hours=2)
        m4_rev = StockDtl.objects.create(
            stock=hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='INW-100',
            trn_date=date(2026, 9, 1),
            quantity=Decimal('30.500'),
            is_reversal=True,
            source_line_id='INW-100-REV3',
        )
        m4_post = StockDtl.objects.create(
            stock=hed,
            tran_id=StockDtl.TRAN_INW,
            trn_type=StockDtl.TYPE_RECEIPT,
            trn_no='INW-100',
            trn_date=date(2026, 9, 1),
            quantity=Decimal('28.500'),
            is_reversal=False,
            source_line_id='INW-100-POST3',
        )
        StockDtl.objects.filter(pk__in=[m4_rev.pk, m4_post.pk]).update(created_at=t_edit3)

        # Update hed receipt quantity to match the final net state
        hed.rcpt_qty = Decimal('28.500')
        hed.save()

        # Query lifecycle AJAX
        resp = self.client.get(
            reverse('inventory:inventory_stock_lifecycle_ajax'),
            {'inv_id': hed.stock_lnkno},
        )
        self.assertEqual(resp.status_code, 200)
        data = resp.json()

        # There are 7 raw StockDtl rows, but they must be consolidated into exactly 3 meaningful events:
        # Event 1: Initial inward +29.500 (Main Record)
        # Event 2: Edit 1 +1.000 (Qty Amendment)
        # (Edit 2 zero-delta suppressed!)
        # Event 3: Edit 3 -2.000 (Qty Amendment)
        self.assertEqual(data['all_time_events_count'], 3)
        self.assertEqual(len(data['events']), 3)

        ev1 = data['events'][0]
        self.assertEqual(ev1['label'], 'Inward RM/PM')
        self.assertEqual(ev1['qty_delta'], '29.500')
        self.assertEqual(ev1['balance_after'], '29.500')

        ev2 = data['events'][1]
        self.assertEqual(ev2['label'], 'Inward RM/PM (Qty Amendment)')
        self.assertEqual(ev2['qty_delta'], '1.000')
        self.assertEqual(ev2['balance_after'], '30.500')
        self.assertIn('from 29.500 to 30.500', ev2['detail'])

        ev3 = data['events'][2]
        self.assertEqual(ev3['label'], 'Inward RM/PM (Qty Amendment)')
        self.assertEqual(ev3['qty_delta'], '-2.000')
        self.assertEqual(ev3['balance_after'], '28.500')
        self.assertIn('from 30.500 to 28.500', ev3['detail'])

        self.assertTrue(data['balance_matches_ledger'])
        self.assertEqual(data['computed_balance'], '28.500')
        self.assertEqual(data['ledger_qty'], '28.500')


class InventoryMisTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from datetime import time
        from django.contrib.auth.models import User
        from masters.models import (
            FinancialYear, MstBomRmHed, MstCust, MstDepartment, MstItem, MstItemType,
            MstMachine, MstPdnStage, MstPkgStyle, MstProd, MstProdCat, MstSection,
            MstState, MstSupplier, MstUom,
        )
        from transactions.constants import GST_TYPE_CGST_SGST
        from transactions.models import (
            TrnBatchDtl, TrnBatchHed, TrnDpr, TrnDprInputBatch, TrnInwDtl1,
            TrnInwDtl2, TrnInwHed, TrnLogSheet, TrnSlsOrdDtl1, TrnSlsOrdHed,
            TrnlssDtl, TrnlssHed,
        )

        from users.access import sync_permissions
        sync_permissions()
        cls.user = User.objects.create_user(username='mis_tester', password='pw', is_superuser=True)
        FinancialYear.objects.create(
            fy_start_year=2026, fy_end_year=2027, fy_display='2026-27',
            start_date=date(2026, 4, 1), end_date=date(2027, 3, 31),
            is_current=True, is_open=True,
        )
        st = MstState.objects.create(state_name='Gujarat', gst_code='24')
        c_aura = MstCust.objects.create(cust_name='Aura Remedies', short_name='AURA', address='Addr', state=st)
        c_rpl = MstCust.objects.create(cust_name='Renumed Labs', short_name='RPL', address='Addr', state=st)
        supl = MstSupplier.objects.create(
            supl_name='Vrushika Pharma Chem', short_name='VRUN', address='Addr',
            state=st, pin_code='380001', gst_no='24AAACV1234F1Z5',
        )
        cat_rm = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cat_fg = MstProdCat.objects.create(prod_cat_id='FG', prod_cat_name='Finished Goods')
        uom = MstUom.objects.create(uom_name='Kilogram', short_name='kg')
        itype = MstItemType.objects.create(item_category=cat_rm, item_type_name='API')
        it1 = MstItem.objects.create(
            item_name='Paracetamol IP', item_category=cat_rm, item_type=itype,
            uom=uom, hsn_code='29242990', sample_qty=Decimal('0.200'),
        )
        it2 = MstItem.objects.create(
            item_name='Talcum IP', item_category=cat_rm, item_type=itype,
            uom=uom, hsn_code='25262000', sample_qty=Decimal('0.000'),
        )

        # Interleaved inwards on the same date: AURA -> RPL -> AURA
        inw1 = TrnInwHed.objects.create(
            inward_dt=date(2026, 9, 9), customer=c_aura, register_no='R-00001',
            grn_category=cat_rm, grn_no='RM-00001', supplier=supl,
            inv_no='10354', inv_dt=date(2026, 9, 9),
        )
        d1_1 = TrnInwDtl1.objects.create(
            inward=inw1, item=it1, pkg_style='25 kg Drum',
            quantity=Decimal('50.000'), uom=uom, rate=Decimal('210.00'),
        )
        TrnInwDtl2.objects.create(
            inward=inw1, inward_dtl1=d1_1, item=it1, batch_no='B001',
            arn_no='AR-01', brand_name='Granules', pack_style='25 kg Drum',
            mfg_dt=date(2026, 8, 1), exp_dt=date(2029, 7, 31), batch_qty=Decimal('25.000'),
        )
        TrnInwDtl2.objects.create(
            inward=inw1, inward_dtl1=d1_1, item=it1, batch_no='B002',
            arn_no='AR-02', brand_name='Granules', pack_style='25 kg Drum',
            mfg_dt=date(2026, 8, 1), exp_dt=date(2029, 7, 31), batch_qty=Decimal('25.000'),
        )

        inw2 = TrnInwHed.objects.create(
            inward_dt=date(2026, 9, 9), customer=c_rpl, register_no='R-00002',
            grn_category=cat_rm, grn_no='RM-00002', supplier=supl,
            inv_no='10355', inv_dt=date(2026, 9, 9),
        )
        TrnInwDtl1.objects.create(
            inward=inw2, item=it2, pkg_style='25 kg Bag',
            quantity=Decimal('10.000'), uom=uom, rate=Decimal('45.00'),
        )

        inw3 = TrnInwHed.objects.create(
            inward_dt=date(2026, 9, 9), customer=c_aura, register_no='R-00003',
            grn_category=cat_rm, grn_no='RM-00003', supplier=supl,
            inv_no='10356', inv_dt=date(2026, 9, 9),
        )
        TrnInwDtl1.objects.create(
            inward=inw3, item=it2, pkg_style='25 kg Bag',
            quantity=Decimal('15.000'), uom=uom, rate=Decimal('45.00'),
        )

        # Logsheet + Multi-batch DPR + RM Dispensing
        itype_fg = MstItemType.objects.create(item_category=cat_fg, item_type_name='Tablet')
        pkg = MstPkgStyle.objects.create(pkg_style_name='10x10', pkg_style_value=100, pkg_type=itype_fg)
        prod = MstProd.objects.create(
            prod_name='Para 500', generic_name='Paracetamol 500mg',
            prod_type=itype_fg, prod_category=cat_fg, uom=uom,
        )
        so = TrnSlsOrdHed.objects.create(
            ord_rec_dt=date(2026, 9, 1), customer=c_aura,
            cust_ord_id='PO-1', cust_ord_date=date(2026, 9, 1),
        )
        sol = TrnSlsOrdDtl1.objects.create(
            order=so, product=prod, hsn_no='30049099', packing_style=pkg,
            order_qty=Decimal('1.00'), remaining_qty=Decimal('1.00'),
            ord_qty_nos=Decimal('100000'), rate=Decimal('10.00'),
            gst_type=GST_TYPE_CGST_SGST, gst_per=Decimal('12.00'),
            export_type='DOMESTIC',
        )
        bh = TrnBatchHed.objects.create(
            customer=c_aura, order=so, order_line=sol, product=prod,
            batch_size_l=Decimal('1.00000'), batch_size_n=100000,
            batch_abbr='PR', batch_from=1, batch_to=1,
        )
        bd = TrnBatchDtl.objects.create(
            batch=bh, batch_no='PR-001', batch_qty_l=Decimal('1.00000'),
            batch_qty_n=100000, mfg_dt='SEP-2026', exp_dt='AUG-2029',
        )
        dept = MstDepartment.objects.create(dept_name='Production')
        sec_gran = MstSection.objects.create(section_name='Granulation-1', department=dept)
        mc_gran = MstMachine.objects.create(machine_name='RMG-100', section=sec_gran)
        ls = TrnLogSheet.objects.create(
            section=sec_gran, gran_dt=date(2026, 9, 10), customer=c_aura,
            shift_id='Day', product=prod, batch_line=bd, blend_dt=date(2026, 9, 11),
        )
        dpr = TrnDpr.objects.create(
            trn_dpr_dt=date(2026, 9, 10), section=sec_gran, machine=mc_gran,
            shift_id='Day', lot_no=2, start_time=time(9, 0), end_time=time(13, 30),
            remarks='Smooth run',
        )
        TrnDprInputBatch.objects.create(dpr=dpr, log_sheet=ls)

        sec_comp = MstSection.objects.create(section_name='Compression', department=dept)
        mc_comp1 = MstMachine.objects.create(machine_name='Punching M/c-1[45stn]', section=sec_comp)
        mc_comp2 = MstMachine.objects.create(machine_name='Punching M/c-2[41stn]', section=sec_comp)
        TrnDpr.objects.create(
            trn_dpr_dt=date(2026, 9, 11), section=sec_comp, machine=mc_comp1,
            shift_id='Day', customer=c_aura, product=prod, batch_line=bd, log_sheet=ls,
            lot_no=1, start_time=time(8, 0), end_time=time(16, 0),
        )
        TrnDpr.objects.create(
            trn_dpr_dt=date(2026, 9, 11), section=sec_comp, machine=mc_comp2,
            shift_id='Night', customer=c_aura, product=prod, batch_line=bd, log_sheet=ls,
            lot_no=1, start_time=time(20, 0), end_time=time(4, 0),
        )

        sec_coat = MstSection.objects.create(section_name='Coating', department=dept)
        mc_coat = MstMachine.objects.create(machine_name='Autocoater', section=sec_coat)
        TrnDpr.objects.create(
            trn_dpr_dt=date(2026, 9, 12), section=sec_coat, machine=mc_coat,
            shift_id='Night', customer=c_aura, product=prod, batch_line=bd, log_sheet=ls,
            lot_no=1, start_time=time(20, 0), end_time=time(2, 0),
        )

        spec = MstBomRmHed.objects.create(
            spec_name='Spec-1', machine=mc_gran, customer=c_aura, product=prod,
            no_of_lots=4, batch_size=Decimal('1.00'), batch_nos=100000,
        )
        stage = MstPdnStage.objects.create(stage_name='Granulation')
        disp = TrnlssHed.objects.create(
            dispensing_dt=date(2026, 9, 10), customer=c_aura, product=prod,
            batch_line=ls, specification=spec, machine=mc_gran,
            lot_no=2, dispensed_by='Raj', worker_name='Ramesh',
        )
        TrnlssDtl.objects.create(
            dispensing=disp, stage=stage, item=it1, qty_per_lakh=Decimal('12.500'),
            issue_qty=Decimal('12.500'), issue_add_qty=Decimal('0.000'),
            issue_date=date(2026, 9, 10),
        )

    def test_mis_tabs_and_export(self):
        import io
        import openpyxl
        from django.urls import reverse
        from .mis_service import (
            build_grn_report,
            build_logsheet_report,
            build_rm_dispensing_report,
            build_stock_statement_report,
        )

        from users.access import build_sidebar_menu

        self.client.force_login(self.user)
        menu = {s['key']: [i['label'] for i in s['items']] for s in build_sidebar_menu(self.user)['sections']}
        self.assertIn('MIS', menu.get('reports', []))
        self.assertNotIn('MIS', menu.get('inventory', []))

        for tab in ('stock_statement', 'grn', 'rm_dispensing', 'logsheet'):
            resp = self.client.get(reverse('mis'), {'tab': tab})
            self.assertEqual(resp.status_code, 200)
            old_resp = self.client.get(reverse('inventory:mis'), {'tab': tab})
            self.assertRedirects(old_resp, f"{reverse('mis')}?tab={tab}", fetch_redirect_response=False)
            exp = self.client.get(reverse('mis_export_excel'), {'tab': tab})
            self.assertEqual(exp.status_code, 200)
            self.assertEqual(
                exp['Content-Type'],
                'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            )

        # 1. Stock Statement: DD-MM-YYYY mfg/exp + customer once per date
        _, ss_rows = build_stock_statement_report()
        inw_rows_ss = [r for r in ss_rows if 'GRN' in r[3] or r[3].startswith('RM-')]
        self.assertTrue(any('01-08-2026 / 31-07-2029' == r[6] for r in inw_rows_ss))
        # On 09-09-2026 AURA has 3 rows -> AURA appears once, then 2 blanks
        aura_0909 = [
            r for r in ss_rows
            if r[1] == '09-09-2026'
            and r[10] in ('Paracetamol IP', 'Talcum IP')
            and (r[3].startswith('RM-00001') or r[3].startswith('RM-00003'))
        ]
        self.assertEqual([r[0] for r in aura_0909], ['AURA', '', ''])

        # 2. GRN Report: GSTIN populated, AURA grouped consecutively on same date, sample qty not double-deducted, DD-MM-YYYY dates
        grn_headers, grn_rows = build_grn_report()
        self.assertEqual(len(grn_rows), 4)
        self.assertEqual([r[0] for r in grn_rows], ['AURA', '', '', 'RPL'])
        self.assertEqual(grn_rows[1][2], '24AAACV1234F1Z5')
        self.assertEqual(grn_rows[1][20], '01-08-2026')
        self.assertEqual(grn_rows[1][21], '31-07-2029')
        # Sample qty 0.200 taken once from first batch of Paracetamol IP, 0 from second batch
        self.assertEqual((grn_rows[1][32], grn_rows[2][32]), ('0.200', '0.000'))

        # Verify Excel keeps HSN/Invoice/Batch as text (no comma separators)
        exp_grn = self.client.get(reverse('mis_export_excel'), {'tab': 'grn'})
        wb = openpyxl.load_workbook(io.BytesIO(exp_grn.content))
        ws = wb.active
        hsn_col = grn_headers.index('HSN/SAC Code') + 1
        inv_col = grn_headers.index('Invoice No.') + 1
        self.assertEqual(ws.cell(row=4, column=hsn_col).value, '29242990')
        self.assertEqual(ws.cell(row=4, column=inv_col).value, '10354')

        # 3. RM Dispensing: uses actual TrnlssHed.lot_no (2) and customer short_name
        _, disp_rows = build_rm_dispensing_report()
        self.assertEqual(len(disp_rows), 1)
        self.assertEqual(disp_rows[0][2], '2')
        self.assertEqual(disp_rows[0][5], 'AURA')

        # 4. Logsheet: multi-batch TrnDprInputBatch DPR + Compression & Coating DPRs
        _, ls_rows = build_logsheet_report()
        self.assertEqual(len(ls_rows), 1)
        self.assertEqual(ls_rows[0][1], 'RMG-100')
        self.assertEqual(ls_rows[0][10], '09:00')
        self.assertEqual(ls_rows[0][11], '13:30')
        self.assertEqual(ls_rows[0][13], '11-09-2026(D), 11-09-2026(N)')
        self.assertEqual(ls_rows[0][14], 'Punching M/c-1[45stn], Punching M/c-2[41stn]')
        self.assertEqual(ls_rows[0][15], 'AURA')
        self.assertEqual(ls_rows[0][16], '12-09-2026(N)')
        self.assertEqual(ls_rows[0][17], 'Autocoater')
        self.assertEqual(ls_rows[0][19], 'Smooth run')

