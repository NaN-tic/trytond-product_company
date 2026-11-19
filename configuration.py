# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.model import ModelSQL, fields
from trytond.pool import PoolMeta


class Configuration(metaclass=PoolMeta):
    __name__ = 'product.configuration'

    default_companies = fields.Many2Many(
        'product.configuration-company', 'configuration', 'company',
        'Default Companies', help='Default companies when create a product')


class ProductConfigurationCompany(ModelSQL):
    'Product Configuration Company'
    __name__ = 'product.configuration-company'
    configuration = fields.Many2One(
        'product.configuration', "Configuration",
        ondelete='CASCADE', required=True)
    company = fields.Many2One(
        'company.company', "Company", ondelete='CASCADE', required=True)
