import datetime as dt
from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SALE_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestSaleRental(ScenarioTestCase):
    modules = SALE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Party = Model.get('party.party')
        Product = Model.get('product.product')
        Price = Model.get('product.rental.price')
        Rental = Model.get('sale.rental')
        Line = Model.get('sale.rental.line')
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
        hour, = Uom.find([('name', '=', 'Hour')])
        local = Template(name='Local', type='assets', default_uom=unit,
            rentable=True, rental_unit=hour)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', type='service', default_uom=unit,
            rentable=True, rental_unit=hour)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', type='assets', default_uom=unit,
                rentable=True, rental_unit=hour)
            other.save()
            other_product, = other.products
            Template(name='Not rentable', type='assets',
                default_uom=unit).save()

        customer = Party(name='Customer')
        customer.save()
        rental = Rental(company=second, party=customer)
        rental.save()
        self.assertEqual(config.context['company'], first.id)
        line = rental.lines.new()
        field = Line._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})

        tomorrow = dt.date.today() + dt.timedelta(days=1)
        start = dt.datetime.combine(tomorrow, dt.time(9))
        values = {
            'rental': rental.id, 'product': local_product.id,
            'quantity': 1, 'unit': unit.id,
            'unit_price': Decimal('10'), 'unit_price_unit': hour.id,
            'planned_start': start,
            'planned_end': start + dt.timedelta(hours=2),
            }
        with self.assertRaises(DomainValidationError):
            Line.create([values], config.context)
        values['product'] = other_product.id
        line_id, = Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Rental.write([rental.id], {'company': first.id}, config.context)
        self.assertEqual(Rental(rental.id).company.id, second.id)

        rental = Rental(rental.id)
        rental.click('quote')
        self.assertEqual(rental.state, 'quotation')
        outgoing, = rental.outgoing_moves
        incoming, = rental.incoming_moves
        for move in [outgoing, incoming]:
            self.assertEqual(move.company.id, second.id)
            self.assertEqual(move.product.id, other_product.id)

        draft = Rental(company=second, party=customer)
        draft.save()
        values.update(rental=draft.id, product=shared_product.id)
        shared_line_id, = Line.create([values], config.context)
        Rental.write([draft.id], {'company': first.id}, config.context)
        self.assertEqual(Line(shared_line_id).company.id, first.id)

        # Only the active company's prices are visible with the All filter.
        duration = dt.timedelta(hours=1)
        prices = {}
        domain = [('template', '=', shared.id)]
        for company, amount in [(first, Decimal(10)), (second, Decimal(15))]:
            with config.set_context(company=company.id, duration=duration):
                price = Price(template=shared, duration=duration, price=amount)
                price.save()
                self.assertEqual(price.company.id, company.id)
                self.assertEqual(Product(shared_product.id).rental_price_uom,
                    amount)
                variant = Price(product=shared_product, duration=duration,
                    price=amount + 1)
                variant.save()
                self.assertEqual(Product(shared_product.id).rental_price_uom,
                    amount + 1)
                prices[company.id] = {price.id, variant.id}
                self.assertEqual({p.id for p in Price.find(domain)},
                    prices[company.id])
        self.assertEqual({p.id for p in Template(shared.id).rental_prices},
            prices[first.id])
        with self.assertRaises(AccessError):
            Price.read(list(prices[second.id]), ['price'], config.context)

        Template.write([shared.id], {'companies': [('add', [first.id])]},
            config.context)
        with config.set_context(company=second.id):
            self.assertFalse(Price.find(domain))
        for company, changes in [
                (first, {'company': second.id}),
                (second, {'price': Decimal(99)})]:
            with self.assertRaises(DomainValidationError):
                with Transaction().start(config.database_name, config.user,
                        context=config.context):
                    Stored = Pool().get('product.rental.price')
                    Stored.write(Stored.browse(list(prices[company.id])),
                        changes)
        Template.write([shared.id], {'companies': [('add', [second.id])]},
            config.context)
        with config.set_context(company=second.id, duration=duration):
            self.assertEqual({p.id for p in Price.find(domain)},
                prices[second.id])
            self.assertEqual(Product(shared_product.id).rental_price_uom,
                Decimal(16))
