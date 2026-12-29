from proteus import Model
from trytond.model.exceptions import AccessError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    STOCK_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestProductLocations(ScenarioTestCase):
    modules = STOCK_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Location = Model.get('stock.location')
        Place = Model.get('stock.product.location.place')
        Position = Model.get('product.position')
        ProductLocation = Model.get('stock.product.location')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.save()
        set_user(admin)

        unit, = Uom.find([('name', '=', 'Unit')])

        local = Template(name='Local', default_uom=unit)
        local.save()
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()

        warehouse, = Location.find([('code', '=', 'WH')])
        storage, = Location.find([('code', '=', 'STO')])
        positions = {}
        locations = {}
        places = {}
        for template, position in [(local, 'A1'), (shared, 'A2')]:
            row = Position(template=template, warehouse=warehouse,
                position=position)
            row.save()
            positions[template.id] = {row.id}

            general = ProductLocation(template=template, warehouse=warehouse,
                location=warehouse.storage_location)
            general.save()
            variant = ProductLocation(product=template.products[0],
                warehouse=warehouse, location=warehouse.storage_location)
            variant.save()
            locations[template.id] = {general.id, variant.id}

            general = Place(template=template, location=storage, place='A1')
            general.save()
            variant = Place(product=template.products[0], location=storage,
                place='A2')
            variant.save()
            places[template.id] = {general.id, variant.id}

        records = [
            (Position, positions, 'position'),
            (ProductLocation, locations, 'location'),
            (Place, places, 'place'),
            ]
        for LocationModel, by_template, field in records:
            with self.subTest(model=LocationModel.__name__, user='admin'):
                self.assertEqual({row.id for row in LocationModel.find([])},
                    by_template[local.id] | by_template[shared.id])

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        for LocationModel, by_template, field in records:
            with self.subTest(model=LocationModel.__name__, user='reader'):
                visible = LocationModel.find([])
                self.assertEqual({row.id for row in visible},
                    by_template[shared.id])
                for row in visible:
                    self.assertTrue(row.product_current_company)
                for record_id in by_template[local.id]:
                    with self.assertRaises(AccessError):
                        LocationModel.read([record_id], [field],
                            config.context)
