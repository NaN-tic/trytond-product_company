from decimal import Decimal

from proteus import Model, Wizard
from proteus.pyson import PYSONDecoder
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SUPPLY_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestPurchases(ScenarioTestCase):
    modules = SUPPLY_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Party = Model.get('party.party')
        ProductSupplier = Model.get('purchase.product_supplier')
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

        self.unit, = Uom.find([('name', '=', 'Unit')])
        category = Category(name='Goods', accounting=True)
        category.save()
        local = Template(name='Local', default_uom=self.unit, purchasable=True)
        local.save()
        self.local, = local.products
        shared = Template(name='Shared', default_uom=self.unit,
            purchasable=True, account_category=category)
        shared.companies.pop()
        shared.save()
        self.shared, = shared.products
        self.first_ref = ProductSupplier(template=shared, party=supplier)
        self.first_ref.save()
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=self.unit,
                purchasable=True, account_category=category)
            other.save()
            self.other, = other.products
            self.second_ref = ProductSupplier(template=shared, party=supplier)
            self.second_ref.save()
            self.other_ref = ProductSupplier(template=other, party=supplier)
            self.other_ref.save()

        with self.subTest(model='purchase.line'):
            self._check_purchase(config, first, second, supplier)
        with self.subTest(model='purchase.blanket_agreement.line'):
            self._check_agreement(config, first, second, supplier)

    def _check_purchase(self, config, first, second, supplier):
        Product = Model.get('product.product')
        ProductSupplier = Model.get('purchase.product_supplier')
        Purchase = Model.get('purchase.purchase')
        Line = Model.get('purchase.line')

        purchase = Purchase(company=second, party=supplier)
        purchase.save()
        self.assertEqual(config.context['company'], first.id)

        # Both selectors must use the purchase company.
        line = purchase.lines.new(quantity=1)
        decoder = PYSONDecoder(line._get_eval())
        field = Line._fields['product']
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {self.other.id, self.shared.id})
        field = Line._fields['product_supplier']
        with config.set_context(decoder.decode(field['context'])):
            refs = ProductSupplier.find(decoder.decode(field['domain']))
            self.assertEqual({r.id for r in refs},
                {self.second_ref.id, self.other_ref.id})
        line.product = self.shared
        self.assertEqual(line.product_supplier.id, self.second_ref.id)

        values = {
            'purchase': purchase.id, 'quantity': 1, 'unit': self.unit.id,
            'unit_price': Decimal('10'), 'product': self.local.id,
            }
        with self.assertRaises(DomainValidationError):
            Line.create([values], config.context)
        values['product'] = self.other.id
        line_id, = Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Purchase.write([purchase.id], {'company': first.id},
                config.context)

        # A shared product may only use the purchase company's reference.
        Line.write([line_id], {
                'product': self.shared.id,
                'product_supplier': self.second_ref.id,
                }, config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product_supplier': self.first_ref.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Purchase.write([purchase.id], {'company': first.id},
                config.context)
        Line.write([line_id], {'product_supplier': None}, config.context)
        Purchase.write([purchase.id], {'company': first.id}, config.context)
        Line.write([line_id], {'product_supplier': self.first_ref.id},
            config.context)
        self.assertEqual(Purchase(purchase.id).company.id, first.id)
        self.assertEqual(Line(line_id).product_supplier.id, self.first_ref.id)

    def _check_agreement(self, config, first, second, supplier):
        Agreement = Model.get('purchase.blanket_agreement')
        Line = Model.get('purchase.blanket_agreement.line')
        Product = Model.get('product.product')
        ProductSupplier = Model.get('purchase.product_supplier')
        Purchase = Model.get('purchase.purchase')

        agreement = Agreement(company=second, supplier=supplier)
        agreement.save()
        self.assertEqual(config.context['company'], first.id)
        line = agreement.lines.new(quantity=2)
        field = Line._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {self.other.id, self.shared.id})

        line.product = self.shared
        field = Line._fields['product_supplier']
        env = line._get_eval()
        env['_parent_blanket_agreement'] = agreement._get_eval()
        decoder = PYSONDecoder(env)
        with config.set_context(decoder.decode(field['context'])):
            refs = ProductSupplier.find(decoder.decode(field['domain']))
            self.assertEqual([r.id for r in refs], [self.second_ref.id])

        values = {
            'blanket_agreement': agreement.id, 'product': self.local.id,
            'quantity': 2, 'unit': self.unit.id, 'unit_price': Decimal('10'),
            }
        with self.assertRaises(DomainValidationError):
            Line.create([values], config.context)
        values['product'] = self.other.id
        line_id, = Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Agreement.write([agreement.id], {'company': first.id},
                config.context)

        # A supplier reference belongs to one company even for shared products.
        Line.write([line_id], {
                'product': self.shared.id,
                'product_supplier': self.second_ref.id,
                }, config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product_supplier': self.first_ref.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Agreement.write([agreement.id], {'company': first.id},
                config.context)

        Line.create([values], config.context)
        agreement = Agreement(agreement.id)
        agreement.click('run')
        wizard = Wizard('purchase.blanket_agreement.create_purchase',
            [agreement])
        wizard.execute('create_purchase')
        purchase, = Purchase.find([
                ('lines.blanket_agreement_line', '=', line_id),
                ])
        self.assertEqual(purchase.company.id, second.id)
        lines = {line.product.id: line for line in purchase.lines}
        self.assertEqual(set(lines), {self.shared.id, self.other.id})
        self.assertEqual(lines[self.shared.id].product_supplier.id,
            self.second_ref.id)
