# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from sql import With
from trytond.model import ModelSQL, Unique, fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval
from trytond.transaction import (
    Transaction, inactive_records, without_check_access)

from .product import CompaniesMixin


class PlanCompany(ModelSQL):
    "Product Cost Plan - Company"
    __name__ = 'product.cost.plan-company.company'

    plan = fields.Many2One(
        'product.cost.plan', "Plan", required=True, ondelete='CASCADE')
    company = fields.Many2One(
        'company.company', "Company", required=True, ondelete='CASCADE')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        table = cls.__table__()
        cls._sql_constraints.append((
                'plan_company_unique',
                Unique(table, table.plan, table.company),
                'product_company.msg_plan_company_unique'))


class Plan(CompaniesMixin, metaclass=PoolMeta):
    __name__ = 'product.cost.plan'

    # TODO: Store costs per company. Recalculating a shared plan currently
    # uses the active company's prices and changes the costs for all users.
    companies = fields.Many2Many(
        'product.cost.plan-company.company', 'plan', 'company', "Companies",
        domain=[('id', 'in', Eval('context', {}).get('companies', []))],
        help="Leave empty to share this cost plan with all companies.")

    @classmethod
    def __setup__(cls):
        super().__setup__()
        for field in [cls.product, cls.bom]:
            field.depends.add('companies')
            field.context['required_companies'] = Eval('companies', [])
        cls.product.domain.append((
                'template.available_for_companies', '=', True))
        cls.bom.domain.append(('available_for_companies', '=', True))

    def create_bom(self, name):
        with Transaction().set_context(
                default_companies=[c.id for c in self.companies]):
            return super().create_bom(name)

    @classmethod
    def validate_fields(cls, plans, field_names):
        super().validate_fields(plans, field_names)
        if 'companies' in field_names:
            pool = Pool()
            PlanBOM = pool.get('product.cost.plan.bom_line')
            Line = pool.get('product.cost.plan.product_line')
            boms = PlanBOM.search([('plan', 'in', plans)])
            if boms:
                PlanBOM._validate(boms, ['product', 'bom'])
            lines = Line.search([('root_plan', 'in', plans)])
            if lines:
                Line._validate(lines, ['product'])


class PlanBOM(metaclass=PoolMeta):
    __name__ = 'product.cost.plan.bom_line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('plan')
        companies = Eval('_parent_plan', {}).get('companies', [])
        for field in [cls.product, cls.bom]:
            field.depends.add('plan')
            field.context['required_companies'] = companies
        cls.product.domain.append((
                'template.available_for_companies', '=', True))
        cls.bom.domain.append(('available_for_companies', '=', True))


class PlanProductLine(metaclass=PoolMeta):
    __name__ = 'product.cost.plan.product_line'

    root_plan = fields.Function(
        fields.Many2One('product.cost.plan', "Cost Plan"), 'get_root_plan',
        searcher='search_root_plan')
    plan_companies = fields.Function(
        fields.Many2Many('company.company', None, None, "Plan Companies"),
        'on_change_with_plan_companies')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('root_plan')
        cls.product.depends.update({'plan', 'parent', 'plan_companies'})
        cls.product.context['required_companies'] = Eval(
            '_parent_plan', {}).get('companies', Eval('plan_companies', []))
        cls.product.domain.append((
                'template.available_for_companies', '=', True))

    def get_root_plan(self, name):
        plan = self.get_plan()
        return plan.id if plan else None

    @classmethod
    @inactive_records
    @without_check_access
    def search_root_plan(cls, name, clause):
        # Only top-level lines store the plan. Apply its rules to the entire
        # tree without reapplying this same rule when selecting the roots.
        field = clause[0].replace(name, 'plan', 1)
        roots = cls.search([
                ('plan', '!=', None),
                (field, *clause[1:]),
                ], query=True, order=[])
        line = cls.__table__()
        tree = With('id', query=roots, recursive=True)
        tree.query |= line.join(tree, condition=line.parent == tree.id).select(
            line.id)
        return [('id', 'in', tree.select(tree.id, with_=[tree]))]

    @fields.depends('plan', '_parent_plan.companies',
        'parent', '_parent_parent.plan_companies')
    def on_change_with_plan_companies(self, name=None):
        if self.plan:
            return [c.id for c in self.plan.companies]
        if self.parent:
            return [c.id for c in self.parent.plan_companies]
        return []

    @classmethod
    def validate_fields(cls, lines, field_names):
        super().validate_fields(lines, field_names)
        if {'plan', 'parent'} & field_names:
            # Moving a subtree can change the plan of every descendant.
            children = cls.search([
                    ('parent', 'child_of', [line.id for line in lines]),
                    ('id', 'not in', lines),
                    ])
            if children:
                cls._validate(children, ['product'])


class PlanCost(metaclass=PoolMeta):
    __name__ = 'product.cost.plan.cost'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('plan')


class PlanOperationLine(metaclass=PoolMeta):
    __name__ = 'product.cost.plan.step_line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('plan')


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            for model in ['product.cost.plan', 'product.cost.plan.bom_line',
                    'product.cost.plan.product_line']:
                Model = Pool().get(model)
                records = Model.search([('product.template', 'in', templates)])
                if records:
                    Model._validate(records, ['product'])


class BOM(metaclass=PoolMeta):
    __name__ = 'production.bom'

    @classmethod
    def validate_fields(cls, boms, field_names):
        super().validate_fields(boms, field_names)
        if 'companies' in field_names:
            for model in ['product.cost.plan', 'product.cost.plan.bom_line']:
                Model = Pool().get(model)
                records = Model.search([('bom', 'in', boms)])
                if records:
                    Model._validate(records, ['bom'])
