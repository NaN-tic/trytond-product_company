from datetime import date
from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError, DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SERVICE_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestServices(ScenarioTestCase):
    modules = SERVICE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        ContractService = Model.get('contract.service')
        SubscriptionService = Model.get('sale.subscription.service')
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

        unit, = Uom.find([('name', '=', 'Unit')])

        local = Template(name='Local', type='service', default_uom=unit)
        local.save()
        shared = Template(name='Shared', type='service', default_uom=unit)
        shared.companies.pop()
        shared.save()

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()

        for Service, field in [
                (ContractService, 'name'), (SubscriptionService, 'product')]:
            with self.subTest(model=Service.__name__):
                set_user(admin)
                restricted = Service(product=local.products[0])
                common = Service(product=shared.products[0])
                if Service is ContractService:
                    restricted.name = 'Local service'
                    common.name = 'Shared service'
                restricted.save()
                common.save()
                self.assertEqual({s.id for s in Service.find([])},
                    {restricted.id, common.id})

                if Service is ContractService:
                    Contract = Model.get('contract')
                    Line = Model.get('contract.line')
                    start = date(2026, 1, 1)
                    contract = Contract(company=second, party=second.party,
                        freq='monthly', interval=1, start_period_date=start,
                        first_invoice_date=start)
                    line = contract.lines.new(unit_price=Decimal('10'))
                    self.assertEqual(line.company, second)
                    service_field = Line._fields['service']
                    decoder = PYSONDecoder(line._get_eval())
                    context = decoder.decode(service_field['context'])
                    domain = decoder.decode(service_field['domain'])
                    with config.set_context(context):
                        self.assertEqual(Service.find(domain), [common])
                    line.service = common
                    contract.save()
                    line, = contract.lines
                    with self.assertRaises(DomainValidationError):
                        Line.write([line.id], {'service': restricted.id},
                            config.context)

                set_user(reader)
                self.assertEqual([s.id for s in Service.find([])], [common.id])
                with self.assertRaises(AccessError):
                    Service.read([restricted.id], [field], config.context)
