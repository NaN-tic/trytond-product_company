# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import PoolMeta

from .product import DocumentLineCompanyMixin


class Asset(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'account.asset'


class TemplateAccount(metaclass=PoolMeta):
    __name__ = 'product.template.account'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.update({'account_depreciation', 'account_asset'})
