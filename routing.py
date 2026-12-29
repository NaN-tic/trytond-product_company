# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.model import ModelSQL, Unique, fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval, If, Len
from trytond.transaction import inactive_records

from .product import CompaniesMixin, CompanyAvailabilityMixin


def compatible_companies(companies):
    # A shared routing or BOM can be linked to any company.
    return If(companies, ['OR',
            ('companies', '=', None),
            ('companies', 'in', companies),
            ], [])


class RoutingCompany(ModelSQL):
    "Routing - Company"
    __name__ = 'production.routing-company.company'

    routing = fields.Many2One(
        'production.routing', "Routing", required=True, ondelete='CASCADE')
    company = fields.Many2One(
        'company.company', "Company", required=True, ondelete='CASCADE')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        table = cls.__table__()
        cls._sql_constraints.append((
                'routing_company_unique',
                Unique(table, table.routing, table.company),
                'product_company.msg_routing_company_unique'))


class Routing(CompaniesMixin, CompanyAvailabilityMixin, metaclass=PoolMeta):
    __name__ = 'production.routing'

    companies = fields.Many2Many(
        'production.routing-company.company', 'routing', 'company',
        "Companies",
        domain=[('id', 'in', Eval('context', {}).get('companies', []))],
        help="Leave empty to share this routing with all companies.")

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.boms.domain.append(compatible_companies(Eval('companies', [])))

    @classmethod
    def validate_fields(cls, routings, field_names):
        super().validate_fields(routings, field_names)
        if 'companies' in field_names:
            Production = Pool().get('production')
            productions = Production.search([
                    ('routing', 'in', routings),
                    ('state', 'not in', ['done', 'cancelled']),
                    ])
            if productions:
                Production._validate(productions, ['routing'])


class BOM(metaclass=PoolMeta):
    __name__ = 'production.bom'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.routings.domain.append(compatible_companies(Eval('companies', [])))


class RoutingBOM(metaclass=PoolMeta):
    __name__ = 'production.routing-production.bom'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.update({'routing', 'bom'})
        cls.bom.depends.add('routing')
        cls.bom.domain.append(compatible_companies(
                Eval('_parent_routing', {}).get('companies', [])))


class Production(metaclass=PoolMeta):
    __name__ = 'production'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.routing.context['company'] = Eval('company', -1)
        cls.routing.depends.add('company')
        cls.routing.domain.append(['OR',
                ('companies', '=', None),
                ('companies', '=', Eval('company', -1)),
                ])


class Outsourcing(metaclass=PoolMeta):
    __name__ = 'production.routing'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        companies = Eval('companies', [])
        cls.supplier_service.depends.add('companies')
        cls.supplier_service.on_change.add('companies')
        cls.supplier_service.context['required_companies'] = companies
        cls.supplier_service.domain.append((
                'template.available_for_companies', '=', True))
        cls.supplier_service_supplier.domain.append((
                'company', 'in', If(Len(companies) == 1, companies, [])))

    @fields.depends('companies')
    def _get_product_supplier_pattern(self):
        pattern = super()._get_product_supplier_pattern()
        pattern['company'] = (
            self.companies[0].id if len(self.companies) == 1 else -1)
        return pattern


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            Routing = Pool().get('production.routing')
            with inactive_records():
                routings = Routing.search([
                        ('supplier_service.template', 'in', templates)])
                if routings:
                    Routing._validate(routings, ['supplier_service'])


class ProductSupplier(metaclass=PoolMeta):
    __name__ = 'purchase.product_supplier'

    @classmethod
    def validate_fields(cls, suppliers, field_names):
        super().validate_fields(suppliers, field_names)
        if 'company' in field_names:
            Routing = Pool().get('production.routing')
            with inactive_records():
                routings = Routing.search([
                        ('supplier_service_supplier', 'in', suppliers)])
                if routings:
                    Routing._validate(routings, ['supplier_service_supplier'])
