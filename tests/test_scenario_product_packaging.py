from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    CATALOG_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestProductPackaging(ScenarioTestCase):
    modules = CATALOG_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        KitLine = Model.get('product.kit.line')
        Pack = Model.get('product.pack')
        Package = Model.get('product.package')
        Product = Model.get('product.product')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.save()
        set_user(admin)

        unit, = Uom.find([('name', '=', 'Unit')])

        local = Template(name='Local', default_uom=unit)
        local.save()
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()

        local_pack = Pack(name='Local box', product=local)
        local_pack.save()
        shared_pack = Pack(name='Shared box', product=shared)
        shared_pack.save()
        self.assertEqual({p.id for p in Pack.find([])},
            {local_pack.id, shared_pack.id})

        general = Package(name='General')
        general.save()
        visible = {general.id}
        restricted = set()
        for template in [None, local, shared]:
            for product in [None, local.products[0], shared.products[0]]:
                if template is None and product is None:
                    continue
                package = Package(template=template, product=product,
                    quantity=6, is_default=False)
                package.save()
                if template == local or product == local.products[0]:
                    restricted.add(package.id)
                else:
                    visible.add(package.id)
        self.assertEqual({p.id for p in Package.find([])},
            visible | restricted)

        local_product, = local.products
        shared_product, = shared.products
        component = Template(name='Component', default_uom=unit)
        component.companies.append(Company(second.id))
        component.save()
        multi_product, = component.products
        kits = []
        for name in ['Local kit', 'Both', 'Shared kit']:
            template = Template(name=name, default_uom=unit)
            if name == 'Both':
                template.companies.append(Company(second.id))
            elif name == 'Shared kit':
                template.companies.pop()
            template.save()
            kit, = template.products
            kit.kit = True
            kit.kit_lines.new(product=shared_product, quantity=1, unit=unit)
            kit.save()
            kits.append(kit)
        local_kit, both, shared_kit = kits
        KitLine(parent=both, product=multi_product, quantity=1,
            unit=unit).save()
        line = KitLine(parent=local_kit, product=local_product,
            quantity=2, unit=unit)
        line.save()
        for parent in [both, shared_kit]:
            with self.subTest(parent=parent.id):
                with self.assertRaises(DomainValidationError):
                    KitLine.write([line.id], {'parent': parent.id},
                        config.context)
                with self.assertRaises(DomainValidationError):
                    KitLine(parent=parent, product=local_product,
                        quantity=1, unit=unit).save()
        with self.assertRaises(DomainValidationError):
            KitLine.write([both.kit_lines[0].id],
                {'product': local_product.id}, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([local_kit.template.id],
                {'companies': [('add', [second.id])]}, config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([shared.id],
                {'companies': [('add', [first.id, second.id])]},
                config.context)
        with self.assertRaises(DomainValidationError):
            Template.write([component.id],
                {'companies': [('remove', [second.id])]}, config.context)

        # A user who only sees the first company must still satisfy both.
        editor = User(name='Editor', login='editor', company=first)
        editor.companies.append(Company(first.id))
        editor.save()
        set_user(editor)
        field = KitLine._fields['product']
        for kit, expected in [
                (local_kit, {local_product, shared_product, multi_product}),
                (both, {shared_product, multi_product}),
                (shared_kit, {shared_product})]:
            with self.subTest(kit=kit.id):
                candidate = KitLine(parent=Product(kit.id))
                decoder = PYSONDecoder(candidate._get_eval())
                with config.set_context(decoder.decode(field['context'])):
                    products = Product.find([
                            ('kit', '!=', True),
                            decoder.decode(field['domain']),
                            ])
                    self.assertEqual(set(products), expected)

        set_user(admin)
        reader = User(name='Reader', login='reader', company=second)
        reader.companies.append(Company(second.id))
        reader.save()
        set_user(reader)
        self.assertEqual([p.id for p in Pack.find([])], [shared_pack.id])
        self.assertTrue(Pack(shared_pack.id).product_current_company)
        with self.assertRaises(AccessError):
            Pack.read([local_pack.id], ['name'], config.context)

        self.assertEqual({p.id for p in Package.find([])}, visible)
        for package_id in restricted:
            with self.assertRaises(AccessError):
                Package.read([package_id], ['name'], config.context)

        self.assertEqual({row.parent.id for row in KitLine.find([])},
            {both.id, shared_kit.id})
        self.assertEqual({row.product for row in Product(both.id).kit_lines},
            {shared_product, multi_product})
        with self.assertRaises(AccessError):
            KitLine.read([line.id], ['product'], config.context)
