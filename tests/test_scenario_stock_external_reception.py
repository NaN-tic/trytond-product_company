from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    PLANNING_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestStockExternalReception(ScenarioTestCase):
    modules = PLANNING_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Party = Model.get('party.party')
        Product = Model.get('product.product')
        Reception = Model.get('stock.external.reception')
        Line = Model.get('stock.external.reception.line')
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

        party = Party(name='Customer')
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
            other = Template(name='Other', default_uom=unit)
            other.save()
            other_product, = other.products
            reception = Reception(party=party)
            reception.save()

        # A standalone line starts with the active company.
        self.assertNotIn('lot', Line._fields)
        line = Line(description='Unassigned', quantity=2)
        self.assertEqual(line.company.id, first.id)
        line.save()
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'product': other_product.id,
                    'unit': unit.id}, config.context)
        line.product = local_product
        line.save()
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'reception': reception.id}, config.context)

        # The reception takes precedence once linked.
        line.reception = Reception(reception.id)
        self.assertEqual(line.company.id, second.id)
        field = Line._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})
        line.product = other_product
        line.save()
        with self.assertRaises(DomainValidationError):
            Reception.write([reception.id], {'company': first.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'reception': None}, config.context)

        with config.set_context(company=second.id):
            reception = Reception(reception.id)
            reception.click('receive')
            reception.click('done')
            shipment, = reception.shipments
            move, = shipment.moves
            self.assertEqual(move.company.id, second.id)
            self.assertEqual(move.product.id, other_product.id)
