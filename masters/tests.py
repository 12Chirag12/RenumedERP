import json
from django.test import TestCase, RequestFactory
from django.contrib.auth import get_user_model
from django.core.exceptions import ValidationError
from django.http import QueryDict
from django.urls import reverse
from masters.models import (
    MstCust, MstCustProd, MstProd, MstItem, MstState, MstItemType, MstProdCat, MstUom,
    MstDepartment, MstSection,
)
from masters.forms import CustomerForm, OperatorForm, ItemForm
from masters.views import customer_view

User = get_user_model()

class CustomerMasterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.state = MstState.objects.create(state_name='Maharashtra', gst_code='27')
        cls.uom = MstUom.objects.create(uom_name='Tablet', short_name='TAB')
        cls.cat = MstProdCat.objects.create(prod_cat_id='TB', prod_cat_name='Tablet')
        cls.item_type = MstItemType.objects.create(item_type_name='Finished Good', item_category=cls.cat)
        cls.prod1 = MstProd.objects.create(
            prod_name='Test Product 1', generic_name='Gen 1', prod_type=cls.item_type,
            prod_category=cls.cat, uom=cls.uom, tablet_layer='Single'
        )
        cls.prod2 = MstProd.objects.create(
            prod_name='Test Product 2', generic_name='Gen 2', prod_type=cls.item_type,
            prod_category=cls.cat, uom=cls.uom, tablet_layer='Single'
        )
        cls.user = User.objects.create_superuser('testadmin', 'test@example.com', 'pass123')

    def test_customer_form_get_initial_deduplicates(self):
        cust = MstCust.objects.create(
            cust_name='Acme Corp', short_name='ACME', address='123 Road', state=self.state, pin_code='400001'
        )
        # Create product row
        MstCustProd.objects.create(customer=cust, product=self.prod1, adv_license='N', batch_abbr='ACM')

        form = CustomerForm(instance=cust)
        initial = form.get_initial()
        rows = json.loads(initial['products_json'])
        self.assertEqual(len(rows), 1)
        self.assertEqual(rows[0]['prod_id'], self.prod1.prod_id)

    def test_clean_products_json_rejects_duplicates(self):
        form = CustomerForm(data={
            'cust_name': 'Beta Corp',
            'short_name': 'BETA',
            'address': '456 Street',
            'state': self.state.pk,
            'pin_code': '400002',
            'products_json': json.dumps([
                {'prod_id': self.prod1.prod_id, 'adv_license': 'N', 'license_details': '', 'batch_abbr': 'BET'},
                {'prod_id': self.prod1.prod_id, 'adv_license': 'N', 'license_details': '', 'batch_abbr': 'BET'},
            ])
        })
        self.assertFalse(form.is_valid())
        self.assertTrue('products_json' in form.errors)
        self.assertIn('listed more than once', form.errors['products_json'][0])

    def test_customer_view_post_sanitizes_duplicates(self):
        rf = RequestFactory()
        data = {
            'cust_name': 'Gamma Corp',
            'short_name': 'GAMMA',
            'address': '789 Ave',
            'state': self.state.pk,
            'pin_code': '400003',
            'products_json': json.dumps([
                {'prod_id': self.prod1.prod_id, 'adv_license': 'N', 'license_details': '', 'batch_abbr': 'GAM'},
                {'prod_id': self.prod1.prod_id, 'adv_license': 'N', 'license_details': '', 'batch_abbr': 'GAM'},
            ])
        }
        req = rf.post('/masters/customer/', data)
        req.user = self.user
        resp = customer_view(req)
        # Verify that response rendered without crashing
        self.assertEqual(resp.status_code, 200)

    def test_clean_products_json_allows_empty_batch_abbr(self):
        """Batch abbreviation is optional; empty string must be valid and saved."""
        form = CustomerForm(data={
            'cust_name': 'Delta Healthcare',
            'short_name': 'DELTA',
            'address': '101 Health Way',
            'state': self.state.pk,
            'pin_code': '400004',
            'products_json': json.dumps([
                {'prod_id': self.prod1.prod_id, 'adv_license': 'N', 'license_details': '', 'batch_abbr': ''},
                {'prod_id': self.prod2.prod_id, 'adv_license': 'N', 'license_details': '', 'batch_abbr': 'DEL'},
            ])
        })
        self.assertTrue(form.is_valid(), form.errors)
        cust = form.save()
        cust_prods = list(cust.cust_products.order_by('cust_prod_id'))
        self.assertEqual(len(cust_prods), 2)
        self.assertEqual(cust_prods[0].batch_abbr, '')
        self.assertEqual(cust_prods[1].batch_abbr, 'DEL')

    def test_clean_products_json_rejects_invalid_batch_abbr_length(self):
        """When batch abbreviation is entered, it must be exactly 3 characters."""
        form = CustomerForm(data={
            'cust_name': 'Epsilon Care',
            'short_name': 'EPS',
            'address': '202 Care Blvd',
            'state': self.state.pk,
            'pin_code': '400005',
            'products_json': json.dumps([
                {'prod_id': self.prod1.prod_id, 'adv_license': 'N', 'license_details': '', 'batch_abbr': 'EP'},
            ])
        })
        self.assertFalse(form.is_valid())
        self.assertIn('products_json', form.errors)
        self.assertIn('exactly 3 characters', form.errors['products_json'][0])


class OperatorFormTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.department = MstDepartment.objects.create(dept_name='Production')
        cls.section = MstSection.objects.create(
            section_name='Granulation-I', department=cls.department,
        )
        cls.other_section = MstSection.objects.create(
            section_name='Packing', department=cls.department,
        )
        cls.admin_section = MstSection.objects.create(
            section_name='aDmIn', department=cls.department,
        )

    def operator_data(self, name, section_id):
        data = QueryDict('', mutable=True)
        data.update({'opt_name': name, 'designation': 'Operator'})
        data.setlist('sections', [str(section_id)])
        return data

    def test_section_choices_exclude_admin_case_insensitively(self):
        form = OperatorForm()

        self.assertEqual(
            [section.section_name for section in form.operator_section_list],
            ['Granulation-I', 'Packing'],
        )

    def test_new_sections_appear_in_a_fresh_form(self):
        MstSection.objects.create(
            section_name='Tablet Inspection', department=self.department,
        )

        form = OperatorForm()

        self.assertIn(
            'Tablet Inspection',
            [section.section_name for section in form.operator_section_list],
        )

    def test_sections_endpoint_returns_latest_sections_without_admin(self):
        user = User.objects.create_user(username='operator-test', password='pass12345')
        self.client.force_login(user)
        url = reverse('operator_sections_ajax')

        initial = self.client.get(url)
        self.assertEqual(initial.status_code, 200)
        self.assertEqual(
            [section['name'] for section in initial.json()['sections']],
            ['Granulation-I', 'Packing'],
        )

        MstSection.objects.create(
            section_name='Tablet Inspection', department=self.department,
        )
        refreshed = self.client.get(url)
        self.assertEqual(
            [section['name'] for section in refreshed.json()['sections']],
            ['Granulation-I', 'Packing', 'Tablet Inspection'],
        )
        self.assertNotIn(
            'aDmIn',
            [section['name'] for section in refreshed.json()['sections']],
        )

    def test_save_and_edit_operator_section(self):
        form = OperatorForm(data=self.operator_data('John', self.section.pk))
        self.assertTrue(form.is_valid(), form.errors)
        operator = form.save()
        self.assertEqual(
            list(operator.section_links.values_list('section_id', flat=True)),
            [self.section.pk],
        )

        edit_form = OperatorForm(instance=operator)
        self.assertEqual(edit_form.get_initial()['sections'], [str(self.section.pk)])
        edit_form = OperatorForm(
            data=self.operator_data('John', self.other_section.pk),
            instance=operator,
        )
        self.assertTrue(edit_form.is_valid(), edit_form.errors)
        edit_form.save()
        self.assertEqual(
            list(operator.section_links.values_list('section_id', flat=True)),
            [self.other_section.pk],
        )

    def test_admin_section_id_is_rejected_on_submission(self):
        form = OperatorForm(
            data=self.operator_data('John', self.admin_section.pk),
        )

        self.assertFalse(form.is_valid())
        self.assertIn('Invalid section selection.', form.non_field_errors())

    def test_empty_valid_section_list_is_handled(self):
        MstSection.objects.filter(
            pk__in=[self.section.pk, self.other_section.pk],
        ).delete()
        form = OperatorForm()

        self.assertEqual(form.operator_section_list, [])
        no_selection = QueryDict('', mutable=True)
        no_selection.update({'opt_name': 'John', 'designation': 'Operator'})
        submitted_form = OperatorForm(
            data=no_selection,
        )
        self.assertFalse(submitted_form.is_valid())
        self.assertIn('Select at least one section.', submitted_form.non_field_errors())


class ItemMasterUomConversionTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        cls.uom_kg = MstUom.objects.create(uom_name='Kilogram', short_name='KG')
        cls.uom_gm = MstUom.objects.create(uom_name='Gram', short_name='GM')
        cls.cat = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cls.item_type = MstItemType.objects.create(item_type_name='API', item_category=cls.cat)
        cls.user = User.objects.create_superuser('itemadmin', 'item@example.com', 'pass123')

    def test_item_creation_with_purchase_and_issued_uom(self):
        item = MstItem.objects.create(
            item_name='Paracetamol API',
            item_type=self.item_type,
            item_category=self.cat,
            uom=self.uom_kg,
            issue_uom=self.uom_gm,
            conversion_factor=1000,
        )
        self.assertEqual(item.uom, self.uom_kg)
        self.assertEqual(item.issue_uom, self.uom_gm)
        self.assertEqual(item.conversion_factor, 1000)

    def test_item_form_defaults_issue_uom_to_purchase_uom_if_omitted(self):
        form = ItemForm(data={
            'item_name': 'Aspirin Powder',
            'item_type': self.item_type.pk,
            'item_category_id': self.cat.pk,
            'uom': self.uom_kg.pk,
            'maintain_batch': 'N',
            'mfg_date': 'N',
            'exp_date': 'N',
            'last_purchase_rate': '150.00',
            'sample_qty': '0.000',
        })
        self.assertTrue(form.is_valid(), form.errors)
        item = form.save()
        self.assertEqual(item.uom, self.uom_kg)
        self.assertEqual(item.issue_uom, self.uom_kg)
        self.assertEqual(item.conversion_factor, 1)

    def test_item_form_saves_custom_issued_uom_and_conversion_factor(self):
        form = ItemForm(data={
            'item_name': 'Ibuprofen DC',
            'item_type': self.item_type.pk,
            'item_category_id': self.cat.pk,
            'uom': self.uom_kg.pk,
            'issue_uom': self.uom_gm.pk,
            'conversion_factor': '1000.0000',
            'maintain_batch': 'N',
            'mfg_date': 'N',
            'exp_date': 'N',
            'last_purchase_rate': '250.00',
            'sample_qty': '0.000',
        })
        self.assertTrue(form.is_valid(), form.errors)
        item = form.save()
        self.assertEqual(item.uom, self.uom_kg)
        self.assertEqual(item.issue_uom, self.uom_gm)
        self.assertEqual(item.conversion_factor, 1000)

    def test_item_uom_ajax_returns_issued_uom_for_bom(self):
        item = MstItem.objects.create(
            item_name='Gelatin Roll',
            item_type=self.item_type,
            item_category=self.cat,
            uom=self.uom_kg,
            issue_uom=self.uom_gm,
            conversion_factor=1000,
        )
        self.client.force_login(self.user)
        response = self.client.get(reverse('item_uom_ajax'), {'item_id': item.pk})
        self.assertEqual(response.status_code, 200)
        data = response.json()
        self.assertEqual(data['uom_id'], self.uom_gm.uom_id)
        self.assertEqual(data['uom_name'], 'GM')


class ItemSafeDeleteTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from datetime import date
        from django.contrib.auth.models import User
        from masters.models import MstCust, MstState
        from inventory.models import InventoryStock, StockDtl, StockHed
        from inventory.services import get_or_create_financial_year_for_date

        cls.user = User.objects.create_user(username='item_del_tester', password='pw')
        cls.state = MstState.objects.create(state_name='Maharashtra')
        cls.cust = MstCust.objects.create(
            cust_name='Safe Delete Cust',
            state=cls.state,
        )
        cls.fy = get_or_create_financial_year_for_date(date(2026, 5, 1))
        cls.cat = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cls.item_type = MstItemType.objects.create(item_type_name='API', item_category=cls.cat)
        cls.uom = MstUom.objects.create(uom_name='KG')
        cls.StockHed = StockHed
        cls.StockDtl = StockDtl
        cls.InventoryStock = InventoryStock

    def test_delete_item_with_zero_balance_reversed_stock_succeeds(self):
        item = MstItem.objects.create(
            item_name='Reversed PVC',
            item_type=self.item_type,
            item_category=self.cat,
            uom=self.uom,
        )
        hed = self.StockHed.objects.create(
            customer=self.cust,
            item=item,
            item_category=self.cat,
            financial_year=self.fy,
            op_date='2026-05-01',
            closing_qty=0,
            reserved_qty=0,
            is_closed=True,
        )
        self.StockDtl.objects.create(
            stock=hed,
            tran_id='INW',
            trn_type='R',
            trn_no='RM-00001',
            trn_date='2026-05-01',
            quantity=10,
            source_line_id='INW:1',
        )
        self.InventoryStock.objects.create(
            customer=self.cust,
            item=item,
            item_category=self.cat,
            qty=0,
            reserved_qty=0,
            is_closed=True,
            opened_in_fy=self.fy,
        )

        self.client.force_login(self.user)
        resp = self.client.post(reverse('item_delete', args=[item.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(MstItem.objects.filter(pk=item.pk).exists())
        self.assertFalse(self.StockHed.objects.filter(pk=hed.pk).exists())

    def test_delete_item_with_nonzero_stock_is_blocked(self):
        item = MstItem.objects.create(
            item_name='Active PVC',
            item_type=self.item_type,
            item_category=self.cat,
            uom=self.uom,
        )
        self.StockHed.objects.create(
            customer=self.cust,
            item=item,
            item_category=self.cat,
            financial_year=self.fy,
            op_date='2026-05-01',
            rcpt_qty=5,
            closing_qty=5,
            reserved_qty=0,
            is_closed=False,
        )

        self.client.force_login(self.user)
        resp = self.client.post(reverse('item_delete', args=[item.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertTrue(MstItem.objects.filter(pk=item.pk).exists())


class TestMasterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import User
        cls.user = User.objects.create_user(username='test_master_admin', password='pw', is_superuser=True)

    def test_create_edit_delete_test_master(self):
        from masters.models import MstTest

        self.client.force_login(self.user)
        resp = self.client.get(reverse('test'))
        self.assertEqual(resp.status_code, 200)

        # Requires at least one checkbox
        resp = self.client.post(reverse('test'), {'test_name': 'Assay'})
        self.assertEqual(resp.status_code, 200)
        self.assertFalse(MstTest.objects.filter(test_name='Assay').exists())

        # Create valid test
        resp = self.client.post(reverse('test'), {
            'test_name': 'Assay',
            'is_rm': 'on',
            'is_fg': 'on',
        })
        self.assertEqual(resp.status_code, 302)
        obj = MstTest.objects.get(test_name='Assay')
        self.assertTrue(obj.is_rm)
        self.assertFalse(obj.is_pm)
        self.assertTrue(obj.is_fg)

        # Edit test
        resp = self.client.post(f"{reverse('test')}?edit_pk={obj.pk}", {
            'test_name': 'Assay HPLC',
            'is_pm': 'on',
        })
        self.assertEqual(resp.status_code, 302)
        obj.refresh_from_db()
        self.assertEqual(obj.test_name, 'Assay HPLC')
        self.assertFalse(obj.is_rm)
        self.assertTrue(obj.is_pm)

        # Delete test
        resp = self.client.post(reverse('test_delete', args=[obj.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(MstTest.objects.filter(pk=obj.pk).exists())


class ProdItemTestMasterTests(TestCase):
    @classmethod
    def setUpTestData(cls):
        from django.contrib.auth.models import User
        from masters.models import MstTest

        cls.user = User.objects.create_user(username='pit_admin', password='pw', is_superuser=True)
        cls.cat_rm = MstProdCat.objects.create(prod_cat_id='RM', prod_cat_name='Raw Material')
        cls.cat_fg = MstProdCat.objects.create(prod_cat_id='FG', prod_cat_name='Finished Good')
        cls.it_type_rm = MstItemType.objects.create(item_type_name='API', item_category=cls.cat_rm)
        cls.it_type_fg = MstItemType.objects.create(item_type_name='Tablet', item_category=cls.cat_fg)
        cls.uom = MstUom.objects.create(uom_name='KG')
        cls.item = MstItem.objects.create(
            item_name='Paracetamol IP',
            item_type=cls.it_type_rm,
            item_category=cls.cat_rm,
            uom=cls.uom,
        )
        cls.prod = MstProd.objects.create(
            prod_name='Fakpar 325',
            prod_type=cls.it_type_fg,
            prod_category=cls.cat_fg,
            uom=cls.uom,
        )
        cls.test_rm = MstTest.objects.create(test_name='LOD', is_rm=True)
        cls.test_fg = MstTest.objects.create(test_name='Dissolution', is_fg=True)

    def test_create_edit_delete_prod_item_test(self):
        import json
        from masters.models import MstProdItemTestHed

        self.client.force_login(self.user)
        resp = self.client.get(reverse('prod_item_test'))
        self.assertEqual(resp.status_code, 200)

        # Create RM item test
        resp = self.client.post(reverse('prod_item_test'), {
            'category': 'RM',
            'subject_id': self.item.pk,
            'tests_json': json.dumps([{'test_id': self.test_rm.pk, 'limitation': 'NMT 0.5%'}]),
        })
        self.assertEqual(resp.status_code, 302)
        hed = MstProdItemTestHed.objects.get(item=self.item)
        self.assertEqual(hed.tests.count(), 1)
        self.assertEqual(hed.tests.first().limitation, 'NMT 0.5%')

        # Edit limitation
        resp = self.client.post(f"{reverse('prod_item_test')}?edit_pk={hed.pk}", {
            'category': 'RM',
            'subject_id': self.item.pk,
            'tests_json': json.dumps([{'test_id': self.test_rm.pk, 'limitation': 'NMT 0.3%'}]),
        })
        self.assertEqual(resp.status_code, 302)
        hed.refresh_from_db()
        self.assertEqual(hed.tests.first().limitation, 'NMT 0.3%')

        # Delete
        resp = self.client.post(reverse('prod_item_test_delete', args=[hed.pk]))
        self.assertEqual(resp.status_code, 302)
        self.assertFalse(MstProdItemTestHed.objects.filter(pk=hed.pk).exists())


