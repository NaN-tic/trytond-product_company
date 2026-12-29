# The COPYRIGHT file at the top level of this repository contains the full
# copyright notices and license terms.
from trytond.model import fields
from trytond.pool import PoolMeta
from trytond.pyson import Eval

from .product import DocumentCompanyMixin, DocumentLineCompanyMixin


class Work(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'project.work'

    @classmethod
    def __setup__(cls):
        super().__setup__()
        cls.children.context['company'] = Eval('company', -1)
        cls.children.depends.add('company')


class WorkExpense(DocumentCompanyMixin, metaclass=PoolMeta):
    __name__ = 'project.work'

    @classmethod
    def _get_company_lines_field(cls):
        return cls.expenses


class Expense(DocumentLineCompanyMixin, metaclass=PoolMeta):
    __name__ = 'project.expense'

    company = fields.Function(
        fields.Many2One('company.company', "Company"),
        'on_change_with_company')

    @fields.depends('work', '_parent_work.company')
    def on_change_with_company(self, name=None):
        return self.work.company if self.work else None


class Template(metaclass=PoolMeta):
    __name__ = 'product.template'

    @classmethod
    def check_models_by_company(cls):
        return super().check_models_by_company() + ('project.work',)
