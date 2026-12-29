from decimal import Decimal

from proteus import Model
from trytond.exceptions import UserError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    TRADE_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestIntercompanyPurchase(ScenarioTestCase):
    modules = TRADE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Category = Model.get('product.category')
        Party = Model.get('party.party')
        Purchase = Model.get('purchase.purchase')
        Sale = Model.get('sale.sale')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')

        buyer, seller = Company.find([], order=[('id', 'ASC')])
        customer, supplier = buyer.party, seller.party
        customer.name = 'Buyer'
        supplier.name = 'Seller'
        Party.save([customer, supplier])
        admin = User(config.user)
        admin.companies.append(Company(seller.id))
        admin.company = buyer
        admin.company_filter = 'all'
        admin.save()
        set_user(admin)

        unit, = Uom.find([('name', '=', 'Unit')])
        category = Category(name='Services', accounting=True)
        category.save()
        shared = Template(name='Shared', type='service', default_uom=unit,
            account_category=category, salable=True, purchasable=True,
            list_price=Decimal('10'))
        shared.companies.pop()
        shared.save()
        local = Template(name='Local', type='service', default_uom=unit,
            account_category=category, salable=True, purchasable=True,
            list_price=Decimal('10'))
        local.save()

        # A supplier outside the group needs no access to the product.
        external = Party(name='External')
        external.save()
        ordinary = Purchase(party=external, invoice_method='manual')
        line = ordinary.lines.new(product=local.products[0], quantity=1)
        line.unit_price = Decimal('10')
        ordinary.click('quote')
        ordinary.click('confirm')
        self.assertFalse(Sale.find([('reference', '=', ordinary.number)]))

        purchase = Purchase(party=supplier, invoice_method='manual')
        purchase.lines.new(type='comment', description='A comment')
        for template in [shared, local]:
            line = purchase.lines.new(product=template.products[0], quantity=1)
            line.unit_price = Decimal('10')
        purchase.click('quote')

        with self.assertRaises(UserError) as error:
            purchase.click('confirm')
        self.assertIn('Local', error.exception.message)
        self.assertIn('Seller', error.exception.message)
        self.assertIn(purchase.number, error.exception.message)
        self.assertEqual(purchase.state, 'quotation')
        self.assertFalse(Sale.find([('reference', '=', purchase.number)]))

        local.companies.append(Company(seller.id))
        local.save()
        purchase.click('confirm')
        with config.set_context(company=seller.id):
            sale, = Sale.find([('reference', '=', purchase.number)])
            self.assertEqual(sale.company.id, seller.id)
            self.assertEqual({line.product.id for line in sale.lines},
                {shared.products[0].id, local.products[0].id})

        # An originally shared product may become exclusive after quotation.
        pending = Purchase(party=supplier, invoice_method='manual')
        line = pending.lines.new(product=shared.products[0], quantity=1)
        line.unit_price = Decimal('10')
        pending.click('quote')
        with config.set_context(company=seller.id):
            restricted = Template(shared.id)
            restricted.companies.append(Company(seller.id))
            restricted.save()
        with self.assertRaises(UserError) as error:
            pending.click('confirm')
        self.assertIn('Shared', error.exception.message)
        self.assertIn('Buyer', error.exception.message)
        self.assertEqual(pending.state, 'quotation')
        self.assertFalse(Sale.find([('reference', '=', pending.number)]))
