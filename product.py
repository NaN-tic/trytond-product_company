# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from sql import Null
from sql.aggregate import Count
from trytond.model import ModelSQL, fields
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction, inactive_records
from trytond.pyson import Eval, If
from trytond.i18n import gettext
from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError


class CompaniesMixin:
    """Default and save a record's own companies before its lines."""
    __slots__ = ()

    @staticmethod
    def default_companies():
        company = Transaction().context.get('company')
        return [company] if company and company > 0 else []

    @classmethod
    def index_set_field(cls, name):
        # Always save companies first so line domains use the new values.
        if name == 'companies':
            return -1
        return super().index_set_field(name)


class CompanyAvailabilityMixin:
    """Check the actual assignments against all required companies."""
    __slots__ = ()

    available_for_companies = fields.Function(
        fields.Boolean("Available for Companies"), 'get_company_availability',
        searcher='search_available_for_companies')

    @classmethod
    @inactive_records
    def get_company_availability(cls, records, name):
        available = set(cls.search([
                    ('id', 'in', [r.id for r in records]),
                    (name, '=', True),
                    ], order=[]))
        return {r.id: r in available for r in records}

    @classmethod
    def search_available_for_companies(cls, name, clause):
        companies = Transaction().context.get('required_companies') or []
        return cls._company_availability_domain(set(companies), clause)

    @classmethod
    def _company_availability_domain(cls, companies, clause):
        available = (clause[1] == '=') == bool(clause[2])
        relation = cls.companies.get_relation().__table__()
        origin = getattr(relation, cls.companies.origin)
        # A shared parent can only use shared records (no company rows).
        restricted = relation.select(origin)
        if len(companies) == 1:
            # Keep the frequent single-company lookup free of aggregation.
            assigned = relation.select(origin,
                where=relation.company.in_(list(companies)))
            if available:
                return ['OR', ('id', 'in', assigned),
                    ('id', 'not in', restricted)]
            return [('id', 'not in', assigned), ('id', 'in', restricted)]
        if companies:
            matching = Count(relation.company, distinct=True,
                filter_=relation.company.in_(list(companies)))
            restricted.group_by = [origin]
            restricted.having = matching < len(companies)
        return [('id', 'not in' if available else 'in', restricted)]


class DocumentCompanyMixin:
    """Revalidate line products when the document company changes."""
    __slots__ = ()

    @classmethod
    def _get_company_lines_field(cls):
        return cls.lines

    @classmethod
    def on_modification(cls, mode, records, field_names=None):
        super().on_modification(mode, records, field_names=field_names)
        if mode == 'write' and 'company' in field_names:
            field = cls._get_company_lines_field()
            Line = field.get_target()
            lines = Line.search([
                    (field.field, 'in', records),
                    ('product', '!=', None),
                    ])
            if lines:
                Line._validate(lines, Line._get_company_validation_fields())


class DocumentLineCompanyMixin:
    """Restrict products to the company of the document line."""
    __slots__ = ()

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.product.context.setdefault('company', Eval('company', None))
        cls.product.depends.add('company')
        cls.product.domain.append(('template.current_company', '=', True))

    @classmethod
    def _get_company_validation_fields(cls):
        return ['product']


class ProductCompanyMixin:
    """Company visibility through a record's product template."""
    __slots__ = ()

    product_current_company = fields.Function(
        fields.Boolean("Product in Current Company"),
        'get_product_current_company', searcher='search_product_current_company')

    @classmethod
    def _get_product_company_field(cls):
        return cls._fields.get('template') or cls._fields['product']

    def get_product_current_company(self, name):
        product = getattr(self, self._get_product_company_field().name)
        if isinstance(product, Pool().get('product.product')):
            product = product.template
        return bool(product and product.current_company)

    @classmethod
    def search_product_current_company(cls, name, clause):
        field = cls._get_product_company_field()
        if field.model_name == 'product.product':
            return [(f'{field.name}.template.current_company', *clause[1:])]
        return [(f'{field.name}.current_company', *clause[1:])]


class ProductListPrice(metaclass=PoolMeta):
    __name__ = 'product.list_price'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # MultiValue can update just the amount on an existing price.
        cls.template.depends.add('list_price')
        cls.template.domain.append(('current_company', '=', True))
        cls.product.domain.append(('template.current_company', '=', True))


class ProductGrossPrice(metaclass=PoolMeta):
    __name__ = 'product.gross_price'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.add('gross_price')
        cls.template.domain.append(('current_company', '=', True))
        cls.product.domain.append(('template.current_company', '=', True))


class ProductRentalPrice(metaclass=PoolMeta):
    __name__ = 'product.rental.price'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.add('price')
        cls.template.domain.append(('current_company', '=', True))
        cls.product.domain.append(('template.current_company', '=', True))


class ProductCostPrice(metaclass=PoolMeta):
    __name__ = 'product.cost_price'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.product.depends.add('cost_price')
        cls.product.domain.append(('template.current_company', '=', True))


class ProductCostPriceMethod(metaclass=PoolMeta):
    __name__ = 'product.cost_price_method'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.add('cost_price_method')
        cls.template.domain.append(
            If(Eval('company'), ('current_company', '=', True), ()))


class ProductSpecialPrice(metaclass=PoolMeta):
    __name__ = 'product.special_price'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.add('special_price')
        cls.template.domain.append(
            If(Eval('company'), ('current_company', '=', True), ()))


class TemplateAccount(metaclass=PoolMeta):
    __name__ = 'product.template.account'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.update({'account_expense', 'account_revenue'})
        cls.template.domain.append(
            If(Eval('company'), ('current_company', '=', True), ()))


class ProductProductAttribute(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'product.product.attribute'


class ESaleTemplate(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # Variant function fields read the template without access checks.
        for field in (cls.esale_relateds, cls.esale_upsells,
                cls.esale_crosssells):
            field.filter = [
                'AND', field.filter or [], ('current_company', '=', True)]


class ProductCompanyFields(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'product.template.company_fields'


class ProductPack(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'product.pack'


class ProductPosition(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'product.position'


class Template(CompaniesMixin, CompanyAvailabilityMixin, metaclass=PoolMeta):
    __name__ = 'product.template'
    companies = fields.Function(fields.Many2Many('product.template-company',
        'template', 'company', 'Companies', domain=[
            ('id', 'in', Eval('context', {}).get('companies', [])),
        ]), 'get_companies',
        searcher='search_companies_field', setter='set_companies_field')

    current_company = fields.Function(fields.Boolean('Current Company'),
        'get_company_availability', searcher='search_current_company')

    @classmethod
    @inactive_records
    def search_available_for_companies(cls, name, clause):
        required = Transaction().context.get('required_companies')
        if not isinstance(required, dict) or 'template' not in required:
            return super().search_available_for_companies(name, clause)

        template = required['template']
        product = required.get('product')
        if product and product > 0:
            template = Pool().get('product.product')(product).template.id
        if template and template > 0:
            # Include assignments hidden from the user editing the template.
            TemplateCompany = cls.companies.get_relation()
            companies = {link.company.id for link in TemplateCompany.search([
                        ('template', '=', template),
                        ], order=[])}
        else:
            companies = set(required.get('companies') or [])
        return cls._company_availability_domain(companies, clause)

    @classmethod
    def default_companies(cls):
        Configuration = Pool().get('product.configuration')

        config = Configuration(1)
        company_ids = [c.id for c in config.default_companies]

        company_id = Transaction().context.get('company')
        if company_id and company_id > 0 and company_id not in company_ids:
            company_ids.append(company_id)
        return company_ids

    @classmethod
    def delete(cls, templates):
        TemplateCompany = Pool().get('product.template-company')

        product_company = TemplateCompany.__table__()
        cursor = Transaction().connection.cursor()
        template_ids = [p.id for p in templates]

        super(Template, cls).delete(templates)

        if template_ids:
            cursor.execute(*product_company.delete(
                where=(product_company.template.in_(template_ids))
                ))

    @classmethod
    def get_companies(cls, templates, names):
        pool = Pool()
        TemplateCompany = pool.get('product.template-company')
        User = pool.get('res.user')

        product_company = TemplateCompany.__table__()

        cursor = Transaction().connection.cursor()
        template_ids = [p.id for p in templates]

        result = {}
        for name in names:
            result[name] = dict((p.id, []) for p in templates)

        user = User(Transaction().user)
        if not user.company:
            return result

        company_ids = [c.id for c in user.companies]
        if not company_ids:
            return result

        for name in names:
            cursor.execute(*product_company.select(
                product_company.template, product_company.company,
                where=(product_company.template.in_(template_ids) &
                    product_company.company.in_(company_ids)))
                )
            for template, value in cursor.fetchall():
                result[name][template].append(value)
        return result

    @classmethod
    def search_current_company(cls, name, clause):
        transaction = Transaction()
        company = transaction.context.get('company')
        if not company:
            # Allow catalog setup before the first company is created.
            Company = Pool().get('company.company')
            return [('id', '=', -1)] if Company.search([], limit=1) else []
        if transaction.user:
            company = Pool().get('ir.rule')._active_company()
        return cls._company_availability_domain({company}, clause)

    @classmethod
    def search_companies_field(cls, name, clause):
        pool = Pool()
        Company = pool.get('company.company')
        TemplateCompany = pool.get('product.template-company')
        Template = pool.get('product.template')
        User = pool.get('res.user')

        product_company = TemplateCompany.__table__()
        template_h = Template.__table__()

        user = User(Transaction().user)
        if not user.company:
            return []

        # return templates have not company
        if clause[2] == [] or clause[2] == ():
            query = template_h.join(product_company,
                type_='LEFT',
                condition=template_h.id == product_company.template).select(
                    template_h.id,
                    where=product_company.template == Null)
            return [('id', 'in', query)]

        # return templates have a company
        if clause[1] == 'in':
            sql_where = product_company.company.in_(clause[2])
        elif clause[1] == 'not in':
            sql_where = ~product_company.company.in_(clause[2])
        else:
            companies = Company.search([
                ('party.name', clause[1], clause[2]),
                ])
            if companies and clause[1] in {'ilike', '='}:
                sql_where = product_company.company.in_(
                    [c.id for c in companies])
            elif companies and clause[1] in {'not ilike', '!='}:
                sql_where = ~product_company.company.in_(
                    [c.id for c in companies])
            else:
                return [('id', 'in', [])]
        query = product_company.select(
            product_company.template, where=sql_where)
        return [('id', 'in', query)]

    @classmethod
    def set_companies_field(cls, templates, name, value):
        pool = Pool()
        TemplateCompany = pool.get('product.template-company')
        Data = pool.get('ir.model.data')

        product_company = TemplateCompany.__table__()
        cursor = Transaction().connection.cursor()
        template_ids = [p.id for p in templates]

        to_add = []
        to_remove = []
        for val in value:
            if val[0] == 'add':
                to_add.extend(val[1])
            if val[0] == 'remove':
                to_remove.extend(val[1])

        if to_add:
            # check that company in template is not current added
            cursor.execute(*product_company.select(
                product_company.template, product_company.company,
                where=(product_company.template.in_(template_ids) &
                    product_company.company.in_(to_add)))
                )
            pcs = {}
            for template, value in cursor.fetchall():
                if template in pcs:
                    pcs[template] += [value]
                else:
                    pcs[template] = [value]

            to_create = []
            for template in templates:
                template_id = template.id
                for company in to_add:
                    if template_id in pcs and company in pcs[template_id]:
                        continue
                    # new company, we add it
                    pc = TemplateCompany()
                    pc.template = template
                    pc.company = company
                    to_create.append(pc._save_values())
            if to_create:
                TemplateCompany.create(to_create)

        if to_remove:
            groups = Transaction().context.get('groups', [])
            group_admin = Data.get_id('res', 'group_admin')
            if group_admin not in groups:
                raise UserError(gettext(
                    'product_company.can_not_remove_companies'))

            cls.check_remove_templates_by_company(templates, to_remove)

            to_delete = TemplateCompany.search([
                ('template', 'in', templates),
                ('company', 'in', to_remove),
                ])
            TemplateCompany.delete(to_delete)

    @classmethod
    def check_models_by_company(cls):
        return ('sale.line', 'purchase.line', 'account.invoice.line',
            'stock.move', 'stock.order_point', 'production', 'account.asset',
            'project.expense', 'commission', 'product.price_list.line')

    @classmethod
    def check_remove_templates_by_company(cls, templates, companies):
        pool = Pool()
        Model = pool.get('ir.model')

        for model in cls.check_models_by_company():
            try:
                MModel = pool.get(model)
            except KeyError:
                continue

            company_field = {
                'sale.line': 'sale.company',
                'purchase.line': 'purchase.company',
                'project.expense': 'work.company',
                'commission': 'agent.company',
                'product.price_list.line': 'price_list.company',
                }.get(model, 'company')
            with Transaction().set_context(_check_access=False):
                if MModel.search([
                        ('product.template', 'in', templates),
                        (company_field, 'in', companies),
                        ]):
                    model, = Model.search(
                        [('name', '=', model)], limit=1)
                    raise AccessError(
                        gettext(
                            'product_company.'
                            'msg_can_not_remove_model_companies',
                            model=model.rec_name))


class TemplateCompany(ModelSQL):
    'Template - Company'
    __name__ = 'product.template-company'
    _table = 'product_company_rel'
    template = fields.Many2One('product.template', 'Template', ondelete='CASCADE',
            required=True, context={
                'company': Eval('company', -1),
            }, depends=['company'])
    company = fields.Many2One('company.company', 'Company',
        ondelete='CASCADE', required=True)
