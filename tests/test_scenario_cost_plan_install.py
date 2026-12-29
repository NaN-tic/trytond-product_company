from decimal import Decimal

from proteus import Model, Wizard
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    UPGRADE_BOM_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestCostPlanInstall(ScenarioTestCase):
    modules = UPGRADE_BOM_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company)
        Template = Model.get('product.template')
        Plan = Model.get('product.cost.plan')
        BOM = Model.get('production.bom')
        Uom = Model.get('product.uom')
        unit, = Uom.find([('name', '=', 'Unit')])
        template = Template(name='Existing product', default_uom=unit,
            producible=True)
        template.save()
        product, = template.products
        bom = BOM(name='Existing BOM')
        bom.outputs.new(product=product, quantity=1)
        bom.save()
        existing = Plan(product=product, quantity=1)
        existing.products.new(name='Packaging', quantity=2, uom=unit,
            cost_price=Decimal(4))
        existing.save()

        Module = Model.get('ir.module')
        module, = Module.find([('name', '=', 'product_company')])
        Module.click([module], 'activate')
        Wizard('ir.module.activate_upgrade').execute('upgrade')
        Model.reset()
        set_user(config.user)
        Plan = Model.get('product.cost.plan')
        BOM = Model.get('production.bom')
        Company = Model.get('company.company')
        company, = Company.find([])
        plan, = Plan.find([])
        self.assertEqual(plan.id, existing.id)
        self.assertFalse(plan.companies)
        self.assertEqual(plan.bom.id, bom.id)
        self.assertEqual(plan.products_cost, Decimal(8))

        plan.companies.append(Company(company.id))
        plan.save()
        bom = BOM(bom.id)
        bom.companies.append(Company(company.id))
        bom.save()
        plan.reload()
        plan.companies.pop()
        self.assertEqual(plan.bom.id, bom.id)
        with self.assertRaises(DomainValidationError):
            plan.save()
        plan.reload()
        self.assertEqual(plan.bom.id, bom.id)
        self.assertEqual([c.id for c in plan.companies], [company.id])
