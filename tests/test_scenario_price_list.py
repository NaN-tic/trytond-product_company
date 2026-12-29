from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SHOP_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction, check_access


class TestPriceList(ScenarioTestCase):
    modules = SHOP_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Line = Model.get('product.price_list.line')
        PriceList = Model.get('product.price_list')
        Product = Model.get('product.product')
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
        category = Category(name='Accessories')
        category.save()
        local = Template(name='Local', default_uom=unit)
        local.categories.append(category)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit)
            other.save()
            other_product, = other.products

        self.assertEqual(config.context['company'], first.id)
        price_list = PriceList(name='Retail', company=second)
        line = price_list.lines.new(sequence=1, formula='5.0')
        self.assertEqual(line.company.id, second.id)
        field = Line._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual(set(products), {shared_product, other_product})
        line.product = local_product
        with self.assertRaises(DomainValidationError):
            price_list.save()
        line.product = other_product
        price_list.save()
        line, = price_list.lines
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            PriceList.write([price_list.id], {'company': first.id},
                config.context)
        target = PriceList(name='Wholesale', company=first)
        target.save()
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'price_list': target.id}, config.context)

        with config.set_context(company=second.id):
            other.companies.append(Company(first.id))
            other.save()
        remove_second = {'companies': [('remove', [second.id])]}
        with self.assertRaises(AccessError):
            Template.write([other.id], remove_second, config.context)
        Line.write([line.id], {'product': shared_product.id}, config.context)
        Template.write([other.id], remove_second, config.context)

        price_list.reload()
        price_list.lines.new(sequence=2, category=category, formula='7.0')
        price_list.lines.new(sequence=3, formula='9.0')
        price_list.save()
        price_list.company = first
        price_list.save()
        self.assertEqual(Line(line.id).company.id, first.id)
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            PriceList = Pool().get('product.price_list')
            Product = Pool().get('product.product')
            tariff = PriceList(price_list.id)
            for variant, price in [
                    (shared_product, 5), (local_product, 7),
                    (other_product, 9)]:
                product = Product(variant.id)
                self.assertEqual(tariff.compute(
                        product, 1, product.default_uom), Decimal(price))

        self._check_template_values(config, shared, first, second)

    def _check_template_values(self, config, shared, first, second):
        Template = Model.get('product.template')
        # Set the general values independently of the user's company.
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            template = Pool().get('product.template')(shared.id)
            template.set_multivalue('cost_price_method', 'average',
                company=None)
            template.set_multivalue('special_price', Decimal(100),
                company=None)

        template = Template(shared.id)
        template.cost_price_method = 'fixed'
        template.special_price = Decimal(80)
        template.save()
        self.assertEqual(template.cost_price_method, 'fixed')
        self.assertEqual(template.special_price, Decimal(80))
        with config.set_context(company=second.id):
            template = Template(shared.id)
            self.assertEqual(template.cost_price_method, 'average')
            self.assertEqual(template.special_price, Decimal(100))
            template.cost_price_method = 'fixed'
            template.special_price = Decimal(90)
            template.save()

        domain = [('template', '=', shared.id)]
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            Method = Pool().get('product.cost_price_method')
            Price = Pool().get('product.special_price')
            for Value in [Method, Price]:
                self.assertEqual({r.company.id if r.company else None
                        for r in Value.search(domain)}, {first.id, None})

        Template.write([shared.id], {
                'companies': [('add', [first.id])],
                }, config.context)
        with config.set_context(company=second.id):
            with Transaction().start(config.database_name, config.user,
                    context=config.context), check_access():
                for Value in [Method, Price]:
                    self.assertFalse(Value.search(domain))

        for Value, values in [
                (Method, {'cost_price_method': 'average'}),
                (Price, {'special_price': Decimal(99)})]:
            with self.subTest(model=Value.__name__):
                with self.assertRaises(DomainValidationError):
                    with Transaction().start(config.database_name,
                            config.user, context=config.context):
                        row, = Value.search(domain + [
                                ('company', '=', second.id)])
                        Value.write([row], values)

        Template.write([shared.id], {
                'companies': [('add', [second.id])],
                }, config.context)
        with config.set_context(company=second.id):
            template = Template(shared.id)
            self.assertEqual(template.cost_price_method, 'fixed')
            self.assertEqual(template.special_price, Decimal(90))
