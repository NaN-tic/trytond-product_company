from decimal import Decimal

from proteus import Model, Wizard
from trytond.modules.account.tests.tools import (
    create_chart, create_fiscalyear, get_accounts)
from trytond.modules.account_invoice.tests.tools import (
    create_payment_term, set_fiscalyear_invoice_sequences)
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    UPGRADE_PRICE_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestCommissionInstall(ScenarioTestCase):
    modules = UPGRADE_PRICE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company)
        create_chart(config=config)
        Category = Model.get('product.category')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        Plan = Model.get('commission.plan')
        accounts = get_accounts()
        category = Category(name='Services', accounting=True,
            account_expense=accounts['expense'],
            account_revenue=accounts['revenue'])
        category.save()
        unit, = Uom.find([('name', '=', 'Unit')])
        service = Template(name='Fee', type='service', default_uom=unit,
            account_category=category)
        service.save()
        fee, = service.products
        existing = Plan(name='Existing', commission_product=fee)
        existing.lines.new(formula='amount * 0.1')
        existing.save()

        Module = Model.get('ir.module')
        module, = Module.find([('name', '=', 'product_company')])
        Module.click([module], 'activate')
        Wizard('ir.module.activate_upgrade').execute('upgrade')
        Model.reset()
        set_user(config.user)
        Agent = Model.get('commission.agent')
        Company = Model.get('company.company')
        Invoice = Model.get('account.invoice')
        Party = Model.get('party.party')
        Plan = Model.get('commission.plan')
        Template = Model.get('product.template')
        company, = Company.find([])
        plan, = Plan.find([])
        self.assertEqual(plan.id, existing.id)
        self.assertFalse(plan.companies)
        plan.companies.append(company)
        plan.save()
        template = Template(service.id)
        template.companies.append(Company(company.id))
        template.save()

        year = set_fiscalyear_invoice_sequences(create_fiscalyear())
        year.click('create_period')
        term = create_payment_term()
        term.save()
        party = Party(name='Agent', supplier_payment_term=term)
        party.save()
        agent = Agent(party=party, plan=plan)
        agent.save()
        customer = Party(name='Customer')
        customer.save()
        invoice = Invoice(type='out', party=customer,
            payment_term=term, agent=agent)
        invoice.lines.new(description='Work', quantity=1,
            account=get_accounts()['revenue'], unit_price=Decimal('100'))
        invoice.click('post')
        line, = invoice.lines
        commission, = line.commissions
        self.assertEqual(commission.product.id, fee.id)
        self.assertEqual(commission.company.id, company.id)
        self.assertEqual(commission.amount, Decimal('10'))
        commission.click('invoice')
        bill, = Invoice.find([('type', '=', 'in')])
        billed, = bill.lines
        self.assertEqual(bill.company.id, company.id)
        self.assertEqual(billed.product.id, fee.id)
