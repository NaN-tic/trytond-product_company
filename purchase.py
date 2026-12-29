# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from collections import defaultdict

from trytond.exceptions import UserError
from trytond.i18n import gettext
from trytond.model import ModelView, fields
from trytond.pool import Pool, PoolMeta
from trytond.pyson import Eval

from .product import DocumentCompanyMixin, DocumentLineCompanyMixin


class PurchaseLineCompanyMixin(DocumentLineCompanyMixin):
    __slots__ = ()

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.product_supplier.context['company'] = Eval('company', None)
        cls.product_supplier.domain.append(
            ('company', '=', Eval('company', -1)))
        cls.product_supplier.depends.add('company')

    @classmethod
    def _get_company_validation_fields(cls):
        return super()._get_company_validation_fields() + ['product_supplier']


class Purchase(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.purchase'


class PurchaseLine(PurchaseLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.line'


class AmendmentLine(PurchaseLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.amendment.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends(methods=['on_change_with_purchase'])
    def on_change_with_company(self, name=None):
        purchase = self.on_change_with_purchase()
        return purchase.company if purchase else None


class BlanketAgreement(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.blanket_agreement'


class BlanketAgreementLine(PurchaseLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.blanket_agreement.line'


class PurchaseRequest(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.request'


class Requisition(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.requisition'


class RequisitionLine(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'purchase.requisition.line'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends('requisition', '_parent_requisition.company')
    def on_change_with_company(self, name=None):
        return self.requisition.company if self.requisition else None


class IntercompanyPurchase(metaclass=PoolMeta):
    __name__ = 'purchase.purchase'

    @classmethod
    @ModelView.button
    def confirm(cls, purchases):
        Company = Pool().get('company.company')
        sellers = {c.party: c for c in Company.search([
                    ('party', 'in', [p.party for p in purchases]),
                    ])}
        for purchase in purchases:
            if seller := sellers.get(purchase.party):
                purchase.check_intercompany_products(seller)
        super().confirm(purchases)

    def check_intercompany_products(self, seller):
        TemplateCompany = Pool().get('product.template-company')
        products = [line.product for line in self.lines if line.product]
        if not products:
            return
        # Read all assignments, including companies outside the user's scope.
        companies = defaultdict(set)
        for link in TemplateCompany.search([
                ('template', 'in', [p.template for p in products]),
                ]):
            companies[link.template].add(link.company)
        for product in products:
            assigned = companies[product.template]
            for company in (self.company, seller):
                if assigned and company not in assigned:
                    raise UserError(gettext(
                            'product_company.msg_intercompany_product',
                            purchase=self.rec_name, product=product.rec_name,
                            company=company.rec_name))
