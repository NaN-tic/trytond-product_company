from datetime import timedelta
from xml.etree import ElementTree

from proteus import Model, Wizard
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    UPGRADE_BOM_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestBOMCompanies(ScenarioTestCase):
    modules = UPGRADE_BOM_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company)
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        BOM = Model.get('production.bom')
        Routing = Model.get('production.routing')
        unit, = Uom.find([('name', '=', 'Unit')])
        template = Template(name='Existing product', default_uom=unit,
            producible=True)
        template.save()
        existing = BOM(name='Existing BOM')
        existing.outputs.new(product=template.products[0], quantity=1)
        existing.save()
        routing = Routing(name='Existing routing')
        routing.boms.append(existing)
        routing.save()

        Module = Model.get('ir.module')
        module, = Module.find([('name', '=', 'product_company')])
        Module.click([module], 'activate')
        Wizard('ir.module.activate_upgrade').execute('upgrade')
        Model.reset()
        set_user(config.user)
        Company = Model.get('company.company')
        Group = Model.get('res.group')
        User = Model.get('res.user')
        BOM = Model.get('production.bom')
        Routing = Model.get('production.routing')
        ProductBOM = Model.get('product.product-production.bom')
        LeadTime = Model.get('production.lead_time')
        Template = Model.get('product.template')
        first, = Company.find([])
        create_company()
        second, = Company.find([('id', '!=', first.id)])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.save()
        set_user(admin)

        bom, = BOM.find([])
        self.assertEqual(bom.id, existing.id)
        self.assertFalse(bom.companies)
        self.assertEqual(bom.outputs[0].product.template.id, template.id)
        routing, = Routing.find([])
        self.assertNotIn('supplier_service', Routing._fields)
        self.assertFalse(routing.companies)
        self.assertEqual(list(routing.boms), [bom])

        # A legacy BOM stays listed even if its product is restricted.
        with Transaction().start(config.database_name, config.user):
            TemplateCompany = Pool().get('product.template-company')
            TemplateCompany.create([{
                        'template': template.id,
                        'company': first.id,
                        }])
        with config.set_context(company=second.id):
            visible, = BOM.find([])
            self.assertEqual(visible.name, 'Existing BOM')
            with self.assertRaises(AccessError):
                _ = visible.outputs[0].product.rec_name

        bom.companies.extend([Company(first.id), Company(second.id)])
        with self.assertRaises(DomainValidationError):
            bom.save()
        bom = BOM(existing.id)
        self.assertEqual(bom.outputs[0].product.rec_name, 'Existing product')
        bom.companies.append(Company(first.id))
        bom.save()
        template = Template(template.id)
        template.companies.pop()
        template.save()
        with config.set_context(company=second.id):
            self.assertFalse(BOM.find([]))
            self.assertEqual([c.id for c in BOM().companies], [second.id])
            self.assertEqual(list(Routing().companies), [second])
            other = Routing(name='Other')
            other.save()
            with self.assertRaises(AccessError):
                Routing.write([other.id], {'boms': [('add', [bom.id])]},
                    config.context)
        with self.assertRaises(AccessError):
            BOM.write([bom.id], {'routings': [('add', [other.id])]},
                config.context)

        # Editing the BOM does not require company administration rights.
        with Transaction().start(config.database_name, config.user):
            ModelData = Pool().get('ir.model.data')
            group_id = ModelData.get_id('production', 'group_production_admin')
        editor = User(name='BOM editor', login='bom_editor', company=first)
        editor.companies.extend([Company(first.id), Company(second.id)])
        editor.groups.append(Group(group_id))
        editor.save()
        set_user(editor)
        for Document in [BOM, Routing]:
            form = Document.fields_view_get(None, 'form', config.context)
            arch = ElementTree.fromstring(form['arch'])
            self.assertIsNotNone(arch.find(
                    "./notebook/page[@id='companies']/field"
                    "[@name='companies']"))
            self.assertFalse(form['fields']['companies']['readonly'])
        routing = Routing(routing.id)
        routing.companies.append(Company(first.id))
        routing.save()
        bom = BOM(existing.id)
        bom.companies.append(Company(second.id))
        bom.save()
        self.assertEqual({c.id for c in BOM(existing.id).companies},
            {first.id, second.id})
        bom.companies.pop(bom.companies.index(Company(second.id)))
        bom.save()
        self.assertEqual([c.id for c in BOM(existing.id).companies],
            [first.id])
        bom.companies.append(Company(second.id))
        bom.save()

        set_user(admin)
        template = Template(template.id)
        product, = template.products
        for Link in [ProductBOM, LeadTime]:
            for route in [routing, None]:
                link = Link(product=product, bom=bom, routing=route)
                if Link is LeadTime:
                    link.lead_time = timedelta(days=1)
                link.save()
            self.assertEqual(len(Link.find([])), 2)
        with config.set_context(company=second.id):
            self.assertEqual(list(Routing.find([])), [other])
            with self.assertRaises(DomainValidationError):
                BOM.write([bom.id], {'companies': [('remove', [first.id])]},
                    config.context)
            for Link in [ProductBOM, LeadTime]:
                visible, = Link.find([])
                self.assertIsNone(visible.routing)

        template.companies.extend([Company(first.id), Company(second.id)])
        template.save()
        template.companies.pop(template.companies.index(Company(second.id)))
        with self.assertRaises(DomainValidationError):
            template.save()
        self.assertEqual({c.id for c in Template(template.id).companies},
            {first.id, second.id})

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        visible, = BOM.find([])
        self.assertEqual(visible.id, bom.id)
        self.assertEqual(visible.outputs[0].product.template.id, template.id)
