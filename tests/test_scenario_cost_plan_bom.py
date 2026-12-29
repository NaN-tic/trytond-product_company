from decimal import Decimal

from proteus import Model, Wizard
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    BOM_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestCostPlanBOM(ScenarioTestCase):
    modules = BOM_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        User = Model.get('res.user')
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        Uom = Model.get('product.uom')
        Plan = Model.get('product.cost.plan')
        BOM = Model.get('production.bom')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.company_filter = 'all'
        admin.save()
        set_user(admin)

        unit, = Uom.find([('name', '=', 'Unit')])

        # Check visibility before the wizard adds plans and BOMs.
        for company in [first, second, None]:
            with config.set_context(company=company.id if company else None):
                name = str(company.id) if company else 'Shared'
                BOM(name=name).save()
                Plan(name=name, quantity=1, uom=unit).save()

        for company_filter in ['all', 'one']:
            admin.company_filter = company_filter
            admin.save()
            set_user(admin)
            for company in [second.id, first.id, None, second.id]:
                expected = {'Shared'}
                if company:
                    expected.add(str(company))
                with config.set_context(company=company):
                    for Document in [BOM, Plan]:
                        self.assertEqual({d.name for d in Document.find([])},
                            expected)

        reader = User(name='Reader', login='reader', company=first)
        reader.companies.append(Company(first.id))
        reader.save()
        with config.set_context(company=second.id):
            restricted, = Plan.find([('name', '=', str(second.id))])
        set_user(reader)
        with config.set_context(company=second.id):
            for Document in [BOM, Plan]:
                self.assertEqual([d.name for d in Document.find([])],
                    ['Shared'])
            with self.assertRaises(AccessError):
                Plan.read([restricted.id], ['name'], config.context)

        set_user(admin)
        component = Template(name='Component', default_uom=unit)
        component.companies.pop()
        component.save()
        material, = component.products
        material.cost_price = Decimal(3)
        material.save()
        with config.set_context(company=second.id):
            other = Product(material.id)
            other.cost_price = Decimal(7)
            other.save()

        for shared in [True, False]:
            template = Template(name='Output', default_uom=unit,
                producible=True)
            template.companies.pop()
            template.save()
            output, = template.products
            plan = Plan(product=output, quantity=1)
            if shared:
                plan.companies.pop()
                companies = set()
            else:
                plan.companies.append(Company(second.id))
                companies = {first.id, second.id}
            line = plan.products.new(product=material, quantity=2)
            self.assertEqual(line.cost_price, Decimal(3))
            plan.save()
            Wizard('product.cost.plan.create_bom', [plan]).execute('bom')
            plan.reload()
            self.assertEqual({c.id for c in plan.bom.companies}, companies)
            self.assertEqual(plan.bom.inputs[0].product, material)
            self.assertEqual(plan.bom.outputs[0].product, output)

            # Changing a BOM cannot invalidate a plan which uses it.
            bom = BOM(plan.bom.id)
            if shared:
                bom.companies.append(Company(first.id))
            else:
                bom.companies.pop(bom.companies.index(Company(second.id)))
            with self.assertRaises(DomainValidationError):
                bom.save()

        with config.set_context(company=second.id):
            # A new calculation uses the active company's prices.
            calculation = Plan(product=Product(output.id), quantity=1)
            self.assertEqual(calculation.bom.id, plan.bom.id)
            calculation.save()
            calculation.click('compute')
            self.assertEqual(calculation.products[0].cost_price, Decimal(7))
            self.assertEqual(calculation.products_cost, Decimal(14))
            self.assertEqual(Plan(plan.id).products_cost, Decimal(6))
