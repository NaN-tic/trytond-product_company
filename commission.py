# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.model import ModelSQL, Unique, fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval

from .product import CompaniesMixin, DocumentLineCompanyMixin


class Commission(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'commission'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends('agent', '_parent_agent.company')
    def on_change_with_company(self, name=None):
        return self.agent.company if self.agent else None


class Agent(metaclass=PoolMeta):
    __name__ = 'commission.agent'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.products.depends.add('company')
        cls.products.domain.append(('current_company', '=', True))
        cls.plan.depends.add('company')
        cls.plan.context['company'] = Eval('company', -1)
        cls.plan.domain.append(['OR',
                ('companies', '=', None),
                ('companies', '=', Eval('company', -1)),
                ])

    @classmethod
    def on_modification(cls, mode, records, field_names=None):
        super().on_modification(mode, records, field_names=field_names)
        if mode == 'write' and 'company' in field_names:
            Commission = Pool().get('commission')
            commissions = Commission.search([('agent', 'in', records)])
            if commissions:
                Commission._validate(commissions, ['product'])


class PlanCompany(ModelSQL):
    "Commission Plan - Company"
    __name__ = 'commission.plan-company.company'

    plan = fields.Many2One(
        'commission.plan', "Plan", required=True, ondelete='CASCADE')
    company = fields.Many2One(
        'company.company', "Company", required=True, ondelete='CASCADE')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        table = cls.__table__()
        cls._sql_constraints.append((
                'plan_company_unique',
                Unique(table, table.plan, table.company),
                'product_company.msg_commission_plan_company_unique'))


class Plan(CompaniesMixin, metaclass=PoolMeta):
    __name__ = 'commission.plan'

    companies = fields.Many2Many(
        'commission.plan-company.company', 'plan', 'company', "Companies",
        domain=[('id', 'in', Eval('context', {}).get('companies', []))],
        help="Leave empty to share this commission plan with all companies.")

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.commission_product.depends.add('companies')
        cls.commission_product.context['required_companies'] = Eval(
            'companies', [])
        cls.commission_product.domain.append((
                'template.available_for_companies', '=', True))

    @classmethod
    def validate_fields(cls, plans, field_names):
        super().validate_fields(plans, field_names)
        if 'companies' in field_names:
            pool = Pool()
            Line = pool.get('commission.plan.line')
            Agent = pool.get('commission.agent')
            lines = Line.search([('plan', 'in', plans)])
            if lines:
                Line._validate(lines, ['product'])
            agents = Agent.search([('plan', 'in', plans)])
            if agents:
                Agent._validate(agents, ['plan'])


class PlanLine(metaclass=PoolMeta):
    __name__ = 'commission.plan.line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.product.depends.add('plan')
        cls.product.context['required_companies'] = Eval(
            '_parent_plan', {}).get('companies', [])
        cls.product.domain.append((
                'template.available_for_companies', '=', True))


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            for model, field in [
                    ('commission.plan', 'commission_product'),
                    ('commission.plan.line', 'product'),
                    ]:
                Model = Pool().get(model)
                records = Model.search([
                        (f'{field}.template', 'in', templates)])
                if records:
                    Model._validate(records, [field])
        if {'companies', 'principals'} & field_names:
            Agent = Pool().get('commission.agent')
            agents = Agent.search([('products', 'in', templates)])
            if agents:
                Agent._validate(agents, ['products'])
