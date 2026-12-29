from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.account.tests.tools import create_chart, get_accounts
from trytond.modules.account_asset.tests.tools import add_asset_accounts
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    ACCOUNTING_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction, check_access


class TestAccounting(ScenarioTestCase):
    modules = ACCOUNTING_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Asset = Model.get('account.asset')
        Company = Model.get('company.company')
        Configuration = Model.get('product.configuration')
        Invoice = Model.get('account.invoice')
        Line = Model.get('account.invoice.line')
        Party = Model.get('party.party')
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

        configuration = Configuration(1)
        configuration.default_accounts_category = False
        configuration.default_taxes_category = False
        configuration.save()
        create_chart(first)
        first_accounts = get_accounts(first)
        party = Party(name='Customer and supplier')
        party.save()
        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='Local', default_uom=unit)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            create_chart(second)
            second_accounts = get_accounts(second)
            other = Template(name='Other', default_uom=unit)
            other.save()
            other_product, = other.products

        for kind, account in [('out', 'revenue'), ('in', 'expense')]:
            with config.set_context(company=second.id):
                invoice = Invoice(type=kind, party=party)
                invoice.save()
            self.assertEqual(config.context['company'], first.id)
            line = Invoice(invoice.id).lines.new(quantity=1)
            field = Line._fields['product']
            decoder = PYSONDecoder(line._get_eval())
            with config.set_context(decoder.decode(field['context'])):
                products = Product.find(decoder.decode(field['domain']))
                self.assertEqual({p.id for p in products},
                    {shared_product.id, other_product.id})

            values = {
                'invoice': invoice.id, 'company': second.id,
                'currency': second.currency.id,
                'account': second_accounts[account].id,
                'quantity': 1, 'unit': unit.id, 'unit_price': Decimal('10'),
                'product': local_product.id,
                }
            with self.assertRaises(DomainValidationError):
                Line.create([values], config.context)
            values['product'] = other_product.id
            line_id, = Line.create([values], config.context)
            with self.assertRaises(DomainValidationError):
                Line.write([line_id], {'product': local_product.id},
                    config.context)
            Line.write([line_id], {'product': shared_product.id},
                config.context)
            self.assertEqual(Line(line_id).product.id, shared_product.id)
            Line.write([line_id], {'product': None}, config.context)
            self.assertIsNone(Line(line_id).product)

            # Changing a standalone line's company revalidates its product.
            values.update(invoice=None, invoice_type=kind, party=party.id)
            standalone, = Line.create([values], config.context)
            change_company = {
                'company': first.id, 'account': first_accounts[account].id,
                }
            with self.assertRaises(DomainValidationError):
                Line.write([standalone], change_company, config.context)
            change_company['product'] = local_product.id
            Line.write([standalone], change_company, config.context)

            self.assertEqual(Line(standalone).product.id, local_product.id)

        # Only depreciable assets are eligible, even in the right company.
        values = {
            'type': 'assets', 'default_uom': unit,
            'depreciable': True, 'depreciation_duration': 24,
            }
        local = Template(name='Local', **values)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', **values)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', **values)
            other.save()
            other_product, = other.products
            Template(name='Land', type='assets', default_uom=unit,
                depreciable=False).save()

        self.assertEqual(config.context['company'], first.id)
        asset = Asset(company=second, value=Decimal('1000'))
        asset.purchase_date = asset.start_date
        field = Asset._fields['product']
        decoder = PYSONDecoder(asset._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {shared_product.id, other_product.id})

        asset.product = local_product
        with self.assertRaises(DomainValidationError):
            asset.save()
        asset.product = other_product
        asset.save()
        with self.assertRaises(DomainValidationError):
            Asset.write([asset.id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Asset.write([asset.id], {'company': first.id}, config.context)

        with config.set_context(company=second.id):
            other.companies.append(Company(first.id))
            other.save()
        remove_second = {'companies': [('remove', [second.id])]}
        with self.assertRaises(AccessError):
            Template.write([other.id], remove_second, config.context)
        asset.product = shared_product
        asset.save()
        Template.write([other.id], remove_second, config.context)
        self.assertEqual([c.id for c in Template(other.id).companies],
            [first.id])
        asset.company = first
        asset.save()
        self.assertEqual(Asset(asset.id).product.id, shared_product.id)

        self._check_accounts(config, shared, first, second, second_accounts)

    def _check_accounts(self, config, shared, first, second, accounts):
        Template = Model.get('product.template')
        kinds = ['expense', 'revenue', 'asset', 'depreciation']
        with config.set_context(company=second.id):
            add_asset_accounts(accounts, second)
            template = Template(shared.id)
            for kind in kinds:
                setattr(template, 'account_' + kind, accounts[kind])
            template.save()
            with Transaction().start(config.database_name, config.user,
                    context=config.context), check_access():
                Value = Pool().get('product.template.account')
                row, = Value.search([
                        ('template', '=', shared.id),
                        ('company', '=', second.id),
                        ])

        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            with self.assertRaises(AccessError):
                Value.read([row.id], ['account_revenue'])

        Template.write([shared.id], {
                'companies': [('add', [first.id])],
                }, config.context)
        with config.set_context(company=second.id):
            with Transaction().start(config.database_name, config.user,
                    context=config.context), check_access():
                self.assertFalse(Value.search([('template', '=', shared.id)]))
        for kind in kinds:
            with self.subTest(account=kind):
                with self.assertRaises(DomainValidationError):
                    with Transaction().start(config.database_name,
                            config.user, context=config.context):
                        Value.write([Value(row.id)], {'account_' + kind: None})

        Template.write([shared.id], {
                'companies': [('add', [second.id])],
                }, config.context)
        with config.set_context(company=second.id):
            template = Template(shared.id)
            for kind in kinds:
                self.assertEqual(getattr(template, 'account_' + kind),
                    accounts[kind])
