import base64
from unittest.mock import patch

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SHOP_MODULES, ScenarioTestCase)
from trytond.pool import Pool
from trytond.tests.tools import activate_modules, set_user
from trytond.transaction import Transaction, check_access


class TestProductDetails(ScenarioTestCase):
    modules = SHOP_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Attribute = Model.get('product.attribute')
        AttributeSet = Model.get('product.attribute.set')
        Company = Model.get('company.company')
        CompanyFields = Model.get('product.template.company_fields')
        Image = Model.get('product.image')
        ProductAttribute = Model.get('product.product.attribute')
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

        unit, = Uom.find([('name', '=', 'Unit')])

        attribute = Attribute(name='Colour')
        attribute.save()
        attribute_set = AttributeSet(name='Appearance')
        attribute_set.attributes.append(attribute)
        attribute_set.save()
        local = Template(name='Local', default_uom=unit,
            attribute_set=attribute_set)
        local.company_fields.new(company=first)
        local.save()
        restricted_fields, = local.company_fields
        shared = Template(name='Shared', default_uom=unit,
            attribute_set=attribute_set)
        shared.companies.pop()
        shared.company_fields.new(company=second)
        shared.save()
        common, = shared.company_fields
        self.assertEqual({row.id for row in CompanyFields.find([])},
            {restricted_fields.id, common.id})

        by_template = {}
        for template in [local, shared]:
            general = ProductAttribute(template=template, attribute=attribute,
                value_char='Blue')
            general.save()
            variant = ProductAttribute(template=template,
                product=template.products[0], attribute=attribute,
                value_char='Green')
            variant.save()
            by_template[template.id] = {general.id, variant.id}
        self.assertEqual({row.id for row in ProductAttribute.find([])},
            by_template[local.id] | by_template[shared.id])

        png = base64.b64decode(
            'iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8'
            '/x8AAwMCAO+aX1cAAAAASUVORK5CYII=')
        variant_image = Image(template=local, product=local.products[0],
            image=png)
        variant_image.save()
        shared_image = Image(template=shared, image=png)
        shared_image.save()

        # The cache is an internal model without a Proteus read interface.
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            ProductImage = Pool().get('product.image')
            Cache = Pool().get('product.image.cache')
            ProductImage(variant_image.id).get(64)
            ProductImage(shared_image.id).get(64)
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            self.assertEqual(len(Cache.search([])), 2)
            restricted, = Cache.search([
                    ('product_image', '=', variant_image.id),
                    ])

        for template in [local, shared]:
            template.salable = True
            template.esale_available = True
            template.save()
        self._check_shops(config, local, shared, first, second)
        self._check_esale(config, local, shared, second)

        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        visible, = CompanyFields.find([])
        self.assertEqual(visible.id, common.id)
        self.assertTrue(visible.product_current_company)
        with self.assertRaises(AccessError):
            CompanyFields.read([restricted_fields.id], ['salable'],
                config.context)

        visible = ProductAttribute.find([])
        self.assertEqual({row.id for row in visible}, by_template[shared.id])
        for row in visible:
            self.assertTrue(row.product_current_company)
        for record_id in by_template[local.id]:
            with self.assertRaises(AccessError):
                ProductAttribute.read([record_id], ['value_char'],
                    config.context)

        self.assertEqual([i.id for i in Image.find([])], [shared_image.id])
        with Transaction().start(config.database_name, config.user,
                context=config.context), check_access():
            visible, = Cache.search([])
            self.assertEqual(visible.product_image.id, shared_image.id)
            image = ProductImage(shared_image.id)
            self.assertEqual(image.get(64), visible.image)
            self.assertTrue(image.get(128))
            with self.assertRaises(AccessError):
                Cache.read([restricted.id], ['image'])
            for name in ['product.template-sale.shop',
                    'web.shop-product.product']:
                self.assertFalse(Pool().get(name).search([]))

    def _check_shops(self, config, local, shared, first, second):
        Location = Model.get('stock.location')
        Product = Model.get('product.product')
        Shop = Model.get('sale.shop')
        Template = Model.get('product.template')
        WebShop = Model.get('web.shop')
        unit = local.default_uom
        warehouse, = Location.find([('code', '=', 'WH')])
        variant, = local.products
        common, = shared.products
        shop = Shop(name='Local', warehouse=warehouse)
        shop.save()
        web = WebShop(name='Local')
        web.save()
        with config.set_context(company=second.id):
            other = Shop(name='Other', warehouse=warehouse)
            other.save()
            remote = WebShop(name='Other')
            remote.save()
            foreign = Template(name='Other', default_uom=unit, salable=True)
            foreign.save()
            foreign_product, = foreign.products

        for record, field, target, allowed, denied in [
                (local, 'shops', Shop, shop, other),
                (variant, 'web_shops', WebShop, web, remote)]:
            with self.subTest(field=field):
                self.assertEqual(list(record.companies), [first])
                decoder = PYSONDecoder(record._get_eval())
                domain = decoder.decode(record._fields[field]['domain'])
                self.assertEqual(target.find(domain), [allowed])
                with self.assertRaises(DomainValidationError):
                    type(record).write([record.id], {
                            field: [('add', [denied.id])],
                            }, config.context)
                type(record).write([record.id], {
                        field: [('add', [allowed.id])],
                        }, config.context)
                with config.set_context(company=second.id):
                    with self.assertRaises(DomainValidationError):
                        target.write([allowed.id], {'company': second.id},
                            config.context)

        field = WebShop._fields['products']
        decoder = PYSONDecoder(WebShop(remote.id)._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual(set(products), {common, foreign_product})
        with self.assertRaises(DomainValidationError):
            WebShop.write([remote.id], {
                    'products': [('add', [variant.id])],
                    }, config.context)
        # Publish in the shop's company while working in the first one.
        WebShop.write([remote.id], {
                'products': [('add', [foreign_product.id])],
                }, config.context)
        with config.set_context(company=second.id):
            self.assertEqual(list(WebShop(remote.id).products),
                [foreign_product])
            WebShop.write([remote.id], {
                    'products': [('remove', [foreign_product.id])],
                    }, config.context)
        Template.write([shared.id], {
                'shops': [('add', [other.id])],
                }, config.context)
        restrict = {'companies': [('add', [first.id])]}
        with self.assertRaises(DomainValidationError):
            Template.write([shared.id], restrict, config.context)
        Template.write([shared.id], {
                'shops': [('remove', [other.id])],
                }, config.context)
        WebShop.write([remote.id], {
                'products': [('add', [common.id])],
                }, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([shared.id], restrict, config.context)

        # A synchronized shop keeps a disabled link until unpublication.
        with patch.object(Pool(config.database_name).get('web.shop'),
                'to_sync', True):
            WebShop.write([remote.id], {
                    'products': [('remove', [common.id])],
                    }, config.context)
        Template.write([shared.id], restrict, config.context)
        with config.set_context(company=second.id):
            self.assertFalse(WebShop(remote.id).products)
            self.assertEqual(list(WebShop(remote.id).products_removed),
                [common])
            WebShop.write([remote.id], {
                    'products_removed': [('remove', [common.id])],
                    }, config.context)
            self.assertFalse(WebShop(remote.id).products_removed)
        Template.write([shared.id], {
                'shops': [('add', [other.id])],
                'companies': [('add', [second.id])],
                }, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([shared.id], {
                    'companies': [('remove', [second.id])],
                    }, config.context)
        Template.write([shared.id], {
                'shops': [('remove', [other.id])],
                'companies': [('remove', [first.id, second.id])],
                }, config.context)

    def _check_esale(self, config, local, shared, second):
        Company = Model.get('company.company')
        Template = Model.get('product.template')
        both = Template(name='Both', default_uom=shared.default_uom,
            salable=True, esale_available=True)
        both.companies.append(Company(second.id))
        both.save()

        targets = ['related', 'upsell', 'crosssell']
        for target in targets:
            field = f'esale_{target}s'
            model = f'product.template-product.{target}'
            with self.subTest(model=model):
                Template.write([shared.id], {
                        field: [('add', [local.id, both.id])],
                        }, config.context)
                Template.write([local.id], {
                        field: [('add', [shared.id])],
                        }, config.context)
                self.assertEqual(set(getattr(Template(shared.id), field)),
                    {local, both})

                # The relation models have no Proteus read interface.
                with Transaction().start(config.database_name, config.user,
                        context=config.context), check_access():
                    Link = Pool().get(model)
                    links = Link.search([])
                    self.assertEqual(len(links), 3)
                    hidden = [row.id for row in links
                        if row.template.id == local.id
                        or getattr(row, target).id == local.id]
                    self.assertEqual(len(hidden), 2)

                with config.set_context(company=second.id):
                    source = Template(shared.id)
                    self.assertEqual(list(getattr(source, field)), [both])
                    variant, = source.products
                    self.assertEqual(list(getattr(variant, field)), [both])
                    with self.assertRaises(AccessError):
                        Template.write([both.id], {
                                field: [('add', [local.id])],
                                }, config.context)
                    with Transaction().start(config.database_name, config.user,
                            context=config.context), check_access():
                        visible, = Link.search([])
                        self.assertEqual(visible.template.id, shared.id)
                        self.assertEqual(getattr(visible, target).id, both.id)
                        for link_id in hidden:
                            with self.assertRaises(AccessError):
                                Link.read([link_id], ['template', target])

        # Changing assignments hides the recommendations without deleting them.
        for action in ['remove', 'add']:
            Template.write([both.id], {
                    'companies': [(action, [second.id])],
                    }, config.context)
            with config.set_context(company=second.id):
                source = Template(shared.id)
                for target in targets:
                    self.assertEqual(list(getattr(source, f'esale_{target}s')),
                        [both] if action == 'add' else [])
