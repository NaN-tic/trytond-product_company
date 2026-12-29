from decimal import Decimal

from proteus import Model
from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    CATALOG_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction, check_access


class TestCatalog(ScenarioTestCase):
    modules = CATALOG_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        Identifier = Model.get('product.identifier')
        User = Model.get('res.user')
        Group = Model.get('res.group')
        Uom = Model.get('product.uom')
        first, second = Company.find([], order=[('id', 'ASC')])
        unit, = Uom.find([('name', '=', 'Unit')])
        template = Template(name='Catalog product', default_uom=unit)
        template.save()
        product, = template.products
        identifier = Identifier(product=product, code='CATALOG')
        identifier.save()
        admin = User(config.user)
        editor = User(name='Catalog editor', login='catalog', company=first)
        editor.companies.append(Company(first.id))
        group, = Group.find([('name', '=', 'Product Administration')])
        editor.groups.append(group)
        editor.save()
        set_user(editor)
        self.assertTrue(Template.find([('id', '=', template.id)]))
        self.assertTrue(Product.find([('id', '=', product.id)]))
        self.assertTrue(Identifier.find([('id', '=', identifier.id)]))
        template = Template(template.id)
        template.companies.pop()
        with self.assertRaises(UserError):
            template.save()
        set_user(admin)
        template = Template(template.id)
        self.assertEqual([c.id for c in template.companies], [first.id])
        template.companies.pop()
        template.save()
        self.assertFalse(Template(template.id).companies)
        Template.delete([template])
        self.assertFalse(Product.find([('id', '=', product.id)]))
        self.assertFalse(Identifier.find([('id', '=', identifier.id)]))

        # A second company can see shared and explicitly assigned products.
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.company_filter = 'all'
        admin.save()
        set_user(admin)

        local = Template(name='Local', default_uom=unit)
        local.save()
        both = Template(name='Both', default_uom=unit)
        both.companies.append(Company(second.id))
        both.save()
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()

        for companies, available in [
                ([], {shared.id}),
                ([first.id], {local.id, both.id, shared.id}),
                ([first.id, second.id], {both.id, shared.id}),
                ]:
            with config.set_context(required_companies=companies):
                matches = Template.find([
                        ('available_for_companies', '=', True)])
                self.assertEqual({t.id for t in matches}, available)
                for template in Template.find([]):
                    self.assertTrue(template.current_company)
                    self.assertEqual(template.available_for_companies,
                        template.id in available)

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        self.assertEqual({t.id for t in Template.find([])},
            {both.id, shared.id})
        # An internal read can see a template with no visible assignments.
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            StoredTemplate = Pool().get('product.template')
            self.assertFalse(StoredTemplate(local.id).companies)
            self.assertFalse(StoredTemplate(local.id).current_company)
            self.assertTrue(StoredTemplate(shared.id).current_company)
            self.assertTrue(StoredTemplate(both.id).current_company)
            hidden, = StoredTemplate.search([
                    ('current_company', '=', False)])
            self.assertEqual(hidden.id, local.id)

        set_user(admin)
        self._check_prices(config, both, first, second)
        self._check_raw_variants(config, unit, first, second)

    def _check_prices(self, config, template, first, second):
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        variant, = template.products
        prices = {}
        for company, base, sale, cost in [
                (first, Decimal(100), Decimal(105), Decimal(60)),
                (second, Decimal(120), Decimal(125), Decimal(75))]:
            with config.set_context(company=company.id):
                current = Template(template.id)
                current.list_price = base
                current.save()
                product = Product(variant.id)
                self.assertEqual(product.list_price_used, base)
                product.list_price = sale
                product.cost_price = cost
                product.save()
                self.assertEqual(product.list_price_used, sale)
                self.assertEqual(product.cost_price, cost)

                # The value models have no Proteus read interface.
                with Transaction().start(config.database_name, config.user,
                        context=config.context), check_access():
                    ListPrice = Pool().get('product.list_price')
                    CostPrice = Pool().get('product.cost_price')
                    rows = ListPrice.search([('template', '=', template.id)])
                    self.assertEqual({r.list_price for r in rows},
                        {base, sale})
                    row, = CostPrice.search([('product', '=', variant.id)])
                    self.assertEqual(row.cost_price, cost)
                    prices[company.id] = [
                        (ListPrice, 'list_price', [r.id for r in rows]),
                        (CostPrice, 'cost_price', [row.id]),
                        ]

        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            for Price, field, ids in prices[second.id]:
                with self.assertRaises(AccessError):
                    Price.read(ids, [field])

        Template.write([template.id], {
                'companies': [('remove', [second.id])],
                }, config.context)
        self.assertEqual(Template(template.id).list_price, Decimal(100))
        self.assertEqual(Product(variant.id).list_price_used, Decimal(105))
        self.assertEqual(Product(variant.id).cost_price, Decimal(60))
        with config.set_context(company=second.id):
            with Transaction().start(config.database_name, config.user,
                    context=config.context), check_access():
                for Price, field, ids in prices[second.id]:
                    self.assertFalse(Price.search([('id', 'in', ids)]))
                    with self.assertRaises(AccessError):
                        Price.read(ids, [field])

        # Internal writes must use the price's company even from company A.
        for company, field_values in [
                (first, {'company': second.id}),
                (second, None)]:
            for Price, field, ids in prices[company.id]:
                values = field_values or {field: Decimal(999)}
                with self.subTest(model=Price.__name__, values=values):
                    with self.assertRaises(DomainValidationError):
                        with Transaction().start(config.database_name,
                                config.user, context=config.context):
                            Price.write(Price.browse(ids), values)

        Template.write([template.id], {
                'companies': [('add', [second.id])],
                }, config.context)
        with config.set_context(company=second.id):
            self.assertEqual(Template(template.id).list_price, Decimal(120))
            self.assertEqual(Product(variant.id).list_price_used, Decimal(125))
            self.assertEqual(Product(variant.id).cost_price, Decimal(75))

    def _check_raw_variants(self, config, unit, first, second):
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        template = Template(name='Paired variants', default_uom=unit,
            has_raw_products=True)
        template.save()
        main = Product(template=template)
        main.save()
        template.reload()
        raw, = template.raw_products
        self.assertEqual(list(template.main_products), [main])
        self.assertEqual(raw.template, template)
        self.assertEqual(raw.main_product, main)
        self.assertEqual(Product(main.id).raw_product, raw)

        # The One2One relation has no Proteus read interface.
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            Link = Pool().get('product.product-product.raw_product')
            link, = Link.search([])
            self.assertEqual(link.product.id, main.id)
            self.assertEqual(link.raw_product.id, raw.id)

        variants = [('template', '=', template.id)]
        with config.set_context(company=second.id):
            self.assertFalse(Product.find(variants))
            with Transaction().start(config.database_name, config.user,
                    context=config.context), check_access():
                self.assertFalse(Link.search([]))
                with self.assertRaises(AccessError):
                    Link.read([link.id], ['product', 'raw_product'])

        # Both explicit assignment and sharing expose the same pair.
        for action, companies in [
                ('add', [second.id]), ('remove', [first.id, second.id])]:
            Template.write([template.id], {
                    'companies': [(action, companies)],
                    }, config.context)
            with config.set_context(company=second.id):
                self.assertEqual(set(Product.find(variants)), {main, raw})
                self.assertEqual(Product(main.id).raw_product, raw)
                self.assertEqual(Product(raw.id).main_product, main)
                with Transaction().start(config.database_name, config.user,
                        context=config.context), check_access():
                    visible, = Link.search([])
                    self.assertEqual(visible.id, link.id)

        with self.assertRaises(UserError):
            Product.delete([Product(raw.id)])
        Product.delete([Product(main.id)])
        self.assertFalse(Product.find(variants))
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            self.assertFalse(Link.search([]))
