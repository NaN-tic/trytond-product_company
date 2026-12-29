import datetime
from decimal import Decimal

from proteus import Model, Wizard
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    TRADE_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestStockMove(ScenarioTestCase):
    modules = TRADE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Location = Model.get('stock.location')
        Move = Model.get('stock.move')
        Shipment = Model.get('stock.shipment.internal')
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
        storage, = Location.find([('code', '=', 'STO')])
        output, = Location.find([('code', '=', 'OUT')])
        local = Template(name='Local', default_uom=unit)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit,
                salable=True, purchasable=True, producible=True)
            other.save()
            other_product, = other.products

        # The move company differs from the active company.
        self.assertEqual(config.context['company'], first.id)
        move = Move(company=second, from_location=storage, to_location=output,
            quantity=1)
        field = Move._fields['product']
        decoder = PYSONDecoder(move._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {shared_product.id, other_product.id})

        values = {
            'company': second.id, 'from_location': storage.id,
            'to_location': output.id, 'unit': unit.id, 'quantity': 1,
            'product': local_product.id,
            }
        with self.assertRaises(DomainValidationError):
            Move.create([values], config.context)
        values['product'] = other_product.id
        move_id, = Move.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Move.write([move_id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Move.write([move_id], {'company': first.id}, config.context)
        Move.write([move_id], {'product': shared_product.id}, config.context)
        Move.write([move_id], {'company': first.id}, config.context)
        self.assertEqual(Move(move_id).company.id, first.id)

        shipment = Shipment(company=second, from_location=storage,
            to_location=output)
        shipment.moves.new(company=second, from_location=storage,
            to_location=output, product=other_product, quantity=1)
        shipment.save()
        transfer, = shipment.moves
        self.assertEqual(transfer.product.id, other_product.id)
        self.assertEqual(transfer.company.id, second.id)

        # Generate moves from order lines with the first company active.
        Party = Model.get('party.party')
        Sale = Model.get('sale.sale')
        Purchase = Model.get('purchase.purchase')
        party = Party(name='Customer and supplier')
        party.save()
        sale = Sale(company=second, party=party, shipment_method='order')
        purchase = Purchase(company=second, party=party)
        for order in [sale, purchase]:
            line = order.lines.new(product=other_product, quantity=1)
            line.unit_price = Decimal('10')
            order.save()
        sale_line, = sale.lines
        purchase_line, = purchase.lines
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            SaleLine = Pool().get('sale.line')
            PurchaseLine = Pool().get('purchase.line')
            outgoing = SaleLine(sale_line.id).get_move('out')
            incoming = PurchaseLine(purchase_line.id).get_move('in')
            Pool().get('stock.move').save([outgoing, incoming])
        for generated in [outgoing, incoming]:
            self.assertEqual(Move(generated.id).company.id, second.id)
            self.assertEqual(Move(generated.id).product.id, other_product.id)

        BOM = Model.get('production.bom')
        Production = Model.get('production')
        with config.set_context(company=second.id):
            bom = BOM(name='Assembly')
            bom.inputs.new(product=shared_product, quantity=2)
            bom.outputs.new(product=other_product, quantity=1)
            bom.save()
            production = Production(product=other_product, bom=bom, quantity=1)
            production.save()
            component, = production.inputs
            finished, = production.outputs
            self.assertEqual(component.product.id, shared_product.id)
            self.assertEqual(finished.product.id, other_product.id)
            for generated in [component, finished]:
                self.assertEqual(generated.company.id, second.id)

        self._check_cost_revisions(config, second, unit, local, other)

    def _check_cost_revisions(self, config, second, unit, local, other):
        Company = Model.get('company.company')
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        Revision = Model.get('product.cost_price.revision')

        template = Template(name='Cost revisions', default_uom=unit,
            cost_price_method='average')
        template.companies.append(Company(second.id))
        template.products.new()
        template.save()
        variant, sibling = template.products
        modify = Wizard('product.modify_cost_price', [template])
        modify.form.cost_price = 'cost_price + 10'
        modify.execute('modify')
        domain = [('template', '=', template.id)]
        first_revision, = Revision.find(domain)
        self.assertIsNone(first_revision.product)
        self.assertEqual(Product(variant.id).cost_price, Decimal(10))

        with config.set_context(company=second.id):
            current = Template(template.id)
            current.cost_price_method = 'average'
            current.save()
            self.assertFalse(Revision.find(domain))
            with self.assertRaises(AccessError):
                Revision.read([first_revision.id], ['cost_price'],
                    config.context)
            for record, amount in [(current, 20), (Product(variant.id), 5)]:
                modify = Wizard('product.modify_cost_price', [record])
                modify.form.cost_price = f'cost_price + {amount}'
                modify.execute('modify')
            general, specific = Revision.find(domain, order=[('id', 'ASC')])
            previous_date = general.date - datetime.timedelta(days=1)
            self.assertIsNone(general.product)
            self.assertEqual(specific.product.id, variant.id)
            self.assertEqual(Product(variant.id).cost_price, Decimal(25))
            self.assertEqual(Product(sibling.id).cost_price, Decimal(20))

        self.assertEqual(Revision.find(domain), [first_revision])
        self.assertEqual(Product(variant.id).cost_price, Decimal(10))
        Template.write([template.id], {
                'companies': [('remove', [second.id])],
                }, config.context)
        with config.set_context(company=second.id):
            self.assertFalse(Revision.find(domain))
            with self.assertRaises(AccessError):
                Revision.read([general.id, specific.id], ['cost_price'],
                    config.context)

        # Internal writes must validate against the revision's own company.
        for revision, values in [
                (general, {'template': local.id}),
                (first_revision, {'template': other.id}),
                (first_revision, {'company': second.id}),
                (specific, {'cost_price': 'cost_price + 99'}),
                (general, {'date': previous_date})]:
            with self.subTest(values=values):
                with self.assertRaises(DomainValidationError):
                    with Transaction().start(config.database_name,
                            config.user, context=config.context):
                        StoredRevision = Pool().get(
                            'product.cost_price.revision')
                        StoredRevision.write([StoredRevision(revision.id)],
                            values)

        Template.write([template.id], {
                'companies': [('add', [second.id])],
                }, config.context)
        with config.set_context(company=second.id):
            self.assertEqual(set(Revision.find(domain)), {general, specific})
            Revision.write([specific.id], {'cost_price': 'cost_price + 7'},
                config.context)
            recompute = Wizard('product.recompute_cost_price',
                [Template(template.id)])
            recompute.execute('recompute')
            self.assertEqual(Product(variant.id).cost_price, Decimal(27))
            self.assertEqual(Product(sibling.id).cost_price, Decimal(20))
        self.assertEqual(Product(variant.id).cost_price, Decimal(10))
