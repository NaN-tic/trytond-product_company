# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval, If


class Control(metaclass=PoolMeta):
    __name__ = 'quality.control'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        company = Eval('company', None)
        cls.product.depends.add('company')
        cls.product.context['company'] = If(
            company, company, Eval('context', {}).get('company', None))
        cls.product.context['required_companies'] = If(company, [company], [])
        cls.product.domain.append((
                'template.available_for_companies', '=', True))


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            Control = Pool().get('quality.control')
            controls = Control.search([('product.template', 'in', templates)])
            if controls:
                Control._validate(controls, ['product'])
