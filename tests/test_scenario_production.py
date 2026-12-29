from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SUPPLY_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestProduction(ScenarioTestCase):
    modules = SUPPLY_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        BOM = Model.get('production.bom')
        Company = Model.get('company.company')
        Move = Model.get('stock.move')
        Product = Model.get('product.product')
        Production = Model.get('production')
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
        local = Template(name='Local', default_uom=unit, producible=True)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit, producible=True)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit, producible=True)
            other.save()
            other_product, = other.products

        self.assertEqual(config.context['company'], first.id)
        production = Production(company=second, quantity=1)
        field = Production._fields['product']
        decoder = PYSONDecoder(production._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})
        production.product = local_product
        with self.assertRaises(DomainValidationError):
            production.save()
        production.product = other_product
        production.save()
        with self.assertRaises(DomainValidationError):
            Production.write([production.id], {'company': first.id},
                config.context)

        # A draft can already use the product before any moves exist.
        self.assertFalse(production.inputs)
        self.assertFalse(production.outputs)
        remove_second = {'companies': [('remove', [second.id])]}
        with config.set_context(company=second.id):
            with self.assertRaises(AccessError):
                Template.write([other.id], remove_second, config.context)
            self.assertEqual([c.id for c in Template(other.id).companies],
                [second.id])

        common = BOM(name='Shared')
        common.companies.pop()
        common.outputs.new(product=shared_product, quantity=1)
        common.save()
        local_bom = BOM(name='Local')
        local_bom.outputs.new(product=shared_product, quantity=1)
        local_bom.save()
        with config.set_context(company=second.id):
            other_bom = BOM(name='Other')
            other_bom.inputs.new(product=other_product, quantity=1)
            other_bom.outputs.new(product=shared_product, quantity=1)
            other_bom.save()

        production.product = shared_product
        production.save()
        field = Production._fields['bom']
        decoder = PYSONDecoder(production._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            boms = BOM.find(decoder.decode(field['domain']))
            self.assertEqual({b.id for b in boms}, {common.id, other_bom.id})
        with self.assertRaises(DomainValidationError):
            Production.write([production.id], {'bom': local_bom.id},
                config.context)
        production.bom = other_bom
        production.save()
        input_, = production.inputs
        output, = production.outputs
        self.assertEqual(input_.company.id, second.id)
        self.assertEqual(output.company.id, second.id)

        manual = Production(company=second)
        incoming = manual.inputs.new(product=other_product, quantity=1)
        outgoing = manual.outputs.new(product=shared_product, quantity=1)
        self.assertEqual(incoming.company.id, second.id)
        self.assertEqual(outgoing.company.id, second.id)
        outgoing.unit_price = Decimal(0)
        manual.save()
        incoming, = manual.inputs
        outgoing, = manual.outputs
        for move in [incoming, outgoing]:
            with self.assertRaises(DomainValidationError):
                Move.write([move.id], {'product': local_product.id},
                    config.context)
        with self.assertRaises(DomainValidationError):
            Production.write([manual.id], {'company': first.id},
                config.context)

        self._check_outsourcing(config, first, second, common, shared_product)

    def _check_outsourcing(self, config, first, second, bom, product):
        BOM = Model.get('production.bom')
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Party = Model.get('party.party')
        Product = Model.get('product.product')
        ProductSupplier = Model.get('purchase.product_supplier')
        Production = Model.get('production')
        Routing = Model.get('production.routing')
        Template = Model.get('product.template')

        supplier = Party(name='Subcontractor')
        supplier.save()
        category = Category(name='Services', accounting=True)
        category.save()
        values = {
            'default_uom': product.default_uom, 'type': 'service',
            'purchasable': True, 'account_category': category,
            }
        local = Template(name='First service', **values)
        local.save()
        shared = Template(name='Shared service', **values)
        shared.companies.pop()
        shared.save()
        service, = shared.products
        first_ref = ProductSupplier(template=shared, party=supplier)
        first_ref.save()
        with config.set_context(company=second.id):
            second_ref = ProductSupplier(template=shared, party=supplier)
            second_ref.prices.new(unit_price=Decimal('12'))
            second_ref.save()

        local_route = Routing(name='First', supplier=supplier)
        local_route.supplier_service = service
        self.assertEqual(local_route.supplier_service_supplier, first_ref)
        local_route.boms.append(BOM(bom.id))
        local_route.save()
        with self.assertRaises(DomainValidationError):
            Routing.write([local_route.id],
                {'supplier_service_supplier': second_ref.id}, config.context)
        add_second = {'companies': [('add', [second.id])]}
        with self.assertRaises(DomainValidationError):
            Routing.write([local_route.id], add_second, config.context)
        with self.assertRaises(DomainValidationError):
            ProductSupplier.write([first_ref.id], {'company': second.id},
                config.context)

        for both in [True, False]:
            with self.subTest(both=both):
                route = Routing(name='Multiple' if both else 'Shared',
                    supplier=supplier)
                if both:
                    route.companies.append(Company(second.id))
                else:
                    route.companies.pop()
                    shared_route = route
                field = Routing._fields['supplier_service']
                decoder = PYSONDecoder(route._get_eval())
                with config.set_context(decoder.decode(field['context'])):
                    services = Product.find(decoder.decode(field['domain']))
                    self.assertEqual(services, [service])
                route.supplier_service = service
                self.assertIsNone(route.supplier_service_supplier)
                route.boms.append(BOM(bom.id))
                route.save()
                with self.assertRaises(DomainValidationError):
                    Routing.write([route.id], {
                            'supplier_service_supplier': first_ref.id,
                            }, config.context)
                with self.assertRaises(DomainValidationError):
                    Routing.write([route.id], {
                            'supplier_service': local.products[0].id,
                            }, config.context)

        with self.assertRaises(DomainValidationError):
            Template.write([shared.id],
                {'companies': [('add', [first.id, second.id])]},
                config.context)

        with config.set_context(company=second.id):
            other = Routing(name='Second', supplier=supplier)
            other.supplier_service = service
            self.assertEqual(other.supplier_service_supplier, second_ref)
            other.boms.append(BOM(bom.id))
            other.save()

        # Select a routing for the second company while the first is active.
        production = Production(company=second, product=product, quantity=1)
        production.bom = bom
        field = Production._fields['routing']
        decoder = PYSONDecoder(production._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            routings = Routing.find(decoder.decode(field['domain']))
            self.assertIn(other, routings)
            self.assertNotIn(local_route, routings)
        production.routing = local_route
        with self.assertRaises(DomainValidationError):
            production.save()
        production.routing = shared_route
        production.save()
        with self.assertRaises(DomainValidationError):
            Routing.write([shared_route.id],
                {'companies': [('add', [first.id])]}, config.context)
        production.routing = other
        production.save()
        with self.assertRaises(DomainValidationError):
            Production.write([production.id], {'company': first.id},
                config.context)
        production.click('wait')
        line, = production.purchase_lines
        self.assertEqual(line.purchase.company, second)
        self.assertEqual(line.product, service)
        self.assertEqual(line.product_supplier, second_ref)
