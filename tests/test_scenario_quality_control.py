from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    STOCK_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestQualityControl(ScenarioTestCase):
    modules = STOCK_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Control = Model.get('quality.control')
        Party = Model.get('party.party')
        Product = Model.get('product.product')
        Shipment = Model.get('stock.shipment.in')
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
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.categories.append(category)
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit)
            other.save()
            other_product, = other.products

        self.assertEqual(config.context['company'], first.id)
        control = Control(name='Specific')
        control.points.new(string='Check', type_='boolean')
        field = Control._fields['product']
        for company, expected in [
                (first, {local_product, shared_product}),
                (second, {other_product, shared_product}),
                (None, {shared_product})]:
            control.company = company
            decoder = PYSONDecoder(dict(
                    control._get_eval(), context=config.context))
            with config.set_context(decoder.decode(field['context'])):
                products = Product.find(decoder.decode(field['domain']))
                self.assertEqual(set(products), expected)

        control.product = local_product
        with self.assertRaises(DomainValidationError):
            control.save()
        control.company = second
        with self.assertRaises(DomainValidationError):
            control.save()
        control.product = other_product
        control.save()
        for company_id in [first.id, None]:
            with self.assertRaises(DomainValidationError):
                Control.write([control.id], {'company': company_id},
                    config.context)
        with config.set_context(company=second.id):
            other.companies.append(Company(first.id))
            other.save()
        with self.assertRaises(DomainValidationError):
            Template.write([other.id], {
                    'companies': [('remove', [second.id])],
                    }, config.context)

        common = Control(name='Shared product', product=shared_product)
        general = Control(name='General')
        by_category = Control(name='Category', product_category=category)
        other_control = Control(name='Other company', company=second,
            product=shared_product)
        for check in [common, general, by_category, other_control]:
            check.operations = ['stock.shipment.in:receive']
            check.points.new(string='Check', type_='boolean')
            check.save()
        with self.assertRaises(DomainValidationError):
            Template.write([shared.id], {
                    'companies': [('add', [first.id, second.id])],
                    }, config.context)

        supplier = Party(name='Supplier')
        supplier.save()
        shipment = Shipment(supplier=supplier)
        move = shipment.incoming_moves.new()
        move.from_location = shipment.supplier_location
        move.to_location = shipment.warehouse_input
        move.product = shared_product
        move.quantity = 1
        move.unit_price = Decimal('5')
        move.currency = shipment.company.currency
        shipment.save()
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            Control = Pool().get('quality.control')
            Shipment = Pool().get('stock.shipment.in')
            inspections = Control.get_inspections(
                [Shipment(shipment.id)], 'receive')
            self.assertEqual({i.control.id for i in inspections},
                {common.id, general.id, by_category.id})
