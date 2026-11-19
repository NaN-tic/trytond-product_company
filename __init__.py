from trytond.pool import Pool

from . import configuration, product, user


def register():
    Pool.register(
        configuration.Configuration,
        configuration.ProductConfigurationCompany,
        product.TemplateCompany,
        product.Template,
        user.User,
        module="product_company", type_="model")
