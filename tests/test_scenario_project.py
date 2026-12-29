from decimal import Decimal

from proteus import Model
from proteus.pyson import PYSONDecoder
from trytond.model.exceptions import AccessError
from trytond.model.modelstorage import DomainValidationError
from trytond.modules.company.tests.tools import create_company
from trytond.modules.product_company.tests.tools import (
    SERVICE_MODULES, ScenarioTestCase)
from trytond.tests.tools import activate_modules, set_user


class TestProject(ScenarioTestCase):
    modules = SERVICE_MODULES

    def test(self):
        config = activate_modules(self.modules, create_company, create_company)
        Company = Model.get('company.company')
        Expense = Model.get('project.expense')
        Party = Model.get('party.party')
        Product = Model.get('product.product')
        Purchase = Model.get('purchase.purchase')
        Template = Model.get('product.template')
        Uom = Model.get('product.uom')
        User = Model.get('res.user')
        Work = Model.get('project.work')

        first, second = Company.find([], order=[('id', 'ASC')])
        admin = User(config.user)
        admin.companies.append(Company(second.id))
        admin.company = first
        admin.company_filter = 'all'
        admin.save()
        set_user(admin)

        unit, = Uom.find([('name', '=', 'Unit')])
        local = Template(name='Local', default_uom=unit)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared', default_uom=unit)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other', default_uom=unit, purchasable=True)
            other.save()
            other_product, = other.products

        self.assertEqual(config.context['company'], first.id)
        project = Work(name='Project', type='project', company=second)
        expense = project.expenses.new(quantity=1)
        self.assertEqual(expense.company.id, second.id)
        field = Expense._fields['product']
        decoder = PYSONDecoder(expense._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {shared_product.id, other_product.id})

        # Send the unit explicitly to avoid the upstream product.uom lookup.
        project.expenses.remove(expense)
        project.save()
        values = {
            'work': project.id, 'product': local_product.id,
            'quantity': 1, 'uom': unit.id,
            }
        with self.assertRaises(DomainValidationError):
            Expense.create([values], config.context)
        values['product'] = other_product.id
        expense_id, = Expense.create([values], config.context)
        with self.assertRaises(DomainValidationError):
            Expense.write([expense_id], {'product': local_product.id},
                config.context)
        with self.assertRaises(DomainValidationError):
            Work.write([project.id], {'company': first.id}, config.context)
        task = Work(name='Task', company=first)
        task.save()
        with self.assertRaises(DomainValidationError):
            Expense.write([expense_id], {'work': task.id}, config.context)

        with config.set_context(company=second.id):
            other.companies.append(Company(first.id))
            other.save()
        remove_second = {'companies': [('remove', [second.id])]}
        with self.assertRaises(AccessError):
            Template.write([other.id], remove_second, config.context)
        Expense.write([expense_id], {'product': shared_product.id},
            config.context)
        Work.write([project.id], {'company': first.id}, config.context)
        self.assertEqual(Expense(expense_id).company.id, first.id)
        Template.write([other.id], remove_second, config.context)

        supplier = Party(name='Supplier')
        supplier.save()
        purchase = Purchase(company=first, party=supplier)
        purchase.lines.new(product=other_product, quantity=2, work=task,
            unit_price=Decimal('10'))
        purchase.save()
        task.click('sync_expenses')
        synced, = task.expenses
        self.assertEqual(synced.company.id, first.id)
        self.assertEqual(synced.product.id, other_product.id)
        self.assertEqual(synced.quantity, 2)

        # The shared goods above must be excluded from the work selector.
        local = Template(name='Local service', type='service',
            default_uom=unit)
        local.save()
        local_product, = local.products
        shared = Template(name='Shared service', type='service',
            default_uom=unit)
        shared.companies.pop()
        shared.save()
        shared_product, = shared.products
        with config.set_context(company=second.id):
            other = Template(name='Other service', type='service',
                default_uom=unit)
            other.save()
            other_product, = other.products

        self.assertEqual(config.context['company'], first.id)
        project = Work(name='Service project', type='project', company=second)
        field = Work._fields['product']
        decoder = PYSONDecoder(project._get_eval())
        with config.set_context(decoder.decode(field['context'])):
            products = Product.find(decoder.decode(field['domain']))
            self.assertEqual({p.id for p in products},
                {shared_product.id, other_product.id})

        project.product = local_product
        with self.assertRaises(DomainValidationError):
            project.save()
        project.product = other_product
        project.save()
        with self.assertRaises(DomainValidationError):
            Work.write([project.id], {'company': first.id}, config.context)
        project.product = shared_product
        project.save()

        task = project.children.new(name='Task')
        self.assertEqual(task.company.id, second.id)
        task.product = other_product
        project.save()
        task, = project.children
        with self.assertRaises(DomainValidationError):
            Work.write([task.id], {'product': local_product.id},
                config.context)

        with config.set_context(company=second.id):
            other.companies.append(Company(first.id))
            other.save()
        remove_second = {'companies': [('remove', [second.id])]}
        with self.assertRaises(AccessError):
            Template.write([other.id], remove_second, config.context)
        Work.write([task.id], {'product': None}, config.context)
        Template.write([other.id], remove_second, config.context)
        self.assertEqual([c.id for c in Template(other.id).companies],
            [first.id])
        self.assertIsNone(Work(task.id).product)
