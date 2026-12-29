from decimal import Decimal

from proteus import Model, Wizard
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    UPGRADE_PRICE_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestPriceListCacheInstall(ScenarioTestCase):
    modules = UPGRADE_PRICE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company)
        PriceList = Model.get('product.price_list')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        unit, = Uom.find([('name', '=', 'Unit')])
        template = Template(name='Existing', default_uom=unit)
        template.save()
        product, = template.products
        retail = PriceList(name='Retail')
        retail.lines.new(formula='10.0')
        retail.save()
        wholesale = PriceList(name='Wholesale')
        wholesale.lines.new(formula='20.0')
        wholesale.save()
        with Transaction().start(config.database_name, 0):
            Pool().get('product.price_list').fill_cache()
            Cache = Pool().get('product.price_list.cache')
            before = {c.id: c.raw_unit_prices for c in Cache.search([])}
            self.assertEqual(len(before), 2)

        # A changed formula makes a premature recalculation observable.
        retail.lines[0].formula = '11.0'
        retail.save()
        Module = Model.get('ir.module')
        module, = Module.find([('name', '=', 'product_company')])
        Module.click([module], 'activate')
        Wizard('ir.module.activate_upgrade').execute('upgrade')
        Model.reset()
        set_user(config.user)
        with Transaction().start(config.database_name, 0):
            Cache = Pool().get('product.price_list.cache')
            Tariff = Pool().get('product.price_list')
            Product = Pool().get('product.product')
            self.assertEqual(
                {c.id: c.raw_unit_prices for c in Cache.search([])}, before)
            Tariff(retail.id).fill_cache()
            cached = Cache.get(Tariff(retail.id), Product(product.id))
            self.assertEqual(cached.unit_prices[0][1], Decimal('11'))

        # Simulate stale entries created before company filtering was enabled.
        Company = Model.get('company.company')
        first, = Company.find([])
        create_company()
        second, = Company.find([('id', '!=', first.id)])
        with Transaction().start(config.database_name, 0):
            Relation = Pool().get('product.template-company')
            Relation.create([{'template': template.id, 'company': second.id}])
        with Transaction().start(config.database_name, 0):
            Tariff.fill_cache(price_lists=[], products=[Product(product.id)])
            Tariff.fill_cache(products=[])
            self.assertEqual(Cache.search([], count=True), 2)
            Tariff(retail.id).fill_cache(products=[Product(product.id)])
            remaining, = Cache.search([])
            self.assertEqual(remaining.price_list.id, wholesale.id)
            Tariff.fill_cache()
            self.assertFalse(Cache.search([]))
