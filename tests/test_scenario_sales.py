from datetime import date, datetime, timedelta
from decimal import Decimal
from unittest.mock import patch

from proteus import Model, Wizard, _EvalEnvironment
from proteus.pyson import PYSONDecoder
from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SALE_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction, check_access


class TestSales(ScenarioTestCase):
    modules = SALE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Party = Model.get('party.party')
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

        self.unit, = Uom.find([('name', '=', 'Unit')])
        category = Category(name='Goods', accounting=True)
        category.save()
        local = Template(name='Local', default_uom=self.unit, salable=True,
            account_category=category, list_price=Decimal('10'))
        local.save()
        self.local, = local.products
        shared = Template(name='Shared', default_uom=self.unit, salable=True)
        shared.companies.pop()
        shared.save()
        self.shared, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=self.unit, salable=True,
                account_category=category, list_price=Decimal('10'))
            other.packages.new(name='Box', quantity=6, is_default=True)
            other.save()
            self.other, = other.products
        both = Template(name='Both', default_uom=self.unit, salable=True)
        both.companies.append(Company(second.id))
        both.save()
        self.both, = both.products

        customer = Party(name='Customer')
        customer.save()
        with self.subTest(model='sale.line'):
            self._check_sale(config, first, second, customer)
        with self.subTest(model='sale.blanket_agreement.line'):
            self._check_agreement(config, first, second, customer)
        with self.subTest(model='sale.opportunity.line'):
            self._check_opportunity(config, first, second, customer)
        with self.subTest(model='sale.point.sale.line'):
            self._check_point(config, first, second)
        with self.subTest(model='product.gross_price'):
            self._check_gross_price(config, first, second)
        with self.subTest(model='sale.promotion'):
            self._check_promotions(config, first, second)
        with self.subTest(model='sale.extra.line'):
            self._check_extras(config, first, second)
        with self.subTest(model='sales.forecast.line'):
            self._check_forecast(config, first, second)
        with self.subTest(model='sales.forecast.comparison'):
            self._check_comparison(config, first, second)
        with self.subTest(model='sales.forecast.manual_line'):
            self._check_manual_forecast(config, first, second)
        with self.subTest(model='sales.forecast.sale_history'):
            self._check_sale_history(config, first, second)
        with self.subTest(model='sales.forecast.event_result'):
            self._check_event_results(config, first, second)
        with self.subTest(model='sales.forecast.calculation'):
            self._check_forecast_growth(config, first, second)
        with self.subTest(field='sale_forecast_reference_product'):
            self._check_forecast_reference(config, first, second)

    def _check_promotions(self, config, first, second):
        Product = Model.get('product.product')
        Promotion = Model.get('sale.promotion')
        Line = Model.get('sale.promotion.nxm.line')
        Template = Model.get('product.template')

        self.assertEqual(config.context['company'], first.id)
        promotion = Promotion(name='Discount', company=second,
            formula='unit_price * 0.9')
        self.assertEqual(set(promotion.products.find()),
            {self.other, self.shared, self.both})
        promotion.save()
        with self.assertRaises(DomainValidationError):
            Promotion.write([promotion.id], {
                    'products': [('add', [self.local.id])],
                    }, config.context)
        promotion.products.extend([
                Product(self.other.id), Product(self.shared.id)])
        promotion.save()
        with self.assertRaises(DomainValidationError):
            Promotion.write([promotion.id], {'company': first.id},
                config.context)
        Promotion.write([promotion.id], {'active': False}, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([self.shared.template.id], {
                    'companies': [('add', [first.id])],
                    }, config.context)
        # A restricted company filter must not invalidate a compatible link.
        context = dict(config.context, _companies=[first.id])
        with Transaction().start(config.database_name, config.user,
                context=context):
            ServerTemplate = Pool().get('product.template')
            shared = ServerTemplate(self.shared.template.id)
            ServerTemplate.write([shared], {
                    'companies': [('add', [first.id, second.id])],
                    })
            ServerTemplate.write([shared], {
                    'companies': [('remove', [first.id, second.id])],
                    })

        nxm = Promotion(name='5+1', company=second, unit=self.unit, nxm=True)
        line = nxm.nxm_lines.new()
        self._check_products(config, line)
        line.product = self.other
        self.assertEqual(line.default_package.name, 'Box')
        line.package_quantity = 5
        line.free_package_quantity = 1
        nxm.save()
        line, = nxm.nxm_lines
        self.assertEqual(line.free_quantity, 6)
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'product': self.local.id}, config.context)
        with self.assertRaises(DomainValidationError):
            Promotion.write([nxm.id], {'company': first.id}, config.context)
        nxm.nxm_lines.new(product=self.both, quantity=5, free_quantity=1)
        nxm.save()
        with self.assertRaises(DomainValidationError):
            Template.write([self.both.template.id], {
                    'companies': [('remove', [second.id])],
                    }, config.context)

    def _check_extras(self, config, first, second):
        Extra = Model.get('sale.extra')
        Line = Model.get('sale.extra.line')
        Template = Model.get('product.template')

        extra = Extra(name='Gift', company=second)
        line = extra.lines.new(quantity=1, free=True)
        self._check_products(config, line)
        line.product = self.other
        extra.save()
        line, = extra.lines
        with self.assertRaises(DomainValidationError):
            Line.write([line.id], {'product': self.local.id}, config.context)
        with self.assertRaises(DomainValidationError):
            Extra.write([extra.id], {'company': first.id}, config.context)
        template = self.local.template.id
        Template.write([template], {'companies': [('add', [second.id])]},
            config.context)
        Line.write([line.id], {'product': self.local.id}, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([template], {
                    'companies': [('remove', [second.id])],
                    }, config.context)
        Line.write([line.id], {'product': self.other.id}, config.context)
        Template.write([template], {'companies': [('remove', [second.id])]},
            config.context)

    def _check_gross_price(self, config, first, second):
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        template = self.both.template.id
        prices = {}
        for company, amount in [(first, Decimal(12)), (second, Decimal(20))]:
            with config.set_context(company=company.id):
                Template.write([template], {'gross_price': amount},
                    config.context)
                self.assertEqual(Product(self.both.id).gross_price_used,
                    amount)
                Product.write([self.both.id], {'gross_price': amount + 1},
                    config.context)
                self.assertEqual(Product(self.both.id).gross_price_used,
                    amount + 1)
                # The MultiValue model has no Proteus read interface.
                with Transaction().start(config.database_name, config.user,
                        context=config.context), check_access():
                    Price = Pool().get('product.gross_price')
                    rows = Price.search([('template', '=', template)])
                    self.assertCountEqual([row.gross_price for row in rows],
                        [amount, amount + 1])
                    prices[company.id] = [row.id for row in rows]

        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            with self.assertRaises(AccessError):
                Price.read(prices[second.id], ['gross_price'])

        Template.write([template], {'companies': [('remove', [second.id])]},
            config.context)
        self.assertEqual(Product(self.both.id).gross_price_used, Decimal(13))
        context = dict(config.context, company=second.id)
        with Transaction().start(config.database_name, config.user,
                context=context), check_access():
            self.assertFalse(Price.search([('template', '=', template)]))
        for company, values in [
                (first, {'company': second.id}),
                (second, {'gross_price': Decimal(99)})]:
            with self.assertRaises(DomainValidationError):
                with Transaction().start(config.database_name, config.user,
                        context=config.context):
                    Price.write(Price.browse(prices[company.id]), values)

        Template.write([template], {'companies': [('add', [second.id])]},
            config.context)
        with config.set_context(company=second.id):
            self.assertEqual(Template(template).gross_price, Decimal(20))
            self.assertEqual(Product(self.both.id).gross_price_used,
                Decimal(21))

    def _check_forecast_reference(self, config, first, second):
        Company = Model.get('company.company')
        Template = Model.get('product.template')
        User = Model.get('res.user')
        name = 'sale_forecast_reference_product'
        local = self.local.template
        shared = self.shared.template
        reference = Template(name='Reference', default_uom=self.unit,
            salable=True)
        reference.companies.append(Company(second.id))
        reference.save()

        launch = Template(name='Launch', default_uom=self.unit, salable=True,
            sale_forecast_method='new_product',
            sale_forecast_new_product_source='reference_product',
            sale_forecast_new_product_increase_percentage=0.1)
        # An unsaved template uses the assignments on the form.
        field = Template._fields[name]
        launch.companies.append(Company(second.id))
        decoder = PYSONDecoder(dict(
                launch._get_eval(), context=config.context))
        with config.set_context(decoder.decode(field['context'])):
            options = Template.find([
                    ('id', 'in', [local.id, shared.id, reference.id]),
                    decoder.decode(field['domain']),
                    ])
            self.assertEqual(set(options), {shared, reference})
        launch.sale_forecast_reference_product = local
        with self.assertRaises(DomainValidationError):
            launch.save()
        launch.companies.pop()
        launch.save()
        with self.assertRaises(DomainValidationError):
            Template.write([launch.id], {
                    'companies': [('add', [second.id])],
                    }, config.context)
        Template.write([launch.id], {
                'companies': [('add', [second.id])], name: reference.id,
                }, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([reference.id], {
                    'companies': [('remove', [second.id])],
                    }, config.context)

        # A company hidden from the editor still restricts the selector.
        admin = config.user
        editor, = User.copy([admin], config.context)
        User.write([editor], {'companies': [('remove', [second.id])]},
            config.context)
        set_user(editor)
        try:
            row, = Template.read([launch.id],
                ['companies', 'default_uom_category'], config.context)
            self.assertEqual(list(row['companies']), [first.id])
            decoder = PYSONDecoder(dict(row, context=config.context))
            with config.set_context(decoder.decode(field['context'])):
                options = Template.find([
                        ('id', 'in', [local.id, shared.id, reference.id]),
                        decoder.decode(field['domain']),
                        ])
                self.assertEqual(set(options), {shared, reference})
            with self.assertRaises(DomainValidationError):
                Template.write([launch.id], {name: local.id}, config.context)
        finally:
            set_user(admin)

        # A shared launch needs a shared reference, even with two companies.
        remove = [('remove', [first.id, second.id])]
        with self.assertRaises(DomainValidationError):
            Template.write([launch.id], {'companies': remove}, config.context)
        Template.write([launch.id], {'companies': remove, name: shared.id},
            config.context)
        self.assertFalse(Template(launch.id).companies)
        with self.assertRaises(DomainValidationError):
            Template.write([shared.id], {
                    'companies': [('add', [first.id, second.id])],
                    }, config.context)

    def _check_forecast_growth(self, config, first, second):
        Calculation = Model.get('sales.forecast.calculation')
        Category = Model.get('product.category')
        History = Model.get('sales.forecast.sale_history')
        Template = Model.get('product.template')
        root = Category(name='Forecast families')
        root.save()
        families = {}
        for company, product in [(first, self.local), (second, self.other)]:
            family = Category(name=product.name, parent=root)
            family.save()
            families[company.id] = family.id
            with config.set_context(company=company.id):
                template = Template(product.template.id)
                template.categories.append(family)
                template.save()

        self.assertEqual(config.context['company'], first.id)
        calculation = Calculation(1)
        calculation.company = second
        calculation.family_category = root
        while calculation.product_templates:
            calculation.product_templates.pop()
        calculation.start_date = date(2030, 2, 1)
        calculation.end_date = date(2030, 2, 28)
        calculation.save()
        family_line, = calculation.category_increase_lines
        self.assertEqual(family_line.category.id, families[second.id])
        family_line.percentage = 0.15
        calculation.save()
        calculation.click('load_general_categories')
        family_line, = calculation.category_increase_lines
        self.assertEqual(family_line.percentage, 0.15)

        History.create([{
                    'company': second.id,
                    'product_template': self.other.template.id,
                    'date': day, 'quantity': quantity,
                    'computed_at': datetime.now(),
                    } for day, quantity in [
                        (date(2029, 1, 1), 31), (date(2029, 2, 1), 56),
                        (date(2030, 1, 1), 62), (date(2030, 2, 1), 84),
                        ]], config.context)

        # February is closed only in the calculation company's time zone.
        def today():
            if Transaction().context['company'] == second.id:
                return date(2030, 3, 1)
            return date(2030, 2, 28)

        with patch.object(config.pool.get('ir.date'), 'today',
                side_effect=today):
            calculation.reload()
            family_line, = calculation.category_increase_lines
            product_line, = calculation.product_increase_lines
            for record in [calculation, family_line, product_line]:
                self.assertAlmostEqual(record.previous_year_growth, 59 / 87)
                self.assertAlmostEqual(record.previous_month_growth, 0.5)
                self.assertAlmostEqual(record.selected_period_growth, 1)

        calculation.product_increase_lines.remove(product_line)
        calculation.save()
        # A company-only change must also refresh the available families.
        for company in [first, second]:
            calculation.company = company
            calculation.save()
            line, = calculation.category_increase_lines
            self.assertEqual(line.category.id, families[company.id])
        self.assertEqual(config.context['company'], first.id)

    def _check_event_results(self, config, first, second):
        Calendar = Model.get('sales.forecast.calendar')
        DayProduct = Model.get('sales.forecast.calendar.day.product')
        Result = Model.get('sales.forecast.event_result')
        calendar = Calendar(name='Shared calendar')
        day = calendar.day_lines.new(date=date(2026, 1, 13),
            day_type='product_day')
        units = {}
        for quantity, product in enumerate(
                [self.local, self.shared, self.both], start=1):
            day.product_lines.new(product_template=product.template,
                units=quantity)
            units[product.template.id] = quantity
        special = calendar.day_lines.new(date=date(2026, 1, 14),
            day_type='special_sale')
        special.special_lines.new(
            scope='all_products', increase_percentage=0.1)
        calendar.save()

        day, = [d for d in calendar.day_lines if d.day_type == 'product_day']
        values = {
            'calendar_day': day.id, 'product_template': self.other.template.id,
            'units': 4,
            }
        with self.assertRaises(AccessError):
            DayProduct.create([values], config.context)
        with config.set_context(company=second.id):
            DayProduct.create([values], config.context)
        units[self.other.template.id] = values['units']

        for company in [first, second]:
            with config.set_context(company=company.id):
                Calendar(calendar.id).click('calculate_event_results')

        for company, excluded in [(first, self.other), (second, self.local)]:
            expected = set(units) - {excluded.template.id}
            with config.set_context(company=company.id):
                lines = DayProduct.find([('calendar_day', '=', day.id)])
                self.assertCountEqual(
                    [line.product_template.id for line in lines], expected)
            results = Result.find([
                    ('calendar_day.calendar', '=', calendar.id),
                    ('company', '=', company.id),
                    ('product_template', 'in', list(units)),
                    ])
            days = [r for r in results if r.origin == 'product_day']
            self.assertCountEqual(
                [(r.product_template.id, r.units) for r in days],
                [(t, units[t]) for t in expected])
            self.assertCountEqual([r.product_template.id for r in results
                    if r.origin == 'special_sale'], expected)

        other, = Result.find([
                ('calendar_day.calendar', '=', calendar.id),
                ('company', '=', second.id),
                ('product_template', '=', self.other.template.id),
                ('origin', '=', 'product_day'),
                ])
        for values in [{'company': first.id},
                {'product_template': self.local.template.id}]:
            with self.assertRaises(DomainValidationError):
                with Transaction().start(config.database_name, config.user,
                        context=config.context):
                    Stored = Pool().get('sales.forecast.event_result')
                    Stored.write([Stored(other.id)], values)

    def _check_sale_history(self, config, first, second):
        History = Model.get('sales.forecast.sale_history')
        self.assertEqual(config.context['company'], first.id)
        values = {
            'company': second.id, 'product_template': self.local.template.id,
            'date': date(2025, 1, 1), 'quantity': 5,
            'computed_at': datetime.now(),
            }
        with self.assertRaises(DomainValidationError):
            History.create([values], config.context)
        values['product_template'] = self.other.template.id
        history_id, = History.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            History.write([history_id],
                {'product_template': self.local.template.id}, config.context)
        with self.assertRaises(DomainValidationError):
            History.write([history_id], {'company': first.id}, config.context)
        History.write([history_id],
            {'product_template': self.shared.template.id}, config.context)
        History.write([history_id], {'company': first.id}, config.context)
        self.assertEqual(History(history_id).company.id, first.id)

    def _check_manual_forecast(self, config, first, second):
        Template = Model.get('product.template')
        Manual = Model.get('sales.forecast.manual_line')
        Calculation = Model.get('sales.forecast.calculation')
        Forecast = Model.get('sales.forecast')
        template = Template(name='Manual', default_uom=self.unit,
            salable=True, sale_forecast_method='manual')
        template.companies.pop()
        template.save()
        domain = [('product_template', '=', template.id)]
        general = Manual(product_template=template, company=None, units=70)
        general.save()
        self.assertIsNone(general.company)
        week = general.week_start
        local = Manual(product_template=template, units=140)
        self.assertEqual(local.company.id, first.id)
        self.assertEqual(local.week_start, week)
        local.save()
        template.click('duplicate_last_manual_forecast')
        following, = Manual.find(domain + [
                ('week_start', '=', week + timedelta(days=7))])
        self.assertEqual(following.company.id, first.id)
        self.assertEqual(following.units, 140)
        with self.assertRaises(UserError):
            local.delete()
        with self.assertRaises(UserError):
            Manual.write([local.id], {'company': None}, config.context)

        # A calculation for the other company falls back to the general line.
        forecast = Forecast(name='Manual', company=second, start_date=week,
            end_date=week + timedelta(days=6), calculation_method='manual')
        forecast.click('calculate')
        line, = forecast.lines
        self.assertEqual(line.base_quantity, 70)
        with config.set_context(company=second.id):
            self.assertEqual([r.id for r in Manual.find(domain)], [general.id])
            with self.assertRaises(AccessError):
                Manual.read([local.id], ['units'], config.context)
            current = Template(template.id)
            visible, = current.sale_forecast_manual_lines
            self.assertEqual(visible.id, general.id)
            other = current.sale_forecast_manual_lines.new(units=0)
            self.assertEqual(other.week_start, week)
            current.save()
            other, = Manual.find(domain + [('company', '=', second.id)])
            self.assertEqual(other.company.id, second.id)

        # A specific zero overrides the general amount.
        forecast.click('calculate')
        line, = forecast.lines
        self.assertEqual(line.base_quantity, 0)
        calculation = Calculation(1)
        calculation.company = second
        calculation.product_templates.pop()
        calculation.product_templates.append(template)
        calculation.start_date = week
        calculation.end_date = week + timedelta(days=6)
        calculation.save()
        action = Calculation._proxy.open_manual_lines(
            [calculation.id], config.context)
        context = PYSONDecoder().decode(action['pyson_context'])
        self.assertEqual(context['company'], second.id)
        with config.set_context(context):
            self.assertEqual({r.id for r in Manual.find(domain)},
                {general.id, other.id})
            other.delete()
        forecast.click('calculate')
        line, = forecast.lines
        self.assertEqual(line.base_quantity, 70)
        general.delete()
        with self.assertRaises(UserError):
            forecast.click('calculate')

        # A batch may start a general and a company sequence together.
        values = {'product_template': template.id, 'week_start': week}
        with config.set_context(company=second.id):
            ids = Manual.create([
                    dict(values, company=None, units=10),
                    dict(values, company=second.id, units=20),
                    ], config.context)
            self.assertEqual([Manual(i).units for i in ids], [10, 20])
            with self.assertRaises(UserError):
                Manual.create([dict(values, company=None, units=5)],
                    config.context)
            Manual.delete([Manual(i) for i in ids])

    def _check_forecast(self, config, first, second):
        Calculation = Model.get('sales.forecast.calculation')
        Distribution = Model.get('sales.forecast.distribution')
        Forecast = Model.get('sales.forecast')
        Template = Model.get('product.template')

        with config.set_context(company=second.id):
            other = Template(self.other.template.id)
            multi = Template(name='Variants', default_uom=self.unit,
                salable=True)
            multi.products.new()
            multi.save()

        # An empty selection includes all eligible templates of the forecast.
        self.assertEqual(config.context['company'], first.id)
        start = date(2026, 1, 12)
        end = date(2026, 1, 18)
        forecast = Forecast(name='Weekly', company=second, start_date=start,
            end_date=end)
        forecast.click('calculate')
        lines = {l.product_template.id: l for l in forecast.lines}
        self.assertEqual(set(lines), {other.id, multi.id,
                self.shared.template.id, self.both.template.id})
        self.assertIsNone(lines[multi.id].product)
        self.assertEqual(lines[other.id].product.id, self.other.id)

        # Forecasts and the calendar wizard must select the same catalogue
        # for each company, even for products without sales history.
        wizard = Wizard('sales.forecast.calendar.calculate_distributions')
        wizard.execute('calculate')
        for company, templates in [
                (first, {self.local.template.id, self.shared.template.id,
                        self.both.template.id}),
                (second, set(lines))]:
            rows = Distribution.find([('company', '=', company.id)])
            self.assertEqual({r.product_template.id for r in rows}, templates)
            for template in templates:
                days = [r for r in rows if r.product_template.id == template]
                self.assertEqual(len(days), 7)
                self.assertAlmostEqual(sum(r.percentage for r in days), 100)

        distribution, = Distribution.find([
                ('company', '=', second.id),
                ('product_template', '=', other.id),
                ('weekday', '=', '0'),
                ])
        for values in [{'company': first.id},
                {'product_template': self.local.template.id}]:
            with self.assertRaises(DomainValidationError):
                with Transaction().start(config.database_name, config.user,
                        context=config.context):
                    Stored = Pool().get('sales.forecast.distribution')
                    Stored.write([Stored(distribution.id)], values)

        # The calculation form also uses its own company and selection.
        calculation = Calculation(1)
        calculation.company = second
        calculation.start_date = start
        calculation.end_date = end
        calculation.product_templates.append(other)
        calculation.save()

        # Both selectors use the document company, even with first active.
        draft = Forecast(name='Selection', company=second, start_date=start,
            end_date=end)
        draft.product_templates.append(Template(other.id))
        draft.save()
        for ModelClass, record, relation in [
                (Calculation, calculation,
                    'sales.forecast.calculation-product.template'),
                (Forecast, draft, 'sales.forecast-product.template')]:
            with self.subTest(relation=relation):
                with self.assertRaises(DomainValidationError):
                    ModelClass.write([record.id], {'company': first.id},
                        config.context)
                with self.assertRaises(DomainValidationError):
                    ModelClass.write([record.id], {
                            'product_templates': [
                                ('add', [self.local.template.id])],
                            }, config.context)
                # Direct writes to the relation bypass the parent domain.
                with self.assertRaises(DomainValidationError):
                    with Transaction().start(config.database_name,
                            config.user, context=config.context):
                        Link = Pool().get(relation)
                        link, = Link.search([
                                ('product_template', '=', other.id)])
                        Link.write([link], {
                                'product_template': self.local.template.id})

        Forecast.write([draft.id], {
                'company': first.id,
                'product_templates': [
                    ('remove', [other.id]),
                    ('add', [self.shared.template.id]),
                    ],
                }, config.context)
        shared, = Forecast(draft.id).product_templates
        self.assertEqual(shared.id, self.shared.template.id)

        # A company change must also check increases outside the selection.
        draft = Forecast(draft.id)
        draft.product_increase_lines.new(
            product_template=self.local.template, percentage=0.1)
        draft.save()
        with self.assertRaises(DomainValidationError):
            Forecast.write([draft.id], {'company': second.id}, config.context)
        calculation.product_increase_lines.new(
            product_template=Template(other.id), percentage=0.2)
        calculation.save()
        with self.assertRaises(DomainValidationError):
            Calculation.write([calculation.id], {
                    'company': first.id,
                    'product_templates': [('remove', [other.id])],
                    }, config.context)
        increase, = calculation.product_increase_lines
        CalculationIncrease = Model.get(
            'sales.forecast.calculation.product_increase')
        with self.assertRaises(DomainValidationError):
            CalculationIncrease.write([increase.id],
                {'product_template': self.local.template.id}, config.context)
        calculation.click('calculate_general')
        generated, = calculation.generated_forecasts
        copied, = generated.product_increase_lines
        self.assertEqual(copied.product_template.id, other.id)
        self.assertEqual(copied.percentage, 0.2)
        Increase = Model.get('sales.forecast.product_increase')
        with self.assertRaises(DomainValidationError):
            Increase.write([copied.id],
                {'product_template': self.local.template.id}, config.context)
        selected, = generated.lines
        self.assertEqual(selected.product_template.id, other.id)
        self.assertEqual(config.context['company'], first.id)

        # Read all three periods from a different active company.
        for model in ['sales.forecast.line', 'sales.forecast.daily_line',
                'sales.forecast.monthly_line']:
            with self.subTest(period=model):
                Line = Model.get(model)
                line, = Line.find([
                        ('forecast', '=', forecast.id),
                        ('product_template', '=', other.id),
                        ], limit=1)
                row, = Line.read([line.id], [
                        'company', 'product_template.name', 'product.template',
                        'package.name'], config.context)
                self.assertEqual(row['company'], second.id)
                self.assertEqual(row['product_template.']['name'], 'Other')
                self.assertEqual(row['product.']['template'], other.id)
                self.assertEqual(row['package.']['name'], 'Box')

                # Only internal processes can write generated lines.
                for field, value in [
                        ('product_template', self.local.template.id),
                        ('product', self.local.id)]:
                    with self.assertRaises(DomainValidationError):
                        with Transaction().start(config.database_name,
                                config.user, context=config.context):
                            StoredLine = Pool().get(model)
                            StoredLine.write([StoredLine(line.id)],
                                {field: value})

    def _check_comparison(self, config, first, second):
        Comparison = Model.get('sales.forecast.comparison')
        Template = Model.get('product.template')
        report = Comparison(name='Weekly comparison', company=second,
            start_date=date(2026, 1, 12), end_date=date(2026, 1, 18))
        self.assertEqual(config.context['company'], first.id)
        report.click('calculate')
        self.assertFalse(report.products)
        with config.set_context(company=second.id):
            expected = Template.find([
                    ('salable', '=', True), ('type', '=', 'goods'),
                    ('current_company', '=', True)])
        self.assertCountEqual(
            [r.product.id for r in report.lines if r.kind == 'product'],
            [t.id for t in expected])
        self.assertCountEqual(
            [r.kind for r in report.lines if not r.product],
            ['subtotal', 'total'])
        other = self.other.template.id
        local = self.local.template.id
        with self.assertRaises(DomainValidationError):
            Comparison.write([report.id], {'products': [('add', [local])]},
                config.context)
        report.products.append(Template(other))
        report.click('calculate')
        row, = [r for r in report.lines if r.kind == 'product']
        self.assertEqual(row.product.id, other)
        with self.assertRaises(DomainValidationError):
            Comparison.write([report.id], {'company': first.id},
                config.context)
        for model in ['sales.forecast.comparison-product.template',
                'sales.forecast.comparison.line']:
            with self.assertRaises(DomainValidationError):
                with Transaction().start(config.database_name, config.user,
                        context=config.context):
                    Line = Pool().get(model)
                    line, = Line.search([
                            ('comparison', '=', report.id),
                            ('product', '=', other),
                            ])
                    Line.write([line], {'product': local})

    def _check_products(self, config, line):
        Product = Model.get('product.product')
        field = line._fields['product']
        decoder = PYSONDecoder(_EvalEnvironment(line))
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {self.other.id, self.shared.id, self.both.id})

    def _check_sale(self, config, first, second, customer):
        Sale = Model.get('sale.sale')
        Line = Model.get('sale.line')

        sale = Sale(company=second, party=customer)
        sale.save()
        self.assertEqual(config.context['company'], first.id)

        # Use the product selector's context and domain on a new line.
        line = sale.lines.new(quantity=1)
        self._check_products(config, line)

        values = {
            'sale': sale.id, 'quantity': 1, 'unit': self.unit.id,
            'unit_price': Decimal('10'), 'product': self.local.id,
            }
        with self.assertRaises(DomainValidationError):
            Line.create([values], config.context)
        values['product'] = self.other.id
        line_id, = Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product': self.local.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Sale.write([sale.id], {'company': first.id}, config.context)
        self.assertEqual(Sale(sale.id).company.id, second.id)
        self.assertEqual(Line(line_id).product.id, self.other.id)
        Line.write([line_id], {'product': self.shared.id}, config.context)
        Sale.write([sale.id], {'company': first.id}, config.context)
        self.assertEqual(Sale(sale.id).company.id, first.id)
        self.assertEqual(Line(line_id).product.id, self.shared.id)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product': self.other.id},
                config.context)
        Line.write([line_id], {'product': self.local.id}, config.context)
        self.assertEqual(Line(line_id).product.id, self.local.id)

    def _check_agreement(self, config, first, second, customer):
        Agreement = Model.get('sale.blanket_agreement')
        Line = Model.get('sale.blanket_agreement.line')
        Sale = Model.get('sale.sale')

        agreement = Agreement(company=second, customer=customer)
        agreement.save()
        self.assertEqual(config.context['company'], first.id)
        line = agreement.lines.new(quantity=2)
        self._check_products(config, line)

        values = {
            'blanket_agreement': agreement.id, 'product': self.local.id,
            'quantity': 2, 'unit': self.unit.id, 'unit_price': Decimal('10'),
            }
        with self.assertRaises(DomainValidationError):
            Line.create([values], config.context)
        values['product'] = self.other.id
        line_id, = Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product': self.local.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Agreement.write([agreement.id], {'company': first.id},
                config.context)
        self.assertEqual(Agreement(agreement.id).company.id, second.id)

        # Generate the sale while another company is active.
        agreement = Agreement(agreement.id)
        agreement.click('run')
        wizard = Wizard('sale.blanket_agreement.create_sale', [agreement])
        wizard.execute('create_sale')
        sale, = Sale.find([('lines.blanket_agreement_line', '=', line_id)])
        self.assertEqual(sale.company.id, second.id)
        sale_line, = sale.lines
        self.assertEqual(sale_line.product.id, self.other.id)

        draft = Agreement(company=second, customer=customer)
        draft.lines.new(product=self.shared, quantity=1,
            unit_price=Decimal('10'))
        draft.save()
        Agreement.write([draft.id], {'company': first.id}, config.context)
        shared_line, = Agreement(draft.id).lines
        self.assertEqual(shared_line.company.id, first.id)
        self.assertEqual(shared_line.product.id, self.shared.id)

    def _check_opportunity(self, config, first, second, customer):
        Employee = Model.get('company.employee')
        Opportunity = Model.get('sale.opportunity')
        Line = Model.get('sale.opportunity.line')
        Party = Model.get('party.party')

        with config.set_context(company=second.id):
            lead = Opportunity()
            lead.save()

        # Open the second company's lead with the first company active.
        self.assertEqual(config.context['company'], first.id)
        line = Opportunity(lead.id).lines.new(quantity=1)
        self._check_products(config, line)

        values = {
            'opportunity': lead.id, 'quantity': 1, 'unit': self.unit.id,
            'product': self.local.id,
            }
        with self.assertRaises(DomainValidationError):
            Line.create([values], config.context)
        values['product'] = self.other.id
        line_id, = Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product': self.local.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Opportunity.write([lead.id], {'company': first.id}, config.context)
        self.assertEqual(Opportunity(lead.id).company.id, second.id)
        Line.write([line_id], {'product': self.shared.id}, config.context)
        Opportunity.write([lead.id], {'company': first.id}, config.context)
        self.assertEqual(Line(line_id).company.id, first.id)

        # A line without a product is valid while preparing the opportunity.
        Line.write([line_id], {'product': None, 'unit': None}, config.context)
        self.assertIsNone(Line(line_id).product)
        Line.write([line_id], {'product': self.local.id, 'unit': self.unit.id},
            config.context)
        staff = Party(name='Salesperson')
        staff.save()
        employee = Employee(company=first, party=staff)
        employee.save()
        opportunity = Opportunity(lead.id)
        opportunity.party = customer
        opportunity.employee = employee
        opportunity.click('opportunity')
        opportunity.click('convert')
        sale, = opportunity.sales
        self.assertEqual(sale.company.id, first.id)
        sale_line, = sale.lines
        self.assertEqual(sale_line.product.id, self.local.id)

    def _check_point(self, config, first, second):
        Journal = Model.get('account.journal')
        Location = Model.get('stock.location')
        Point = Model.get('sale.point')
        Sale = Model.get('sale.point.sale')
        Line = Model.get('sale.point.sale.line')
        Sequence = Model.get('ir.sequence.strict')
        SequenceType = Model.get('ir.sequence.type')

        journal, = Journal.find([('code', '=', 'REV')])
        storage, = Location.find([('code', '=', 'STO')])
        customer, = Location.find([('code', '=', 'CUS')])
        sequence_type, = SequenceType.find([('name', '=', 'POS')])
        points = {}
        for company in [first, second]:
            sequence = Sequence(name='POS', sequence_type=sequence_type,
                company=company)
            sequence.save()
            point = Point(name='POS', company=company, sequence=sequence,
                storage_location=storage, customer_location=customer,
                journal=journal)
            point.save()
            points[company.id] = point

        sale = Sale(company=second, point=points[second.id])
        sale.save()
        self.assertEqual(config.context['company'], first.id)
        line = sale.lines.new(quantity=1)
        self._check_products(config, line)

        values = {
            'sale': sale.id, 'product': self.local.id, 'quantity': 1,
            'unit_list_price': Decimal('10'),
            'unit_gross_price': Decimal('10'),
            }
        with self.assertRaises(DomainValidationError):
            Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Line.create([dict(values, quantity=-1)], config.context)
        values['product'] = self.other.id
        line_id, = Line.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Line.write([line_id], {'product': self.local.id},
                config.context)

        # Switch both fields so the POS itself matches the new company.
        change = {'company': first.id, 'point': points[first.id].id}
        with self.assertRaises(DomainValidationError):
            Sale.write([sale.id], change, config.context)
        self.assertEqual(Sale(sale.id).company.id, second.id)
        Line.write([line_id], {'product': self.shared.id}, config.context)
        Sale.write([sale.id], change, config.context)
        self.assertEqual(Line(line_id).company.id, first.id)
        self.assertEqual(Line(line_id).product.id, self.shared.id)
