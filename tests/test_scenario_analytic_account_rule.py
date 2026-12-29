from proteus import Model, Wizard
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    CATALOG_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction


class TestAnalyticAccountRule(ScenarioTestCase):
    modules = CATALOG_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Rule = Model.get('analytic_account.rule')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        unit, = Uom.find([('name', '=', 'Unit')])

        # Analytic rules have no product until account_product is activated.
        self.assertNotIn('product', Rule._fields)
        general = Rule()
        general.save()
        shared = Template(name='Shared', default_uom=unit)
        shared.save()
        shared.companies.pop()
        shared.save()

        Module = Model.get('ir.module')
        module, = Module.find([('name', '=', 'account_product')])
        Module.click([module], 'activate')
        Wizard('ir.module.activate_upgrade').execute('upgrade')
        Model.reset()
        set_user(config.user)
        Category = Model.get('product.category')
        Company = Model.get('company.company')
        Product = Model.get('product.product')
        Rule = Model.get('analytic_account.rule')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.company_filter = 'all'
        admin.save()
        set_user(admin)

        unit = Uom(unit.id)
        shared_product, = Template(shared.id).products
        local = Template(name='Local', default_uom=unit)
        local.save()
        local_product, = local.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit)
            other.save()
            other_product, = other.products

        self.assertEqual(config.context['company'], first.id)
        rule = Rule(company=second)
        field = Rule._fields['product']
        decoder = PYSONDecoder(rule._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual(set(products), {shared_product, other_product})
        rule.product = local_product
        with self.assertRaises(DomainValidationError):
            rule.save()
        rule.product = other_product
        rule.save()
        with self.assertRaises(DomainValidationError):
            Rule.write([rule.id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Rule.write([rule.id], {'company': first.id}, config.context)

        with config.set_context(company=second.id):
            other.companies.append(Company(first.id))
            other.save()
        remove_second = {'companies': [('remove', [second.id])]}
        with self.assertRaises(AccessError):
            Template.write([other.id], remove_second, config.context)
        rule.product = shared_product
        rule.save()
        Template.write([other.id], remove_second, config.context)
        rule.company = first
        rule.save()

        category = Category(name='Accessories')
        category.save()
        by_category = Rule(company=first, product_category=category)
        by_category.save()
        with Transaction().start(config.database_name, config.user,
                context=config.context):
            Rule = Pool().get('analytic_account.rule')
            pattern = {
                'company': first.id, 'product': local_product.id,
                'product_categories': [category.id],
                }
            self.assertFalse(Rule(rule.id).match(pattern))
            self.assertTrue(Rule(by_category.id).match(pattern))
            pattern['product_categories'] = []
            self.assertFalse(Rule(by_category.id).match(pattern))
            self.assertTrue(Rule(general.id).match(pattern))
