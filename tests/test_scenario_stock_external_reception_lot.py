from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    STOCK_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestStockExternalReceptionLot(ScenarioTestCase):
    modules = STOCK_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Lot = Model.get('stock.lot')
        Party = Model.get('party.party')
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
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()
        shared_lot = Lot(number='SHARED', product=shared.products[0])
        shared_lot.save()
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit)
            other.save()
            product, = other.products
            other_lot = Lot(number='OTHER', product=product)
            other_lot.save()
            reception = Reception(party=party)
            reception.save()

        self.assertEqual(config.context['company'], first.id)
        self.assertEqual([lot.id for lot in Lot.find([])], [shared_lot.id])
        line = Line(reception=Reception(reception.id), product=product,
            quantity=2)
        field = Line._fields['lot']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            lot, = Lot.find(decoder.decode(field['domain']))
            self.assertEqual(lot.id, other_lot.id)
        line.lot = lot
        line.save()
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'lot': shared_lot.id}, config.context)

        with config.set_context(company=second.id):
            reception = Reception(reception.id)
            reception.click('receive')
            reception.click('done')
            shipment, = reception.shipments
            move, = shipment.moves
            self.assertEqual(move.company.id, second.id)
            self.assertEqual(move.product.id, product.id)
            self.assertEqual(move.lot.id, other_lot.id)
