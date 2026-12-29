# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from collections import defaultdict

from trytond.model import dualmethod, fields
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction, inactive_records

from .product import DocumentCompanyMixin, DocumentLineCompanyMixin


class PriceList(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'product.price_list'


class PriceListLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'product.price_list.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends('price_list', '_parent_price_list.company')
    def on_change_with_company(self, name=None):
        return self.price_list.company if self.price_list else None


class PriceListCache(metaclass=PoolMeta):
    __name__ = 'product.price_list'

    @dualmethod
    def fill_cache(cls, price_lists=None, products=None):
        pool = Pool()
        Product = pool.get('product.product')
        Cache = pool.get('product.price_list.cache')
        transaction = Transaction()

        domain = [('template.current_company', '=', True)]
        if products is not None:
            products = set(map(int, products))
            if not products:
                return
            domain.append(('id', 'in', list(products)))

        if price_lists is None:
            company = transaction.context.get('company')
            price_lists = cls.search(
                [('company', '=', company)] if company else [])
        by_company = defaultdict(list)
        for price_list in price_lists:
            by_company[price_list.company.id].append(price_list)

        for company, lists in by_company.items():
            with transaction.set_context(company=company):
                available = Product.search(domain, order=[])
                # The parent clears only the products it will rebuild.
                if products is None:
                    cache = Cache.__table__()
                    cursor = transaction.connection.cursor()
                    cursor.execute(*cache.select(cache.product, distinct=True,
                            where=cache.price_list.in_([p.id for p in lists])))
                    candidates = {product for product, in cursor}
                else:
                    candidates = products
                obsolete = candidates.difference(map(int, available))
                if obsolete:
                    Cache.clear(price_lists=lists, products=obsolete)
                if available:
                    super().fill_cache(price_lists=lists, products=available)

    @classmethod
    def on_modification(cls, mode, records, field_names=None):
        super().on_modification(mode, records, field_names=field_names)
        if mode == 'write' and 'company' in field_names:
            Cache = Pool().get('product.price_list.cache')
            Cache.clear(price_lists=records)


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def on_modification(cls, mode, records, field_names=None):
        super().on_modification(mode, records, field_names=field_names)
        if mode == 'write' and 'companies' in field_names:
            pool = Pool()
            Product = pool.get('product.product')
            Cache = pool.get('product.price_list.cache')
            with inactive_records():
                products = Product.search([('template', 'in', records)],
                    order=[])
            if products:
                Cache.clear(products=products)
