import datetime as dt
from decimal import Decimal

from proteus import Model, Wizard
from proteus.pyson import PYSONDecoder
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SUPPLY_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestPurchaseRequests(ScenarioTestCase):
    modules = SUPPLY_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Employee = Model.get('company.employee')
        Line = Model.get('purchase.requisition.line')
        Party = Model.get('party.party')
        Product = Model.get('product.product')
        ProductSupplier = Model.get('purchase.product_supplier')
        Request = Model.get('purchase.request')
        Requisition = Model.get('purchase.requisition')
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
            purchasable=True)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', type='service', default_uom=unit,
            purchasable=True)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', type='service', default_uom=unit,
                purchasable=True, account_category=category)
            other.save()
            other_product, = other.products
            ref = ProductSupplier(template=other, party=supplier)
            ref.prices.new(unit_price=Decimal('10'))
            ref.save()

        # Tryton only allows internal processes to create requests.
        self.assertEqual(config.context['company'], first.id)
        values = {
            'company': second.id, 'party': supplier.id,
            'quantity': 1, 'unit': unit.id,
            }
        with self.assertRaises(DomainValidationError):
            with Transaction().start(config.database_name, config.user,
                    context=config.context):
                Pool().get('purchase.request').create([
                        dict(values, product=local_product.id)])
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            request, common, free = Pool().get('purchase.request').create([
                    dict(values, product=other_product.id),
                    dict(values, product=shared_product.id),
                    dict(values, description='No product'),
                    ])

        self.assertIsNone(Request(free.id).product)
        with self.assertRaises(DomainValidationError):
            Request.write([request.id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Request.write([request.id], {'company': first.id}, config.context)
        Request.write([common.id], {'company': first.id}, config.context)
        self.assertEqual(Request(common.id).company.id, first.id)

        Wizard('purchase.request.create_purchase', [Request(request.id)])
        purchased = Request(request.id)
        self.assertEqual(purchased.state, 'purchased')
        self.assertEqual(purchased.purchase.company.id, second.id)
        self.assertEqual(purchased.purchase_line.product.id, other_product.id)

        staff = Party(name='Employee')
        staff.save()
        employee = Employee(company=second, party=staff)
        employee.save()

        # Select a product before saving the requisition.
        self.assertEqual(config.context['company'], first.id)
        requisition = Requisition(company=second, employee=employee,
            supply_date=dt.date.today() + dt.timedelta(days=7))
        line = requisition.lines.new(quantity=2)
        field = Line._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})

        line.product = local_product
        with self.assertRaises(DomainValidationError):
            requisition.save()
        line.product = other_product
        requisition.save()
        line, = requisition.lines
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Requisition.write([requisition.id], {'company': first.id},
                config.context)

        requisition.click('wait')
        requisition.click('approve')
        self.assertEqual(requisition.state, 'processing')
        line, = requisition.lines
        request, = line.purchase_requests
        self.assertEqual(request.company.id, second.id)
        self.assertEqual(request.product.id, other_product.id)

        draft = Requisition(company=second, employee=employee)
        draft.lines.new(product=shared_product, quantity=1)
        draft.lines.new(description='No product', quantity=1)
        draft.save()
        Requisition.write([draft.id], {'company': first.id}, config.context)
        draft = Requisition(draft.id)
        self.assertEqual(len(draft.lines), 2)
        for line in draft.lines:
            self.assertEqual(line.company.id, first.id)
