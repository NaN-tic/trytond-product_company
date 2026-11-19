import unittest
from decimal import Decimal

from proteus import Model
from trytond.model.exceptions import AccessError
from trytond.modules.company.tests.tools import create_company
from trytond.tests.test_tryton import drop_db
from trytond.tests.tools import activate_modules, set_user


class TestProductCompanies(unittest.TestCase):

    def setUp(self):
        drop_db()
        super().setUp()

    def tearDown(self):
        drop_db()
        super().tearDown()

    def test(self):
        config = activate_modules([
            'product_company', 'party_company', 'purchase',
            'sale_product_customer', 'carrier'])
        Company = Model.get('company.company')
        User = Model.get('res.user')
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        Uom = Model.get('product.uom')
        Configuration = Model.get('product.configuration')
        Party = Model.get('party.party')
        Customer = Model.get('sale.product_customer')
        Supplier = Model.get('purchase.product_supplier')
        Carrier = Model.get('carrier')
        Selection = Model.get('carrier.selection')
        create_company()
        first, = Company.find([])
        create_company()
        second, = Company.find([('id', '!=', first.id)])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.save()
        set_user(admin)
        other = User(User.copy([admin.id], config.context)[0])
        other.login = 'second'
        other.company = second
        other.save()
        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='First only', default_uom=unit,
            type='service', salable=True)
        local.products.new()
        local.save()
        self.assertEqual([c.id for c in local.companies], [first.id])
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.products.new()
        shared.save()
        both = Template(name='Both', default_uom=unit)
        both.companies.append(Company(second.id))
        both.products.new()
        both.save()
        party = Party(name='Shared partner')
        party.companies.pop()
        party.save()
        customer = Customer(template=local, party=party)
        customer.save()
        supplier = Supplier(template=local, party=party,
            company=first, currency=first.currency)
        supplier.prices.new(quantity=1, unit_price=Decimal('10'))
        supplier.save()
        carrier = Carrier(party=party, carrier_product=local.products[0])
        carrier.save()
        selection = Selection(carrier=carrier)
        selection.save()
        set_user(other)
        self.assertFalse(Customer.find([('id', '=', customer.id)]))
        self.assertFalse(Supplier.find([('id', '=', supplier.id)]))
        self.assertFalse(Carrier.find([('id', '=', carrier.id)]))
        self.assertFalse(Selection.find([('id', '=', selection.id)]))
        self.assertEqual({t.name for t in Template.find([])},
            {'Shared', 'Both'})
        self.assertEqual({p.template.name for p in Product.find([])},
            {'Shared', 'Both'})
        remote = Template(name='Second only', default_uom=unit)
        remote.products.new()
        remote.save()
        self.assertEqual([c.id for c in remote.companies], [second.id])
        set_user(admin)
        self.assertEqual({t.name for t in Template.find([])},
            {'First only', 'Shared', 'Both'})
        self.assertEqual({p.template.name for p in Product.find([])},
            {'First only', 'Shared', 'Both'})
        configuration = Configuration(1)
        configuration.default_companies.append(Company(second.id))
        configuration.save()
        configured = Template(name='Configured', default_uom=unit)
        self.assertEqual({c.id for c in configured.companies},
            {first.id, second.id})
        both = Template(both.id)
        both.companies.pop(both.companies.index(Company(second.id)))
        both.save()
        Sale = Model.get('sale.sale')
        sale = Sale(party=party)
        line = sale.lines.new()
        line.product = local.products[0]
        line.quantity = 1
        line.unit_price = Decimal('10')
        sale.save()
        local = Template(local.id)
        local.companies.pop()
        with self.assertRaisesRegex(AccessError, 'associated with'):
            local.save()
        set_user(other)
        self.assertFalse(Template.find([('id', '=', both.id)]))
        self.assertFalse(Product.find([('template', '=', both.id)]))
