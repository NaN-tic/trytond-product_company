from decimal import Decimal
from xml.etree import ElementTree

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SERVICE_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestCommission(ScenarioTestCase):
    modules = SERVICE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Agent = Model.get('commission.agent')
        Company = Model.get('company.company')
        Commission = Model.get('commission')
        Line = Model.get('commission.plan.line')
        Party = Model.get('party.party')
        Plan = Model.get('commission.plan')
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

        form = Plan.fields_view_get(None, 'form', config.context)
        arch = ElementTree.fromstring(form['arch'])
        self.assertIsNotNone(arch.find(
                "./notebook/page[@id='companies']/field[@name='companies']"))
        self.assertFalse(form['fields']['companies']['readonly'])
        party = Party(name='Agent')
        party.save()
        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='Local', type='service', default_uom=unit)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', type='service', default_uom=unit)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', type='service', default_uom=unit)
            other.save()
            other_product, = other.products
            other_plan = Plan(name='Other', commission_product=other_product)
            other_plan.save()

        common = Plan(name='Shared', commission_product=shared_product)
        self.assertEqual(list(common.companies), [first])
        common.companies.pop()
        common.lines.new(formula='amount * 0.1')
        common.save()
        with self.assertRaises(DomainValidationError):
            Plan.write([common.id], {'commission_product': local_product.id},
                config.context)
        line, = common.lines
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'product': local_product.id},
                config.context)

        plan = Plan(name='Local', commission_product=shared_product)
        plan.lines.new(product=local_product)
        plan.save()
        add_second = {'companies': [('add', [second.id])]}
        with self.assertRaises(DomainValidationError):
            Plan.write([plan.id], add_second, config.context)
        self.assertEqual(set(Plan.find([])), {common, plan})
        with config.set_context(company=second.id):
            self.assertEqual(set(Plan.find([])), {common, other_plan})
            self.assertEqual([l.plan.id for l in Line.find([])], [common.id])

        agent = Agent(party=party, company=second)
        field = Agent._fields['plan']
        decoder = PYSONDecoder(agent._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            plans = Plan.find(decoder.decode(field['domain']))
            self.assertEqual(set(plans), {common, other_plan})
        agent.plan = plan
        with self.assertRaises(DomainValidationError):
            agent.save()
        agent.plan = other_plan
        agent.save()
        with self.assertRaises(DomainValidationError):
            Agent.write([agent.id], {'company': first.id}, config.context)

        commission = Commission(agent=agent, amount=Decimal('10'))
        self.assertEqual(commission.company.id, second.id)
        self.assertEqual(commission.product.id, other_product.id)
        field = Commission._fields['product']
        decoder = PYSONDecoder(commission._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual(set(products), {shared_product, other_product})
        commission.product = local_product
        with self.assertRaises(DomainValidationError):
            commission.save()
        commission.product = other_product
        commission.save()
        Agent.write([agent.id], {'plan': common.id}, config.context)
        with self.assertRaises(DomainValidationError):
            Plan.write([common.id], {'companies': [('add', [first.id])]},
                config.context)
        with self.assertRaises(DomainValidationError):
            Agent.write([agent.id], {'company': first.id}, config.context)

        principal = Agent(party=party, type_='principal', company=first)
        principal.products.append(Template(local.id))
        principal.save()
        with self.assertRaises(DomainValidationError):
            Agent.write([principal.id], {'products': [('add', [other.id])]},
                config.context)
        with self.assertRaises(DomainValidationError):
            Commission.write([commission.id], {'agent': principal.id},
                config.context)

        with config.set_context(company=second.id):
            other.companies.append(Company(first.id))
            other.save()
        remove_second = {'companies': [('remove', [second.id])]}
        with self.assertRaises(AccessError):
            Template.write([other.id], remove_second, config.context)
        Commission.write([commission.id], {'product': shared_product.id},
            config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([other.id], remove_second, config.context)
        Agent.write([agent.id], {'company': first.id}, config.context)
        self.assertEqual(Commission(commission.id).company.id, first.id)

        Template.write([local.id], add_second, config.context)
        Plan.write([plan.id], add_second, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([local.id], remove_second, config.context)
        with config.set_context(company=second.id):
            self.assertEqual(set(Plan.find([])), {common, plan, other_plan})
