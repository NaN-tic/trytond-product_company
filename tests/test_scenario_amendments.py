from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    TRADE_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestAmendments(ScenarioTestCase):
    modules = TRADE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Party = Model.get('party.party')
        Product = Model.get('product.product')
        ProductSupplier = Model.get('purchase.product_supplier')
        Purchase = Model.get('purchase.purchase')
        PurchaseAmendment = Model.get('purchase.amendment')
        PurchaseAmendmentLine = Model.get('purchase.amendment.line')
        Sale = Model.get('sale.sale')
        SaleAmendment = Model.get('sale.amendment')
        SaleAmendmentLine = Model.get('sale.amendment.line')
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

        supplier = Party(name='Supplier')
        supplier.save()
        unit, = Uom.find([('name', '=', 'Unit')])
        category = Category(name='Services', accounting=True)
        category.save()
        local = Template(name='Local', type='service', default_uom=unit,
            purchasable=True, salable=True)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', type='service', default_uom=unit,
            purchasable=True, salable=True, account_category=category,
            list_price=Decimal('10'))
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        first_ref = ProductSupplier(template=shared, party=supplier)
        first_ref.save()
        with config.set_context(company=second.id):
            other = Template(name='Other', type='service', default_uom=unit,
                purchasable=True, salable=True, account_category=category,
                list_price=Decimal('10'))
            other.save()
            other_product, = other.products
            second_ref = ProductSupplier(template=shared, party=supplier)
            second_ref.save()

        purchase = Purchase(company=second, party=supplier,
            invoice_method='manual')
        purchase_line = purchase.lines.new(product=other_product, quantity=1)
        purchase_line.unit_price = Decimal('10')
        purchase.click('quote')
        purchase.click('confirm')
        purchase_line, = purchase.lines

        # Open the amendment directly with another company active.
        self.assertEqual(config.context['company'], first.id)
        amendment = PurchaseAmendment(purchase=purchase)
        amendment.save()
        line = amendment.lines.new(action='line', line=purchase_line)
        field = PurchaseAmendmentLine._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})

        line.product = shared_product
        field = PurchaseAmendmentLine._fields['product_supplier']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            refs = ProductSupplier.find(decoder.decode(field['domain']))
            self.assertEqual([r.id for r in refs], [second_ref.id])

        line.product = local_product
        with self.assertRaises(DomainValidationError):
            amendment.save()
        line.product = shared_product
        amendment.save()
        line, = amendment.lines
        with self.assertRaises(DomainValidationError):
            PurchaseAmendmentLine.write([line.id],
                {'product': local_product.id}, config.context)
        with self.assertRaises(DomainValidationError):
            PurchaseAmendmentLine.write([line.id],
                {'product_supplier': first_ref.id}, config.context)
        line.product_supplier = second_ref
        amendment.click('validate_amendment')
        self.assertEqual(amendment.state, 'validated')
        purchase_line, = Purchase(purchase.id).lines
        self.assertEqual(purchase_line.product.id, shared_product.id)
        self.assertEqual(purchase_line.product_supplier.id, second_ref.id)

        customer = Party(name='Customer')
        customer.save()
        sale = Sale(company=second, party=customer, invoice_method='manual')
        sale_line = sale.lines.new(product=shared_product, quantity=1)
        sale_line.unit_price = Decimal('10')
        sale.click('quote')
        sale.click('confirm')
        sale_line, = sale.lines

        # Amend a sale while another company is active.
        self.assertEqual(config.context['company'], first.id)
        amendment = SaleAmendment(sale=sale)
        amendment.save()
        line = amendment.lines.new(action='line', line=sale_line)
        field = SaleAmendmentLine._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})

        values = {
            'amendment': amendment.id, 'action': 'line', 'line': sale_line.id,
            'product': local_product.id, 'quantity': 1, 'unit': unit.id,
            'unit_price': Decimal('10'),
            }
        with self.assertRaises(DomainValidationError):
            SaleAmendmentLine.create([values], config.context)
        values['product'] = shared_product.id
        line_id, = SaleAmendmentLine.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            SaleAmendmentLine.write([line_id],
                {'product': local_product.id}, config.context)
        SaleAmendmentLine.write([line_id],
            {'product': other_product.id}, config.context)

        amendment = SaleAmendment(amendment.id)
        amendment.click('validate_amendment')
        self.assertEqual(amendment.state, 'validated')
        sale_line, = Sale(sale.id).lines
        self.assertEqual(sale_line.product.id, other_product.id)
