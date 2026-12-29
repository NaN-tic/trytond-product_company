# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.pool import Pool, PoolMeta
from trytond.transaction import Transaction


_ACTIVE_COMPANY_MODELS = {
    'product.list_price', 'product.cost_price', 'product.cost_price_method',
    'product.cost_price.revision', 'product.special_price',
    'product.gross_price', 'product.rental.price', 'product.template.account',
    'production.bom', 'production.routing', 'product.product-production.bom',
    'production.lead_time', 'product.cost.plan', 'commission.plan',
    'sales.forecast.manual_line'}


class Rule(metaclass=PoolMeta):
    __name__ = 'ir.rule'

    @staticmethod
    def _active_company():
        transaction = Transaction()
        company = transaction.context.get('company')
        if not company:
            return -1
        pool = Pool()
        if company in pool.get('res.user').get_companies():
            return company
        # With the "Current" filter, the cached list may still refer to the
        # previous company after a context switch. Check membership directly.
        UserCompany = pool.get('res.user-company.company')
        if '_companies' not in transaction.context and UserCompany.search([
                    ('user', '=', transaction.user),
                    ('company', '=', company),
                    ], limit=1, order=[]):
            return company
        return -1

    @classmethod
    def _get_context(cls, model_name):
        context = super()._get_context(model_name)
        if model_name in _ACTIVE_COMPANY_MODELS:
            context['active_company'] = cls._active_company()
        return context

    @classmethod
    def _get_cache_key(cls, model_names):
        key = super()._get_cache_key(model_names)
        if model_names & _ACTIVE_COMPANY_MODELS:
            key = (*key, cls._active_company())
        return key
