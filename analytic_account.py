# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import PoolMeta

from .product import DocumentLineCompanyMixin


class Rule(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'analytic_account.rule'


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def check_models_by_company(cls):
        return super().check_models_by_company() + ('analytic_account.rule',)
