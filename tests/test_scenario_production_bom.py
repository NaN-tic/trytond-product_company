from datetime import timedelta

from proteus import Model
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    BOM_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestProductionBOM(ScenarioTestCase):
    modules = BOM_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')
        BOM = Model.get('production.bom')
        Input = Model.get('production.bom.input')
        Output = Model.get('production.bom.output')
        ProductBOM = Model.get('product.product-production.bom')
        LeadTime = Model.get('production.lead_time')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.save()
        set_user(admin)

        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='Local', default_uom=unit, producible=True)
        local.save()
        component = Template(name='Component', default_uom=unit)
        component.companies.pop()
        component.save()
        shared = Template(name='Shared', default_uom=unit, producible=True)
        shared.companies.pop()
        shared.save()
        product, = shared.products

        common = BOM(name='Shared recipe')
        self.assertEqual([c.id for c in common.companies], [first.id])
        common.companies.pop()
        common.inputs.new(product=component.products[0], quantity=2)
        common.outputs.new(product=product, quantity=1)
        common.save()
        mixed = BOM(name='Restricted co-product')
        mixed.outputs.new(product=product, quantity=1)
        mixed.outputs.new(product=local.products[0], quantity=1)
        mixed.save()
        phantom = BOM(name='Restricted component', phantom=True,
            phantom_quantity=1, phantom_unit=unit)
        phantom.inputs.new(product=local.products[0], quantity=1)
        phantom.save()
        nested = BOM(name='Restricted subassembly')
        nested.inputs.new(phantom_bom=phantom, quantity=1)
        nested.outputs.new(product=product, quantity=1)
        nested.save()

        for bom in [common, mixed, nested]:
            ProductBOM(product=product, bom=bom).save()
            LeadTime(product=product, bom=bom,
                lead_time=timedelta(days=2)).save()
        local_link = ProductBOM(product=local.products[0], bom=mixed)
        local_link.save()
        self.assertEqual(len(ProductBOM.find([])), 4)
        self.assertEqual(len(LeadTime.find([])), 3)
        self.assertEqual(len(BOM.find([])), 4)

        invalid = BOM(name='Incompatible input')
        invalid.companies.append(Company(second.id))
        invalid.inputs.new(product=local.products[0], quantity=1)
        with self.assertRaises(DomainValidationError):
            invalid.save()

        # A shared BOM requires shared inputs, even after editing the product.
        component.companies.append(Company(first.id))
        with self.assertRaises(DomainValidationError):
            component.save()

        # Both companies must have access to every output and phantom BOM.
        for bom in [mixed, nested]:
            bom.companies.append(Company(second.id))
            with self.assertRaises(DomainValidationError):
                bom.save()

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        visible, = BOM.find([])
        self.assertEqual(visible.id, common.id)
        self.assertFalse(visible.companies)
        self.assertEqual([row.bom.id for row in Input.find([])], [common.id])
        self.assertEqual([row.bom.id for row in Output.find([])], [common.id])
        self.assertEqual([row.bom.id for row in ProductBOM.find([])],
            [common.id])
        self.assertEqual([row.bom.id for row in LeadTime.find([])],
            [common.id])
        with self.assertRaises(AccessError):
            ProductBOM.read([local_link.id], ['bom'], config.context)
        variant = Product(product.id)
        self.assertEqual([row.bom.id for row in variant.boms], [common.id])
        self.assertEqual([row.bom.id for row in variant.production_lead_times],
            [common.id])
        for bom in [mixed, phantom, nested]:
            with self.assertRaises(AccessError):
                BOM.read([bom.id], ['name'], config.context)
        self.assertEqual([c.id for c in BOM().companies], [second.id])
        with config.set_context(company=None):
            self.assertFalse(BOM().companies)
