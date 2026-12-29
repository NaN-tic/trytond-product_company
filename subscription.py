# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import PoolMeta

from .product import ProductCompanyMixin


class Service(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'sale.subscription.service'
