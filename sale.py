# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from collections import defaultdict
from copy import copy
from datetime import date

from sql.conditionals import Coalesce
from sql.operators import Equal

from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import Exclude, ModelView, fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval, PYSONDecoder, PYSONEncoder
from trytond.transaction import Transaction, inactive_records

from .product import DocumentCompanyMixin, DocumentLineCompanyMixin


class Sale(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.sale'


class SaleLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.line'


class AmendmentLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.amendment.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends(methods=['on_change_with_sale'])
    def on_change_with_company(self, name=None):
        sale = self.on_change_with_sale()
        return sale.company if sale else None


class BlanketAgreement(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.blanket_agreement'


class BlanketAgreementLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.blanket_agreement.line'


class SaleTemplate(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def on_modification(cls, mode, records, field_names=None):
        super().on_modification(mode, records, field_names=field_names)
        if mode != 'write' or 'companies' not in field_names:
            return
        # Check the final assignments, including shared products becoming
        # restricted, even for promotions outside the user's company filter.
        pool = Pool()
        with inactive_records():
            for name in ('sale.promotion-product.product',
                    'sale.promotion.nxm.line', 'sale.extra.line'):
                try:
                    Line = pool.get(name)
                except KeyError:
                    continue
                lines = Line.search([('product.template', 'in', records)])
                if lines:
                    Line._validate(lines, ['product'])


class Promotion(metaclass=PoolMeta):
    __name__ = 'sale.promotion'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.products.domain.append(('template.current_company', '=', True))


class PromotionProduct(metaclass=PoolMeta):
    __name__ = 'sale.promotion-product.product'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('promotion')
        cls.product.depends.add('promotion')
        company = Eval('_parent_promotion', {}).get('company', -1)
        cls.product.context.update(
            company=company, required_companies=[company])
        cls.product.domain.append(
            ('template.available_for_companies', '=', True))


class NxmPromotion(metaclass=PoolMeta):
    __name__ = 'sale.promotion'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.nxm_lines.depends.add('company')
        cls.nxm_lines.context['company'] = Eval('company', -1)
        cls.nxm_lines.domain.append(
            ('product.template.current_company', '=', True))


class PromotionNxmLine(metaclass=PoolMeta):
    __name__ = 'sale.promotion.nxm.line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('promotion')
        company = cls.product.context['company']
        cls.product.context['required_companies'] = [company]
        cls.product.domain.append(
            ('template.available_for_companies', '=', True))
        cls.default_package.depends.add('promotion')
        cls.default_package.context['company'] = company

    @fields.depends('promotion', '_parent_promotion.company')
    def on_change_product(self):
        if self.promotion and self.promotion.company:
            with Transaction().set_context(company=self.promotion.company.id):
                super().on_change_product()
        else:
            super().on_change_product()


class Extra(metaclass=PoolMeta):
    __name__ = 'sale.extra'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.lines.depends.add('company')
        cls.lines.context['company'] = Eval('company', -1)
        cls.lines.domain.append(
            ('product.template.current_company', '=', True))


class ExtraLine(metaclass=PoolMeta):
    __name__ = 'sale.extra.line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.product.depends.add('extra')
        company = Eval('_parent_extra', {}).get('company', -1)
        cls.product.context.update(
            company=company, required_companies=[company])
        cls.product.domain.append(
            ('template.available_for_companies', '=', True))


class ForecastProductCompanyMixin:
    """Restrict templates to the forecast document's company."""
    __slots__ = ()

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_templates, None

    @classmethod
    def __setup__(cls):
        super().__setup__()
        field, parent = cls._get_forecast_product_field()
        field.depends.add(parent or 'company')
        if parent:
            field.context['company'] = (
                Eval(f'_parent_{parent}', {}).get('company', -1))
        else:
            field.context['company'] = Eval('company', -1)
        field.domain.append(('current_company', '=', True))

        # Revalidate existing increases when the document company changes.
        if hasattr(cls, 'product_increase_lines'):
            lines = cls.product_increase_lines
            lines.depends.add('company')
            lines.context['company'] = Eval('company', -1)
            lines.domain.append(
                ('product_template.current_company', '=', True))


class ForecastSaleHistory(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.sale_history'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_template, None


class ForecastDistribution(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.distribution'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_template, None


class ForecastEventResult(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.event_result'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_template, None


class ForecastCalendar(metaclass=PoolMeta):
    __name__ = 'sales.forecast.calendar'

    @classmethod
    def _product_day_results(cls, company, calendar_day):
        # Filter before packaging conversions, keeping the shared day intact.
        day = copy(calendar_day)
        day.product_lines = [line for line in calendar_day.product_lines
            if line.product_template.current_company]
        return super()._product_day_results(company, day)

    @classmethod
    def _special_sale_baseline(cls, company, calendar_day, special_line):
        baseline = super()._special_sale_baseline(
            company, calendar_day, special_line)
        return {template: quantity for template, quantity in baseline.items()
            if template.current_company}


class Forecast(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast'

    @classmethod
    @ModelView.button
    def calculate(cls, forecasts):
        for forecast in forecasts:
            with Transaction().set_context(company=forecast.company.id):
                super().calculate([forecast])

    @classmethod
    def filtered_templates(cls, method=None, product_templates=None):
        # Forecasts are calculated with access checks disabled.
        templates = super().filtered_templates(
            method=method, product_templates=product_templates)
        return [t for t in templates if t.current_company]

    @classmethod
    def _manual_quantity(cls, template, week_start):
        ManualLine = Pool().get('sales.forecast.manual_line')
        company = Transaction().context.get('company')
        lines = ManualLine.search([
                ('product_template', '=', template.id),
                ('week_start', '=', week_start),
                ('company', 'in', [company, None]),
                ], order=[('company', 'DESC NULLS LAST')], limit=1)
        if lines:
            return lines[0].units
        raise UserError(gettext('sale_forecast.msg_missing_manual_week',
                product=template.rec_name, week=week_start))


class ForecastCalculation(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.calculation'

    # Set the company before determining the date as well as the catalogue.
    @fields.depends('company')
    def on_change_with_previous_year_growth(self, name=None):
        if self.company:
            with Transaction().set_context(company=self.company.id):
                return super().on_change_with_previous_year_growth(name)

    @fields.depends('company')
    def on_change_with_previous_month_growth(self, name=None):
        if self.company:
            with Transaction().set_context(company=self.company.id):
                return super().on_change_with_previous_month_growth(name)

    @fields.depends('company')
    def on_change_with_selected_period_growth(self, name=None):
        if self.company:
            with Transaction().set_context(company=self.company.id):
                return super().on_change_with_selected_period_growth(name)

    @classmethod
    def _sync_general_categories(cls, records):
        if records:
            with Transaction().set_context(company=records[0].company.id):
                super()._sync_general_categories(records)

    @classmethod
    def write(cls, *args):
        # Creation and changes to the family or selection already trigger a
        # sync in sale_forecast. The calculation is a singleton.
        changes = args[1::2]
        triggers = {'family_category', 'product_templates'}
        sync = (any('company' in values for values in changes)
            and not any(triggers.intersection(values)
                and 'category_increase_lines' not in values
                for values in changes)
            and cls.get_singleton() is not None)
        super().write(*args)
        if sync:
            cls._sync_general_categories(args[0])

    @classmethod
    def _run_method(cls, records, method):
        for record in records:
            with Transaction().set_context(company=record.company.id):
                super()._run_method([record], method)

    @classmethod
    @ModelView.button
    def open_manual_lines(cls, records):
        if not records:
            return
        company = records[0].company.id
        with Transaction().set_context(company=company,
                _manual_forecast_companies=[company, None]):
            action = super().open_manual_lines(records)
        context = PYSONDecoder().decode(action['pyson_context'])
        context['company'] = company
        action['pyson_context'] = PYSONEncoder().encode(context)
        return action


class ForecastSelectedProduct(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast-product.template'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_template, 'forecast'


class ForecastCalculationProduct(ForecastProductCompanyMixin,
        metaclass=PoolMeta):
    __name__ = 'sales.forecast.calculation-product.template'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_template, 'calculation'


class ForecastProductIncrease(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.product_increase'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_template, 'forecast'


class ForecastCalculationIncreaseMixin:
    __slots__ = ()

    def get_history_growth(self, name):
        if self.calculation and self.calculation.company:
            company = self.calculation.company.id
            with Transaction().set_context(company=company):
                return super().get_history_growth(name)


class ForecastCalculationCategoryIncrease(ForecastCalculationIncreaseMixin,
        metaclass=PoolMeta):
    __name__ = 'sales.forecast.calculation.category_increase'


class ForecastCalculationProductIncrease(ForecastCalculationIncreaseMixin,
        ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.calculation.product_increase'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product_template, 'calculation'


class ForecastComparison(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.comparison'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.products, None

    @classmethod
    @ModelView.button
    def calculate(cls, records):
        Template = Pool().get('product.template')
        for report in records:
            with Transaction().set_context(company=report.company.id):
                if not report.products:
                    # The calculation bypasses access rules. Scope the default
                    # selection before totals, without saving it on the report.
                    domain = cls.products.domain.copy()
                    if report.method:
                        domain.append(
                            ('sale_forecast_method', '=', report.method))
                    if report.categories:
                        domain.append(('categories_all', 'child_of',
                                [c.id for c in report.categories], 'parent'))
                    with inactive_records():
                        templates = Template.search(domain, order=[])
                    if not templates:
                        raise UserError(gettext(
                                'sale_forecast.msg_comparison_selection'))
                    report = copy(report)
                    report.products = templates
                super().calculate([report])


class ForecastComparisonProduct(ForecastProductCompanyMixin,
        metaclass=PoolMeta):
    __name__ = 'sales.forecast.comparison-product.template'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product, 'comparison'


class ForecastComparisonLine(ForecastProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.comparison.line'

    @classmethod
    def _get_forecast_product_field(cls):
        return cls.product, 'comparison'


class ForecastTemplate(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        field = cls.sale_forecast_reference_product
        field.depends.add('companies')
        field.context['required_companies'] = {
            'template': Eval('id', -1),
            'companies': Eval('companies', []),
            }
        field.domain.append(('available_for_companies', '=', True))

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            with inactive_records():
                dependents = cls.search([
                        ('sale_forecast_reference_product', 'in', templates),
                        ])
                if dependents:
                    cls._validate(dependents, [
                            'sale_forecast_reference_product'])

    @classmethod
    def duplicate_last_manual_forecast(cls, templates):
        transaction = Transaction()
        company = transaction.context.get('company')
        with transaction.set_context(_manual_forecast_companies=[company]):
            super().duplicate_last_manual_forecast(templates)


class ForecastProduct(metaclass=PoolMeta):
    __name__ = 'product.product'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # Use the template ID when validating the inherited reference.
        field = cls.sale_forecast_reference_product
        field.context['required_companies'] = {
            'template': Eval('template', -1),
            }


class ForecastManualLine(metaclass=PoolMeta):
    __name__ = 'sales.forecast.manual_line'

    company = fields.Many2One('company.company', "Company", ondelete='CASCADE',
        domain=[('id', '=', Eval('context', {}).get('company', -1))],
        states={'readonly': Eval('id', -1) >= 0},
        help="Leave empty to use this quantity in companies without a "
        "forecast for this product and week.")

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.product_template.domain.append(('current_company', '=', True))
        table = cls.__table__()
        cls._sql_constraints = [c for c in cls._sql_constraints
            if c[0] != 'manual_product_week_unique']
        cls._sql_constraints.append((
                'manual_company_product_week_unique',
                Exclude(table, (table.product_template, Equal),
                    (table.week_start, Equal),
                    (Coalesce(table.company, -1), Equal)),
                'product_company.msg_manual_company_product_week_unique'))

    @classmethod
    def __register__(cls, module_name):
        table = cls.__table_handler__(module_name)
        # Keep existing quantities as defaults for all companies.
        if not table.column_exist('company'):
            table.add_column('company', cls.company._sql_type)
        table.drop_constraint('manual_product_week_unique')
        super().__register__(module_name)

    @staticmethod
    def default_company():
        return Transaction().context.get('company')

    @classmethod
    def search(cls, domain, *args, **kwargs):
        # The original sequence checks search by product only, including
        # during button actions where record rules are disabled.
        companies = Transaction().context.get('_manual_forecast_companies')
        if companies is not None:
            domain = [domain, ('company', 'in', companies)]
        return super().search(domain, *args, **kwargs)

    @classmethod
    def default_week_start(cls):
        with Transaction().set_context(
                _manual_forecast_companies=[cls.default_company()]):
            return super().default_week_start()

    @fields.depends('company', 'product_template',
        '_parent_product_template.id')
    def on_change_product_template(self):
        company = self.company.id if self.company else None
        with Transaction().set_context(_manual_forecast_companies=[company]):
            super().on_change_product_template()

    @fields.depends(methods=['on_change_product_template'])
    def on_change_company(self):
        self.on_change_product_template()

    @classmethod
    def create(cls, vlist):
        by_company = defaultdict(list)
        for index, values in enumerate(vlist):
            company = values.get('company', cls.default_company())
            by_company[company].append((index, values))
        records = [None] * len(vlist)
        for company, group in by_company.items():
            # The base method creates records in product and week order.
            group.sort(key=lambda item: (
                    item[1]['product_template'],
                    item[1].get('week_start') or date.min))
            with Transaction().set_context(
                    _manual_forecast_companies=[company]):
                created = super().create([values for _, values in group])
            for (index, _), record in zip(group, created):
                records[index] = record
        return records

    @classmethod
    def check_modification(cls, mode, records, values=None, external=False):
        super().check_modification(mode, records, values, external)
        if mode == 'write' and 'company' in values:
            if any((r.company.id if r.company else None) != values['company']
                    for r in records):
                raise UserError(gettext(
                        'product_company.msg_manual_company_readonly'))

    @classmethod
    def delete(cls, records):
        by_company = defaultdict(list)
        for record in records:
            company = record.company.id if record.company else None
            by_company[company].append(record)
        for company, lines in by_company.items():
            with Transaction().set_context(
                    _manual_forecast_companies=[company]):
                super().delete(lines)


class ForecastLineCompanyMixin:
    __slots__ = ()

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # Weekly lines already provide a searchable company field.
        if not hasattr(cls, 'company'):
            cls.company = fields.Function(
                fields.Many2One('company.company', "Company"),
                'get_forecast_company')
        for field in (cls.product_template, cls.product, cls.package):
            field.context.setdefault('company', Eval('company', -1))
            field.depends.add('company')
        cls.product_template.domain.append(('current_company', '=', True))
        cls.product.domain.append(('template.current_company', '=', True))

    def get_forecast_company(self, name):
        if self.forecast and self.forecast.company:
            return self.forecast.company.id


class ForecastLine(ForecastLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.line'


class ForecastDailyLine(ForecastLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.daily_line'


class ForecastMonthlyLine(ForecastLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sales.forecast.monthly_line'


class SaleOpportunity(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.opportunity'


class SaleOpportunityLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.opportunity.line'


class POSSale(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.point.sale'


class POSSaleLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.point.sale.line'


class Rental(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.rental'


class RentalLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.rental.line'
