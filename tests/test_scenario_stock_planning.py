import datetime as dt

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    TRADE_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestStockPlanning(ScenarioTestCase):
    modules = TRADE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Forecast = Model.get('stock.forecast')
        ForecastLine = Model.get('stock.forecast.line')
        Inventory = Model.get('stock.inventory')
        InventoryLine = Model.get('stock.inventory.line')
        Location = Model.get('stock.location')
        Plan = Model.get('stock.plan')
        PlanLine = Model.get('stock.plan.line')
        Product = Model.get('product.product')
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
        customer, = Location.find([('code', '=', 'CUS')])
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

        self.assertEqual(config.context['company'], first.id)
        tomorrow = dt.date.today() + dt.timedelta(days=1)
        forecast = Forecast(company=second, destination=customer,
            from_date=tomorrow, to_date=tomorrow)
        plan = Plan(company=second)
        for document, Line in [(forecast, ForecastLine), (plan, PlanLine)]:
            with self.subTest(model=Line.__name__):
                line = document.lines.new(quantity=2)
                field = Line._fields['product']
                decoder = PYSONDecoder(line._get_eval())
                with config.set_context(decoder.decode(field['context'])):
                    products = Product.find(decoder.decode(field['domain']))
                    self.assertEqual({p.id for p in products},
                        {other_product.id, shared_product.id})
                line.product = local_product
                with self.assertRaises(DomainValidationError):
                    document.save()
                line.product = other_product
                document.save()
                line, = document.lines
                with self.assertRaises(DomainValidationError):
                    Line.write([line.id], {'product': local_product.id},
                        config.context)
                with self.assertRaises(DomainValidationError):
                    type(document).write([document.id], {'company': first.id},
                        config.context)
                Line.write([line.id], {'product': shared_product.id},
                    config.context)
                type(document).write([document.id], {'company': first.id},
                    config.context)
                self.assertEqual(Line(line.id).company.id, first.id)

        # Generate a forecast move and calculate a new plan for its company.
        forecast = Forecast(forecast.id)
        forecast.company = second
        line, = forecast.lines
        line.product = other_product
        forecast.click('confirm')
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            StockForecast = Pool().get('stock.forecast')
            StockForecast.create_moves([StockForecast(forecast.id)])
        line, = Forecast(forecast.id).lines
        move, = line.moves
        self.assertEqual(move.company.id, second.id)
        self.assertEqual(move.product.id, other_product.id)

        calculated = Plan(company=second)
        calculated.click('calculate')
        generated, = calculated.lines
        self.assertEqual(generated.company.id, second.id)
        self.assertEqual(generated.product.id, other_product.id)
        self.assertEqual(generated.destination.id, move.id)

        # Count actual stock separately from the planned moves.
        storage, = Location.find([('code', '=', 'STO')])
        with config.set_context(company=second.id):
            Template(name='Service', type='service', default_uom=unit).save()

        self.assertEqual(config.context['company'], first.id)
        inventory = Inventory(company=second, location=storage)
        line = inventory.lines.new(quantity=3)
        field = InventoryLine._fields['product']
        decoder = PYSONDecoder(line._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})

        line.product = local_product
        with self.assertRaises(DomainValidationError):
            inventory.save()
        line.product = other_product
        inventory.save()
        line, = inventory.lines
        with self.assertRaises(DomainValidationError):
            InventoryLine.write([line.id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Inventory.write([inventory.id], {'company': first.id},
                config.context)

        inventory.click('confirm')
        self.assertEqual(inventory.state, 'done')
        line, = inventory.lines
        move, = line.moves
        self.assertEqual(move.company.id, second.id)
        self.assertEqual(move.product.id, other_product.id)

        # Both companies use the same storage location.
        local_inventory = Inventory(company=first, location=storage)
        local_inventory.lines.new(product=local_product, quantity=5)
        local_inventory.click('confirm')
        recount = Inventory(company=second, location=storage)
        recount.click('complete_lines')
        generated, = recount.lines
        self.assertEqual(generated.product.id, other_product.id)
        self.assertEqual(generated.expected_quantity, 3)

        count = recount.click('do_count')
        self.assertEqual(count.form.company.id, second.id)
        field = count.form._fields['search']
        decoder = PYSONDecoder(count.form._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(
                decoder.decode(field['domain'])['product.product'])
            self.assertEqual({p.id for p in products},
                {other_product.id, shared_product.id})
        count.form.search = other_product
        count.execute('quantity')
        self.assertEqual(count.form.line.id, generated.id)
        count.form.quantity = 3
        count.execute('add')
        self.assertEqual(count.form.company.id, second.id)
        count.execute('end')
        self.assertEqual(InventoryLine(generated.id).quantity, 3)
        self.assertEqual(config.context['company'], first.id)

        draft = Inventory(company=second, location=storage)
        draft.lines.new(product=shared_product, quantity=1)
        draft.save()
        Inventory.write([draft.id], {'company': first.id}, config.context)
        shared_line, = Inventory(draft.id).lines
        self.assertEqual(shared_line.company.id, first.id)
        self.assertEqual(shared_line.product.id, shared_product.id)
