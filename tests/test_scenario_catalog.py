import unittest

from proteus import Model
from trytond.exceptions import UserError
from trytond.modules.company.tests.tools import create_company
from trytond.tests.test_tryton import drop_db
from trytond.tests.tools import activate_modules, set_user


class TestCatalog(unittest.TestCase):

    def setUp(self):
        drop_db()
        super().setUp()

    def tearDown(self):
        drop_db()
        super().tearDown()

    def test(self):
        config = activate_modules('product_company')
        create_company()
        Company = Model.get('company.company')
        Template = Model.get('product.template')
        Product = Model.get('product.product')
        Identifier = Model.get('product.identifier')
        User = Model.get('res.user')
        Group = Model.get('res.group')
        Uom = Model.get('product.uom')
        company, = Company.find([])
        unit, = Uom.find([('name', '=', 'Unit')])
        template = Template(name='Catalog product', default_uom=unit)
        template.save()
        product, = template.products
        identifier = Identifier(product=product, code='CATALOG')
        identifier.save()
        admin = User(config.user)
        editor = User(name='Catalog editor', login='catalog', company=company)
        editor.companies.append(Company(company.id))
        group, = Group.find([('name', '=', 'Product Administration')])
        editor.groups.append(group)
        editor.save()
        set_user(editor)
        self.assertTrue(Template.find([('id', '=', template.id)]))
        self.assertTrue(Product.find([('id', '=', product.id)]))
        self.assertTrue(Identifier.find([('id', '=', identifier.id)]))
        template = Template(template.id)
        template.companies.pop()
        with self.assertRaises(UserError):
            template.save()
        set_user(admin)
        template = Template(template.id)
        self.assertEqual([c.id for c in template.companies], [company.id])
        template.companies.pop()
        template.save()
        self.assertFalse(Template(template.id).companies)
        Template.delete([template])
        self.assertFalse(Product.find([('id', '=', product.id)]))
        self.assertFalse(Identifier.find([('id', '=', identifier.id)]))
