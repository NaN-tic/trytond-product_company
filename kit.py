# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval
from trytond.transaction import inactive_records


class ProductKitLine(metaclass=PoolMeta):
    __name__ = 'product.kit.line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        # A kit must always be read with all its components.
        cls.__access__.add('parent')
        cls.product.depends.add('parent')
        cls.product.context['required_companies'] = {
            'product': Eval('parent', -1),
            'template': Eval('_parent_parent', {}).get('template', -1),
            }
        cls.product.domain.append((
                'template.available_for_companies', '=', True))


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            Line = Pool().get('product.kit.line')
            with inactive_records():
                lines = Line.search(['OR',
                        ('parent.template', 'in', templates),
                        ('product.template', 'in', templates),
                        ])
                if lines:
                    Line._validate(lines, ['product'])
