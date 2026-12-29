from decimal import Decimal

from proteus import Model
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    CATALOG_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestPriceListCache(ScenarioTestCase):
    modules = CATALOG_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        PriceList = Model.get('product.price_list')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.company_filter = 'all'
        admin.save()
        set_user(admin)

        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='Local', default_uom=unit)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.products.new()
        shared.save()
        variant, extra = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit)
            other.save()
            other_product, = other.products

        retail = PriceList(name='Retail', company=first)
        retail.lines.new(formula='10.0')
        retail.save()
        wholesale = PriceList(name='Wholesale', company=second)
        wholesale.lines.new(formula='20.0')
        wholesale.save()

        # A scheduled run without a company must filter even as root.
        with Transaction().start(config.database_name, 0):
            Tariff = Pool().get('product.price_list')
            Cache = Pool().get('product.price_list.cache')
            Product = Pool().get('product.product')
            Tariff.fill_cache()
            entries = Cache.search([])
            self.assertEqual(len(entries), 6)
            self.assertEqual({(c.price_list.id, c.product.id)
                    for c in entries}, {
                    (retail.id, local_product.id), (retail.id, variant.id),
                    (retail.id, extra.id), (wholesale.id, other_product.id),
                    (wholesale.id, variant.id), (wholesale.id, extra.id),
                    })
            wholesale_ids = {c.id for c in entries
                if c.price_list.id == wholesale.id}

        retail.lines[0].formula = '11.0'
        retail.save()
        with Transaction().start(config.database_name, 0,
                context={'company': first.id}):
            Tariff.fill_cache()
            self.assertEqual({c.id for c in Cache.search([
                            ('price_list', '=', wholesale.id)])},
                wholesale_ids)
            cached = Cache.get(Tariff(retail.id), Product(variant.id))
            self.assertEqual(cached.unit_prices[0][1], Decimal('11'))

        # An explicit list takes precedence over the active company.
        wholesale.lines[0].formula = '21.0'
        wholesale.save()
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            target = Tariff(wholesale.id)
            target.fill_cache(products=[
                    Product(variant.id), Product(local_product.id)])
            self.assertEqual(Cache.search([], count=True), 6)
            self.assertIsNone(Cache.get(target, Product(local_product.id)))
            self.assertEqual(Cache.get(target, Product(variant.id)
                    ).unit_prices[0][1], Decimal('21'))
            self.assertEqual(Cache.get(target, Product(extra.id)
                    ).unit_prices[0][1], Decimal('20'))

        shared.companies.append(Company(first.id))
        shared.save()
        with Transaction().start(config.database_name, 0):
            self.assertEqual({c.product.id for c in Cache.search([])},
                {local_product.id, other_product.id})
            product = Product(variant.id)
            self.assertEqual(Tariff(retail.id).compute(
                    product, 1, product.default_uom), Decimal('11'))
            Tariff.fill_cache(products=[product, Product(extra.id)])
            self.assertEqual(Cache.search([], count=True), 4)

        retail.company = second
        retail.save()
        with Transaction().start(config.database_name, 0):
            remaining, = Cache.search([])
            self.assertEqual(remaining.price_list.id, wholesale.id)
            Tariff(retail.id).fill_cache()
            self.assertEqual({c.product.id for c in Cache.search([])},
                {other_product.id})
