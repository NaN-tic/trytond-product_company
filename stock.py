# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.model import fields
from trytond.pool import PoolMeta
from trytond.pyson import Eval
from trytond.transaction import Transaction

from .product import (
    DocumentCompanyMixin, DocumentLineCompanyMixin, ProductCompanyMixin)


class CostPriceRevision(metaclass=PoolMeta):
    __name__ = 'product.cost_price.revision'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.template.depends.update({'cost_price', 'date'})
        cls.template.domain.append(('current_company', '=', True))
        cls.product.domain.append(('template.current_company', '=', True))


class ExternalReception(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.external.reception'


class ExternalReceptionLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.external.reception.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @staticmethod
    def default_company():
        return Transaction().context.get('company')

    @fields.depends('reception', '_parent_reception.company')
    def on_change_with_company(self, name=None):
        if self.reception:
            return self.reception.company
        return self.default_company()


class ExternalReceptionLineLot(metaclass=PoolMeta):
    __name__ = 'stock.external.reception.line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.lot.context['company'] = Eval('company', -1)
        cls.lot.depends.add('company')


class Forecast(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.forecast'


class ForecastLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.forecast.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends('forecast', '_parent_forecast.company')
    def on_change_with_company(self, name=None):
        return self.forecast.company if self.forecast else None


class Inventory(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.inventory'


class InventoryLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.inventory.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends('inventory', '_parent_inventory.company')
    def on_change_with_company(self, name=None):
        return self.inventory.company if self.inventory else None


class InventoryCountSearch(metaclass=PoolMeta):
    __name__ = 'stock.inventory.count.search'

    company = fields.Many2One('company.company', "Company", readonly=True)

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.search.context['company'] = Eval('company', -1)
        cls.search.depends.add('company')


class InventoryCount(metaclass=PoolMeta):
    __name__ = 'stock.inventory.count'

    def default_search(self, fields):
        return {'company': self.record.company.id}


class Move(metaclass=PoolMeta):
    __name__ = 'stock.move'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.product.domain.append(('template.current_company', '=', True))


class Lot(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.lot'


class LotTrace(metaclass=PoolMeta):
    __name__ = 'stock.lot.trace'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.lot.context['company'] = Eval('company', -1)
        cls.lot.depends.add('company')


class InventoryLineLot(metaclass=PoolMeta):
    __name__ = 'stock.inventory.line'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.lot.context['company'] = Eval('company', -1)
        cls.lot.depends.add('company')


class MoveLot(metaclass=PoolMeta):
    __name__ = 'stock.move'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.lot.context['company'] = Eval('company', -1)
        cls.lot.depends.add('company')


class OrderPoint(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.order_point'


class Plan(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.plan'


class PlanLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.plan.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends('plan', '_parent_plan.company')
    def on_change_with_company(self, name=None):
        return self.plan.company if self.plan else None


class ProductLocation(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.product.location'


class ProductLocationPlace(ProductCompanyMixin, metaclass=PoolMeta):
    __name__ = 'stock.product.location.place'
