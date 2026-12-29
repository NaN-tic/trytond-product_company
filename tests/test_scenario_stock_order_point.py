from proteus import Model, Wizard
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SUPPLY_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestStockOrderPoint(ScenarioTestCase):
    modules = SUPPLY_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Location = Model.get('stock.location')
        OrderPoint = Model.get('stock.order_point')
        Product = Model.get('product.product')
        Request = Model.get('purchase.request')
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
        storage, = Location.find([('code', '=', 'STO')])
        local = Template(name='Local', default_uom=unit,
            purchasable=True, producible=True)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit, purchasable=True)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit, purchasable=True)
            other.save()
            other_product, = other.products
            made = Template(name='Made', default_uom=unit, producible=True)
            made.save()
            made_product, = made.products

        self.assertEqual(config.context['company'], first.id)
        point = OrderPoint(company=second, type='purchase',
            min_quantity=1, target_quantity=5)
        field = OrderPoint._fields['product']
        decoder = PYSONDecoder(point._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})

        point.product = local_product
        with self.assertRaises(DomainValidationError):
            point.save()
        point.product = other_product
        point.save()
        with self.assertRaises(DomainValidationError):
            OrderPoint.write([point.id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            OrderPoint.write([point.id], {'company': first.id}, config.context)

        with config.set_context(company=second.id):
            Wizard('stock.supply').execute('create_')
            request, = Request.find([('origin', '=', str(point))])
            self.assertEqual(request.company.id, second.id)
            self.assertEqual(request.product.id, other_product.id)
            self.assertEqual(request.quantity, 5)

        production = OrderPoint(company=second, type='production',
            min_quantity=1, target_quantity=5)
        decoder = PYSONDecoder(production._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual([p.id for p in products], [made_product.id])
        production.product = made_product
        production.save()

        internal = OrderPoint(company=second, type='internal',
            location=storage, product=shared_product, target_quantity=0)
        internal.save()
        internal.company = first
        internal.save()

        # Only the company using this template must be protected.
        local.companies.append(Company(second.id))
        local.save()
        internal.product = local_product
        internal.save()
        remove_first = {'companies': [('remove', [first.id])]}
        with self.assertRaises(AccessError):
            Template.write([local.id], remove_first, config.context)
        self.assertEqual({c.id for c in Template(local.id).companies},
            {first.id, second.id})
        Template.write([local.id], {'companies': [('remove', [second.id])]},
            config.context)
        self.assertEqual([c.id for c in Template(local.id).companies],
            [first.id])
        OrderPoint.delete([internal])
        Template.write([local.id], remove_first, config.context)
        self.assertFalse(Template(local.id).companies)
