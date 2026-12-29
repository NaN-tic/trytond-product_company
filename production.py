# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.model import ModelSQL, Unique, fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval

from .product import (
    CompaniesMixin, CompanyAvailabilityMixin, DocumentLineCompanyMixin,
    ProductCompanyMixin)


class BOMCompany(ModelSQL):
    "Bill of Materials - Company"
    __name__ = 'production.bom-company.company'

    bom = fields.Many2One(
        'production.bom', "BOM", required=True, ondelete='CASCADE')
    company = fields.Many2One(
        'company.company', "Company", required=True, ondelete='CASCADE')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        table = cls.__table__()
        cls._sql_constraints.append((
                'bom_company_unique', Unique(table, table.bom, table.company),
                'product_company.msg_bom_company_unique'))


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            for model in ['production.bom.input', 'production.bom.output']:
                Line = Pool().get(model)
                lines = Line.search([('product.template', 'in', templates)])
                if lines:
                    Line._validate(lines, ['product'])


class BOM(CompaniesMixin, CompanyAvailabilityMixin, metaclass=PoolMeta):
    __name__ = 'production.bom'

    companies = fields.Many2Many(
        'production.bom-company.company', 'bom', 'company', "Companies",
        domain=[('id', 'in', Eval('context', {}).get('companies', []))],
        help="Leave empty to share this BOM with all companies.")

    @classmethod
    def validate_fields(cls, boms, field_names):
        super().validate_fields(boms, field_names)
        if 'companies' in field_names:
            for model in ['production.bom.input', 'production.bom.output']:
                Line = Pool().get(model)
                lines = Line.search(['OR',
                        ('bom', 'in', boms),
                        ('phantom_bom', 'in', boms),
                        ])
                if lines:
                    Line._validate(lines, ['product', 'phantom_bom'])


class BOMLineMixin:
    __slots__ = ()

    @classmethod
    def __setup__(cls):
        super().__setup__()
        companies = Eval('_parent_bom', {}).get('companies', [])
        cls.product.depends.add('bom')
        cls.phantom_bom.depends.add('bom')
        cls.product.context['required_companies'] = companies
        cls.product.domain.append((
                'template.available_for_companies', '=', True))
        cls.phantom_bom.context['required_companies'] = companies
        cls.phantom_bom.domain.append(('available_for_companies', '=', True))


class BOMInput(BOMLineMixin, metaclass=PoolMeta):
    __name__ = 'production.bom.input'


class BOMOutput(BOMLineMixin, metaclass=PoolMeta):
    __name__ = 'production.bom.output'


class ProductBOM(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'product.product-production.bom'


class ProductionLeadTime(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'production.lead_time'


class Production(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'production'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        for field in (cls.bom, cls.inputs, cls.outputs):
            field.context['company'] = Eval('company', -1)
            field.depends.add('company')
        cls.bom.domain.append(['OR',
                ('companies', '=', None),
                ('companies', '=', Eval('company', -1)),
                ])
