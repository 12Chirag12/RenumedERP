import os
import sys

sys.path.insert(0, os.path.dirname(os.path.dirname(os.path.abspath(__file__))))
os.environ['DJANGO_SETTINGS_MODULE'] = 'backend.settings'
import django
django.setup()

from masters.models import MstCust, MstProd, MstPkgStyle, FinancialYear, MstCustProd

print("=== PRODUCTS & THEIR TYPES ===")
for p in MstProd.objects.select_related('prod_type').all()[:10]:
    print(f"  Prod: '{p.prod_name}', prod_type_id={p.prod_type_id}, type_name='{p.prod_type.item_type_name}'")

print("\n=== PACKING STYLES & THEIR TYPES ===")
for ps in MstPkgStyle.objects.select_related('pkg_type').all()[:10]:
    print(f"  Pkg: '{ps.pkg_style_name}', pkg_type_id={ps.pkg_type_id}, type_name='{ps.pkg_type.item_type_name}'")
