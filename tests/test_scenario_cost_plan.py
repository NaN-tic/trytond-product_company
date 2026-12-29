from datetime import timedelta
from decimal import Decimal
from xml.etree import ElementTree

from proteus import Model
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    PLANNING_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestCostPlan(ScenarioTestCase):
    modules = PLANNING_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        User = Model.get('res.user')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        Plan = Model.get('product.cost.plan')
        Line = Model.get('product.cost.plan.product_line')
        PlanBOM = Model.get('product.cost.plan.bom_line')
        Cost = Model.get('product.cost.plan.cost')
        Operation = Model.get('product.cost.plan.step_line')
        BOM = Model.get('production.bom')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.save()
        set_user(admin)

        form = Plan.fields_view_get(None, 'form', config.context)
        arch = ElementTree.fromstring(form['arch'])
        self.assertIsNotNone(arch.find(
                "./notebook/page[@id='companies']/field[@name='companies']"))
        self.assertFalse(form['fields']['companies']['readonly'])
        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='Local', default_uom=unit, producible=True)
        local.save()
        shared = Template(name='Shared', default_uom=unit, producible=True)
        shared.companies.pop()
        shared.save()
        product, = shared.products
        bom = BOM(name='Local BOM')
        bom.outputs.new(product=product, quantity=1)
        bom.save()

        plan = Plan(name='Local plan', uom=unit, quantity=1)
        self.assertEqual([c.id for c in plan.companies], [first.id])
        plan.operations.new(name='Assembly', calculation='fixed',
            time=timedelta(hours=1), cost_price=Decimal(5))
        plan.save()
        plan.click('compute')
        PlanBOM(plan=plan, product=product, bom=bom).save()
        root = plan.products.new(product=product, quantity=1)
        root.children.new(product=local.products[0], quantity=2)
        plan.save()
        root, = plan.products
        child, = root.children
        self.assertEqual(child.root_plan, plan)
        self.assertTrue(plan.costs)
        self.assertEqual(len(plan.operations), 1)
        self.assertEqual(len(plan.boms), 1)
        self.assertEqual(len(Line.find([])), 2)

        common = Plan(name='Shared plan', uom=unit, quantity=1)
        common.companies.pop()
        common.products.new(product=product, quantity=1)
        common.save()
        common_line, = common.products
        # A shared root product cannot bring a restricted child into this plan.
        moved = Line(root.id)
        moved.plan = common
        with self.assertRaises(DomainValidationError):
            moved.save()
        common_line.children.new(product=local.products[0], quantity=1)
        with self.assertRaises(DomainValidationError):
            common.save()

        invalid = Plan(product=local.products[0], quantity=1)
        invalid.companies.append(Company(second.id))
        with self.assertRaises(DomainValidationError):
            invalid.save()
        invalid = Plan(name='Invalid BOM', uom=unit, quantity=1)
        invalid.companies.append(Company(second.id))
        invalid.save()
        with self.assertRaises(DomainValidationError):
            PlanBOM(plan=invalid, product=product, bom=bom).save()
        invalid.delete()

        bom.companies.append(Company(second.id))
        bom.save()
        plan.companies.append(Company(second.id))
        with self.assertRaises(DomainValidationError):
            plan.save()
        shared.companies.append(Company(first.id))
        with self.assertRaises(DomainValidationError):
            shared.save()

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        self.assertEqual([p.id for p in Plan.find([])], [common.id])
        self.assertEqual([line.id for line in Line.find([])],
            [common_line.id])
        for Model_ in [PlanBOM, Cost, Operation]:
            self.assertFalse(Model_.find([]))
        with self.assertRaises(AccessError):
            Line.read([child.id], ['name'], config.context)
