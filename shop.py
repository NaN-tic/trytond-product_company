# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval, If


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        companies = Eval('companies', [])
        cls.shops.domain.append(
            If(companies, ('company', 'in', companies), ()))

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            Link = cls.shops.get_relation()
            links = Link.search([('template', 'in', templates)])
            if links:
                Link._validate(links, ['template'])


class TemplateSaleShop(metaclass=PoolMeta):
    __name__ = 'product.template-sale.shop'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.add('shop')
        cls.template.context['required_companies'] = [
            Eval('_parent_shop', {}).get('company', -1)]
        cls.template.domain.append(('available_for_companies', '=', True))


class SaleShop(metaclass=PoolMeta):
    __name__ = 'sale.shop'

    @classmethod
    def validate_fields(cls, shops, field_names):
        super().validate_fields(shops, field_names)
        if 'company' in field_names:
            Link = Pool().get('product.template-sale.shop')
            links = Link.search([('shop', 'in', shops)])
            if links:
                Link._validate(links, ['template'])


class WebTemplate(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def validate_fields(cls, templates, field_names):
        super().validate_fields(templates, field_names)
        if 'companies' in field_names:
            Link = Pool().get('web.shop-product.product')
            links = Link.search([
                    ('product.template', 'in', templates),
                    ('active', '=', True),
                    ])
            if links:
                Link._validate(links, ['product'])


class Product(metaclass=PoolMeta):
    __name__ = 'product.product'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        companies = Eval('companies', [])
        cls.web_shops.domain.append(
            If(companies, ('company', 'in', companies), ()))


class WebShop(metaclass=PoolMeta):
    __name__ = 'web.shop'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.products.domain.append(('template.current_company', '=', True))


class WebShopProduct(metaclass=PoolMeta):
    __name__ = 'web.shop-product.product'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.__access__.add('shop')
        cls.product.depends.add('shop')
        cls.product.context['required_companies'] = [
            Eval('_parent_shop', {}).get('company', -1)]
        # Inactive links are pending removals for the next synchronization.
        cls.product.domain.append(If(Eval('active', True),
                ('template.available_for_companies', '=', True), ()))
