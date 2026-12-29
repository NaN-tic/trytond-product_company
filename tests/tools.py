"""Shared installations for isolated Proteus scenarios.

activate_modules caches a database per module set and setup callback list.
Keep compatible scenarios on the same set so each restores a clean database
without repeating installation.
"""
import multiprocessing
import os
import sys
import threading
import unittest
from collections import defaultdict
from concurrent.futures import ProcessPoolExecutor
from tempfile import TemporaryDirectory
from unittest.mock import patch

from trytond.config import config
from trytond.tests import test_tryton
from trytond.tests.test_tryton import drop_db

# These scenarios insert existing records before activating product_company.
# Routing must work without the fields added by production_outsourcing.
UPGRADE_BOM_MODULES = ('product_cost_plan', 'production_routing')
UPGRADE_PRICE_MODULES = ('commission', 'product_price_list_cache')

# Keep account_product out until the analytic rule test activates it.
CATALOG_MODULES = (
    'analytic_account', 'product_company', 'product_kit', 'product_pack',
    'product_package', 'product_price_list_cache', 'product_raw_variant')

STOCK_MODULES = (
    'product_company', 'product_cost_history', 'product_warehouse_position',
    'quality', 'stock_external_reception_lot', 'stock_product_location',
    'stock_product_location_place')

# Exercise cost plans without production_plan and BOMs without routing.
BOM_MODULES = ('product_company', 'product_cost_plan')

# stock_lot alone must not add the optional lot field to reception lines.
PLANNING_MODULES = (
    'product_company', 'product_cost_plan', 'production_plan',
    'stock_external_reception', 'stock_lot')

# production_plan would require a work center on outsourced production.
SUPPLY_MODULES = (
    'product_company', 'production_outsourcing', 'purchase_blanket_agreement',
    'purchase_requisition', 'stock_supply_production')

# Inventory counting without stock_lot and sales without a mandatory shop.
TRADE_MODULES = (
    'intercompany_create_sales_from_purchase', 'product_company', 'production',
    'purchase_amendment', 'sale_amendment', 'stock_forecast', 'stock_plan')

SALE_MODULES = (
    'product_company', 'sale_blanket_agreement', 'sale_extra', 'sale_forecast',
    'sale_nxm_promotion', 'sale_opportunity', 'sale_point', 'sale_rental')

# account_product_accounting makes the accounting category mandatory by
# default. Keep its configuration local to the accounting scenario.
ACCOUNTING_MODULES = (
    'account_asset', 'account_product_accounting', 'product_company')

SERVICE_MODULES = (
    'commission', 'contract', 'product_company', 'project_invoice_expenses',
    'purchase', 'sale_subscription')

# product_esale enables unique variants and product_special_price needs a shop.
SHOP_MODULES = (
    'product_attribute_strict', 'product_company', 'product_esale',
    'product_fields_company', 'product_image', 'product_shop',
    'product_special_price', 'web_shop')

# Exercise party rules separately from the product-only visibility checks.
PARTY_MODULES = (
    'carrier', 'party_company', 'product_company', 'purchase',
    'sale_product_customer')


class ScenarioTestCase(unittest.TestCase):
    """Keep normal unittest discovery for individual scenarios."""

    def setUp(self):
        drop_db()
        super().setUp()

    def tearDown(self):
        drop_db()
        super().tearDown()

    def __init_subclass__(cls):
        super().__init_subclass__()
        # Discovery can start inside tests/, bypassing the package hook.
        sys.modules[cls.__module__].load_tests = _load_tests


def _load_tests(loader, tests, pattern):
    if (pattern not in {'test*.py', 'test_*.py'}
            or test_tryton.DB_NAME != ':memory:'
            or not sys.platform.startswith('linux')):
        return tests
    cases = [case for group in tests for case in group]
    if not cases or not all(isinstance(c, ScenarioTestCase) for c in cases):
        return tests
    batch = getattr(loader, '_product_company_suite', None)
    if batch is None or cases[0] in batch:
        batch = loader._product_company_suite = _ScenarioSuite(loader, cases)
        return batch
    batch.addTests(cases)
    return loader.suiteClass()


def _run_group(cases, failfast):
    # Each worker owns a different cache key and an isolated filestore.
    outcomes = {}
    with TemporaryDirectory(prefix='product-company-') as path, patch.object(
            test_tryton, 'DB_CACHE', test_tryton.DB_CACHE or path):
        config.set('database', 'path', path)
        for case in cases:
            result = unittest.TestResult()
            result.failfast = failfast
            unittest.TestSuite([case]).run(result)
            events = []
            for kind, entries in [
                    ('error', result.errors), ('failure', result.failures),
                    ('skip', result.skipped),
                    ('expected', result.expectedFailures)]:
                events.extend((kind, f'{test}: {detail}')
                    for test, detail in entries)
            if result.unexpectedSuccesses:
                events.append(('unexpected', ''))
            outcomes[case.id()] = events
            if result.shouldStop:
                break
    return outcomes


class _ScenarioSuite(unittest.TestSuite):
    """Run independent installations concurrently, in-memory SQLite only."""

    def __init__(self, loader, cases):
        super().__init__(cases)
        self.loader = loader

    def run(self, result, debug=False):
        if getattr(self.loader, '_product_company_suite', None) is self:
            del self.loader._product_company_suite
        groups = defaultdict(list)
        for case in self:
            groups[case.modules].append(case)
        workers = min(len(groups), len(os.sched_getaffinity(0)))
        if (debug or workers < 2 or threading.active_count() != 1
                or multiprocessing.current_process().daemon
                or sys.gettrace() is not None):
            return super().run(result, debug)

        context = multiprocessing.get_context('fork')
        with ProcessPoolExecutor(workers, mp_context=context) as executor:
            jobs = {
                modules: executor.submit(_run_group, cases, result.failfast)
                for modules, cases in groups.items()}
            for case in self:
                if result.shouldStop:
                    break
                result.startTest(case)
                try:
                    outcomes = jobs[case.modules].result()
                    self._report(result, case, outcomes[case.id()])
                except Exception:
                    result.addError(case, sys.exc_info())
                finally:
                    result.stopTest(case)
        return result

    @staticmethod
    def _report(result, case, events):
        if not events:
            result.addSuccess(case)
        for kind, detail in events:
            if kind == 'skip':
                result.addSkip(case, detail)
            elif kind == 'unexpected':
                result.addUnexpectedSuccess(case)
            elif kind == 'error':
                error = (RuntimeError, RuntimeError(detail), None)
                result.addError(case, error)
            else:
                error = (AssertionError, AssertionError(detail), None)
                if kind == 'expected':
                    result.addExpectedFailure(case, error)
                else:
                    result.addFailure(case, error)
