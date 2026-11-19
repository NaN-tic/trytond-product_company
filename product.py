# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from sql import Null
from trytond.model import ModelSQL, fields
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction
from trytond.pyson import Eval
from trytond.i18n import gettext
from trytond.exceptions import UserError
from trytond.model.exceptions import AccessError


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'
    companies = fields.Function(fields.Many2Many('product.template-company',
        'template', 'company', 'Companies', domain=[
            ('id', 'in', Eval('context', {}).get('companies', [])),
        ]), 'get_companies',
        searcher='search_companies_field', setter='set_companies_field')

    current_company = fields.Function(fields.Boolean('Current Company'),
        'get_current_company', searcher='search_current_company')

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

    def get_current_company(self, name):
        pool = Pool()
        User = pool.get('res.user')
        Company = pool.get('company.company')

        user = User(Transaction().user)
        # If user is the 'root', use the context company, so the root has not
        # companies set.
        user_company = (user.company if user.id != 0
            else Company(Transaction().context.get('company')))

        # Return "True" if we have no companies set in template register
        # or we have the same company as user
        if not self.companies:
            return True

        for company in self.companies:
            if company == user_company:
                return True
        return False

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
        pool = Pool()
        TemplateCompany = pool.get('product.template-company')
        User = pool.get('res.user')
        Company = pool.get('company.company')

        product_company = TemplateCompany.__table__()

        user = User(Transaction().user)
        # If user is root, use the context company, so the root has not
        # companies.
        user_company = (user.company if user.id != 0
            else Company(Transaction().context.get('company')))

        if not user_company:
            companies = Company.search([], limit=1)
            # If there are no companies yet, then allow access
            # to all templates
            if not companies:
                return []
            return [('id', '=', -1)]

        with_company = product_company.select(product_company.template,
            where=product_company.company == user_company.id)

        product_company2 = TemplateCompany.__table__()
        without_company = product_company2.select(product_company2.template)

        if (clause[1] == '=') == bool(clause[2]):
            return ['OR',
                ('id', 'in', with_company),
                ('id', 'not in', without_company),
                ]
        else:
            return [
                ('id', 'not in', with_company),
                ('id', 'in', without_company),
                ]
        return []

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
            'stock.move')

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
