# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.model import fields
from trytond.pool import PoolMeta
from trytond.pyson import Eval

from .product import ProductCompanyMixin


class Service(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'contract.service'


class ContractLine(metaclass=PoolMeta):
    __name__ = 'contract.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.service.context['company'] = Eval('company', -1)
        cls.service.depends.add('company')
        cls.service.domain.append(('product_current_company', '=', True))

    @fields.depends('contract', '_parent_contract.company')
    def on_change_with_company(self, name=None):
        return self.contract.company if self.contract else None
