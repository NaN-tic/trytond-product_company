from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    STOCK_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestStockLot(ScenarioTestCase):
    modules = STOCK_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        CostHistory = Model.get('product.product.cost_history')
        Group = Model.get('res.group')
        Inventory = Model.get('stock.inventory')
        InventoryLine = Model.get('stock.inventory.line')
        Location = Model.get('stock.location')
        Lot = Model.get('stock.lot')
        LotTrace = Model.get('stock.lot.trace')
        LotsByLocations = Model.get('stock.lots_by_locations')
        Move = Model.get('stock.move')
        Product = Model.get('product.product')
        ProductsByLocations = Model.get('stock.products_by_locations')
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
        local = Template(name='Local', default_uom=unit)
        local.save()
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()
        local_lot = Lot(number='LOCAL', product=local.products[0])
        local_lot.save()
        shared_lot = Lot(number='SHARED', product=shared.products[0])
        shared_lot.save()
        self.assertEqual({lot.id for lot in Lot.find([])},
            {local_lot.id, shared_lot.id})

        # The lot selector follows the move even with another company active.
        storage, = Location.find([('code', '=', 'STO')])
        output, = Location.find([('code', '=', 'OUT')])
        with config.set_context(company=second.id):
            self.assertEqual([lot.id for lot in Lot.find([])], [shared_lot.id])
            move = Move(company=first, product=local.products[0], quantity=1,
                from_location=storage, to_location=output)
            field = Move._fields['lot']
            decoder = PYSONDecoder(move._get_eval())
            with config.set_context(decoder.decode(field['context'])):
                lot, = Lot.find(decoder.decode(field['domain']))
            self.assertEqual(lot.id, local_lot.id)
            move.lot = lot
            move.save()
            self.assertEqual(move.lot.id, local_lot.id)

            inventory = Inventory(company=first, location=storage)
            line = inventory.lines.new(product=local.products[0], quantity=2)
            field = InventoryLine._fields['lot']
            decoder = PYSONDecoder(line._get_eval())
            with config.set_context(decoder.decode(field['context'])):
                lot, = Lot.find(decoder.decode(field['domain']))
            self.assertEqual(lot.id, local_lot.id)
            line.lot = lot
            inventory.click('confirm')
            recount = Inventory(company=first, location=storage)
            recount.click('complete_lines')
            generated, = recount.lines
            self.assertEqual(generated.lot.id, local_lot.id)
            self.assertEqual(generated.expected_quantity, 2)

            count = recount.click('do_count')
            self.assertEqual(count.form.company.id, first.id)
            field = count.form._fields['search']
            decoder = PYSONDecoder(count.form._get_eval())
            with config.set_context(decoder.decode(field['context'])):
                domain = decoder.decode(field['domain'])
                lots = Lot.find(domain.get('stock.lot', []))
                self.assertEqual({lot.id for lot in lots},
                    {local_lot.id, shared_lot.id})
            count.form.search = local_lot
            count.execute('quantity')
            self.assertEqual(count.form.line.id, generated.id)
            self.assertEqual(count.form.lot.id, local_lot.id)
            count.form.quantity = 2
            count.execute('add')
            count.execute('end')
            self.assertEqual(InventoryLine(generated.id).quantity, 2)
            self.assertEqual(config.context['company'], second.id)

        # Set both costs before the first stock move locks direct edits.
        for company, cost in [(first, 10), (second, 20)]:
            with config.set_context(company=company.id):
                product = Product(shared.products[0].id)
                product.cost_price = Decimal(cost)
                product.save()

        # Both location reports follow the active company, even with the
        # company filter set to all.
        for company, quantity in [(first, 3), (second, 7)]:
            with config.set_context(company=company.id):
                inventory = Inventory(company=company, location=storage)
                inventory.lines.new(product=shared.products[0],
                    lot=shared_lot, quantity=quantity)
                inventory.click('confirm')

        for Report in [ProductsByLocations, LotsByLocations]:
            with config.set_context(company=first.id, locations=[storage.id]):
                rows = {r.product.id: r for r in Report.find([])}
                self.assertEqual(set(rows),
                    {local.products[0].id, shared.products[0].id})
                local_row = rows[local.products[0].id]
                self.assertEqual(local_row.quantity, 2)
                self.assertEqual(rows[shared.products[0].id].quantity, 3)
            with config.set_context(company=second.id, locations=[storage.id]):
                row, = Report.find([])
                self.assertEqual(row.product.id, shared.products[0].id)
                self.assertEqual(row.quantity, 7)
                self.assertEqual(row.forecast_quantity, 7)
                if Report is LotsByLocations:
                    self.assertEqual(row.lot.id, shared_lot.id)
                with self.assertRaises(AccessError):
                    Report.read([local_row.id], ['quantity'], config.context)

        # The same goods have different movement costs in each company.
        domain = [('product', '=', shared.products[0].id)]
        history, = CostHistory.find(domain)
        self.assertEqual(history.cost_price, Decimal(10))
        with config.set_context(company=second.id):
            history, = CostHistory.find(domain)
            self.assertEqual(history.cost_price, Decimal(20))

        # Service costs come from price history, independent of stock moves.
        service = Template(name='Service', type='service', default_uom=unit)
        service.companies.append(Company(second.id))
        service.save()
        variant, = service.products
        domain = [('product', '=', variant.id)]
        for company, cost in [(first, 30), (second, 40)]:
            with config.set_context(company=company.id):
                product = Product(variant.id)
                product.cost_price = Decimal(cost)
                product.save()
        with config.set_context(company=second.id):
            second_history, = CostHistory.find(domain)
            self.assertEqual(second_history.cost_price, Decimal(40))
        Template.write([service.id], {
                'companies': [('remove', [second.id])],
                }, config.context)
        history, = CostHistory.find(domain)
        self.assertEqual(history.cost_price, Decimal(30))
        with config.set_context(company=second.id):
            self.assertFalse(CostHistory.find(domain))
            with self.assertRaises(AccessError):
                CostHistory.read([second_history.id], ['cost_price'],
                    config.context)

        # A trace reads its lot in the move's company, in both directions.
        recount = Inventory(recount.id)
        line, = recount.lines
        line.quantity = 1
        recount.click('confirm')
        with config.set_context(company=second.id):
            incoming, = LotTrace.find([
                    ('lot', '=', local_lot.id),
                    ('to_location', '=', storage.id),
                    ])
            outgoing, = incoming.upward_traces
            self.assertEqual(outgoing.document.id, recount.id)
            origin, = outgoing.downward_traces
            self.assertEqual(origin.id, incoming.id)
            traces = LotTrace.read([incoming.id, outgoing.id],
                ['lot.rec_name'], config.context)
            self.assertEqual([t['lot.']['rec_name'] for t in traces],
                ['LOCAL', 'LOCAL'])

        stock_group, = Group.find([('name', '=', 'Stock')])
        employee = User(name='Warehouse', login='warehouse', company=second)
        employee.companies.append(Company(second.id))
        employee.groups.append(stock_group)
        employee.save()
        catalog_group, = Group.find([('name', '=', 'Product Administration')])
        editor = User(name='Catalog', login='catalog', company=second)
        editor.companies.append(Company(second.id))
        editor.groups.append(catalog_group)
        editor.save()

        set_user(employee)
        self.assertFalse(LotTrace.find([('id', '=', outgoing.id)]))
        self.assertEqual([lot.id for lot in Lot.find([])], [shared_lot.id])
        self.assertTrue(Lot(shared_lot.id).product_current_company)
        with self.assertRaises(AccessError):
            Lot.read([local_lot.id], ['number'], config.context)
        set_user(editor)
        with self.assertRaises(AccessError):
            Lot.find([])
        with self.assertRaises(AccessError):
            LotsByLocations.find([])
