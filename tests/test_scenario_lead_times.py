from datetime import timedelta

from proteus import Model
from trytond.model.exceptions import AccessError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SALE_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction, check_access


class TestLeadTimes(ScenarioTestCase):
    modules = SALE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Configuration = Model.get('product.configuration')
        ProductionLeadTime = Model.get('production.lead_time')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.save()
        set_user(admin)

        configuration = Configuration(1)
        configuration.default_lead_time = timedelta(days=5)
        configuration.save()
        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='Local', default_uom=unit, salable=True,
            producible=True, lead_time=timedelta(days=2))
        local.save()
        shared = Template(name='Shared', default_uom=unit, salable=True,
            producible=True, lead_time=timedelta(days=3))
        shared.companies.pop()
        shared.save()
        variant, = shared.products

        local_time = ProductionLeadTime(product=local.products[0],
            lead_time=timedelta(days=2))
        local_time.save()
        shared_time = ProductionLeadTime(product=shared.products[0],
            lead_time=timedelta(days=3))
        shared_time.save()
        self.assertEqual({row.id for row in ProductionLeadTime.find([])},
            {local_time.id, shared_time.id})

        # The sale module stores lead times in an internal MultiValue model.
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            LeadTime = Pool().get('product.lead_time')
            unassigned, = LeadTime.create([{'lead_time': timedelta(days=1)}])
            restricted, = LeadTime.search([('template', '=', local.id)])
            common, = LeadTime.search([('template', '=', shared.id)])
            self.assertEqual(restricted.lead_time, timedelta(days=2))

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        visible, = ProductionLeadTime.find([])
        self.assertEqual(visible.id, shared_time.id)
        self.assertEqual(visible.lead_time, timedelta(days=3))
        self.assertTrue(visible.product_current_company)
        with self.assertRaises(AccessError):
            ProductionLeadTime.read([local_time.id], ['lead_time'],
                config.context)

        self.assertEqual(Template(shared.id).lead_time, timedelta(days=3))
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            self.assertEqual({row.id for row in LeadTime.search([])},
                {common.id, unassigned.id})
            with self.assertRaises(AccessError):
                LeadTime.read([restricted.id], ['lead_time'])

        set_user(admin)
        shared.lead_time = None
        shared.save()
        set_user(reader)
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            Product = Pool().get('product.product')
            self.assertEqual(Product(variant.id).lead_time_used,
                timedelta(days=5))
