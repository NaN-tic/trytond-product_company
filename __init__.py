from trytond.pool import Pool

from . import (
    analytic_account, asset, commission, configuration, contract, cost_plan,
    invoice, ir, kit, price_list, product, production, project, purchase,
    quality, routing, sale, shop, stock, subscription, user)


def register():
    Pool.register(
        configuration.Configuration,
        configuration.ProductConfigurationCompany,
        ir.Rule,
        product.TemplateCompany,
        product.Template,
        product.ProductListPrice,
        product.ProductCostPrice,
        product.ProductCostPriceMethod,
        user.User,
        module="product_company", type_="model")
    Pool.register(
        asset.Asset,
        module="product_company", type_="model", depends=['account_asset'])
    Pool.register(
        invoice.InvoiceLine,
        module="product_company", type_="model", depends=['account_invoice'])
    Pool.register(
        analytic_account.Rule,
        analytic_account.Template,
        module="product_company", type_="model",
        depends=['account_product', 'analytic_account'])
    Pool.register(
        product.TemplateAccount,
        module="product_company", type_="model",
        depends=['account_product_accounting'])
    Pool.register(
        asset.TemplateAccount,
        module="product_company", type_="model",
        depends=['account_product_accounting', 'account_asset'])
    Pool.register(
        commission.PlanCompany,
        commission.Plan,
        commission.PlanLine,
        commission.Agent,
        commission.Commission,
        commission.Template,
        module="product_company", type_="model", depends=['commission'])
    Pool.register(
        contract.Service,
        contract.ContractLine,
        module="product_company", type_="model", depends=['contract'])
    Pool.register(
        product.ProductProductAttribute,
        module="product_company", type_="model",
        depends=['product_attribute_strict'])
    Pool.register(
        product.ESaleTemplate,
        module="product_company", type_="model", depends=['product_esale'])
    Pool.register(
        product.ProductCompanyFields,
        module="product_company", type_="model",
        depends=['product_fields_company'])
    Pool.register(
        kit.Template,
        kit.ProductKitLine,
        module="product_company", type_="model", depends=['product_kit'])
    Pool.register(
        product.ProductPack,
        module="product_company", type_="model", depends=['product_pack'])
    Pool.register(
        price_list.PriceList,
        price_list.PriceListLine,
        module="product_company", type_="model",
        depends=['product_price_list'])
    Pool.register(
        price_list.PriceListCache,
        price_list.Template,
        module="product_company", type_="model",
        depends=['product_price_list_cache'])
    Pool.register(
        shop.Template,
        shop.TemplateSaleShop,
        shop.SaleShop,
        module="product_company", type_="model", depends=['product_shop'])
    Pool.register(
        product.ProductSpecialPrice,
        module="product_company", type_="model",
        depends=['product_special_price'])
    Pool.register(
        product.ProductPosition,
        module="product_company", type_="model",
        depends=['product_warehouse_position'])
    Pool.register(
        production.BOMCompany,
        production.Template,
        production.BOM,
        production.BOMInput,
        production.BOMOutput,
        production.Production,
        production.ProductBOM,
        production.ProductionLeadTime,
        module="product_company", type_="model", depends=['production'])
    Pool.register(
        routing.RoutingCompany,
        routing.Routing,
        routing.BOM,
        routing.RoutingBOM,
        routing.Production,
        module="product_company", type_="model",
        depends=['production_routing'])
    Pool.register(
        routing.Outsourcing,
        routing.Template,
        routing.ProductSupplier,
        module="product_company", type_="model",
        depends=['production_outsourcing'])
    Pool.register(
        cost_plan.PlanCompany,
        cost_plan.Plan,
        cost_plan.PlanBOM,
        cost_plan.PlanProductLine,
        cost_plan.PlanCost,
        cost_plan.Template,
        cost_plan.BOM,
        module="product_company", type_="model", depends=['product_cost_plan'])
    Pool.register(
        cost_plan.PlanOperationLine,
        module="product_company", type_="model",
        depends=['product_cost_plan', 'production_plan'])
    Pool.register(
        project.Work,
        project.Template,
        module="product_company", type_="model", depends=['project_revenue'])
    Pool.register(
        project.WorkExpense,
        project.Expense,
        module="product_company", type_="model",
        depends=['project_invoice_expenses'])
    Pool.register(
        purchase.Purchase,
        purchase.PurchaseLine,
        module="product_company", type_="model", depends=['purchase'])
    Pool.register(
        purchase.AmendmentLine,
        module="product_company", type_="model",
        depends=['purchase_amendment'])
    Pool.register(
        purchase.BlanketAgreement,
        purchase.BlanketAgreementLine,
        module="product_company", type_="model",
        depends=['purchase_blanket_agreement'])
    Pool.register(
        purchase.PurchaseRequest,
        module="product_company", type_="model", depends=['purchase_request'])
    Pool.register(
        purchase.Requisition,
        purchase.RequisitionLine,
        module="product_company", type_="model",
        depends=['purchase_requisition'])
    Pool.register(
        purchase.IntercompanyPurchase,
        module="product_company", type_="model",
        depends=['intercompany_create_sales_from_purchase'])
    Pool.register(
        quality.Control,
        quality.Template,
        module="product_company", type_="model", depends=['quality'])
    Pool.register(
        sale.Sale,
        sale.SaleLine,
        sale.SaleTemplate,
        module="product_company", type_="model", depends=['sale'])
    Pool.register(
        sale.AmendmentLine,
        module="product_company", type_="model", depends=['sale_amendment'])
    Pool.register(
        sale.BlanketAgreement,
        sale.BlanketAgreementLine,
        module="product_company", type_="model",
        depends=['sale_blanket_agreement'])
    Pool.register(
        sale.Extra,
        sale.ExtraLine,
        module="product_company", type_="model", depends=['sale_extra'])
    Pool.register(
        sale.Forecast,
        sale.ForecastSaleHistory,
        sale.ForecastDistribution,
        sale.ForecastEventResult,
        sale.ForecastCalendar,
        sale.ForecastCalculation,
        sale.ForecastSelectedProduct,
        sale.ForecastCalculationProduct,
        sale.ForecastProductIncrease,
        sale.ForecastCalculationCategoryIncrease,
        sale.ForecastCalculationProductIncrease,
        sale.ForecastComparison,
        sale.ForecastComparisonProduct,
        sale.ForecastComparisonLine,
        sale.ForecastTemplate,
        sale.ForecastProduct,
        sale.ForecastManualLine,
        sale.ForecastLine,
        sale.ForecastDailyLine,
        sale.ForecastMonthlyLine,
        module="product_company", type_="model", depends=['sale_forecast'])
    Pool.register(
        sale.NxmPromotion,
        sale.PromotionNxmLine,
        module="product_company", type_="model",
        depends=['sale_nxm_promotion'])
    Pool.register(
        sale.SaleOpportunity,
        sale.SaleOpportunityLine,
        module="product_company", type_="model", depends=['sale_opportunity'])
    Pool.register(
        product.ProductGrossPrice,
        sale.POSSale,
        sale.POSSaleLine,
        module="product_company", type_="model", depends=['sale_point'])
    Pool.register(
        sale.Promotion,
        sale.PromotionProduct,
        module="product_company", type_="model", depends=['sale_promotion'])
    Pool.register(
        product.ProductRentalPrice,
        sale.Rental,
        sale.RentalLine,
        module="product_company", type_="model", depends=['sale_rental'])
    Pool.register(
        stock.CostPriceRevision,
        stock.Inventory,
        stock.InventoryLine,
        stock.InventoryCountSearch,
        stock.Move,
        module="product_company", type_="model", depends=['stock'])
    Pool.register(
        stock.InventoryCount,
        module="product_company", type_="wizard", depends=['stock'])
    Pool.register(
        stock.ExternalReception,
        stock.ExternalReceptionLine,
        module="product_company", type_="model",
        depends=['stock_external_reception'])
    Pool.register(
        stock.ExternalReceptionLineLot,
        module="product_company", type_="model",
        depends=['stock_external_reception_lot'])
    Pool.register(
        stock.Forecast,
        stock.ForecastLine,
        module="product_company", type_="model", depends=['stock_forecast'])
    Pool.register(
        stock.Lot,
        stock.LotTrace,
        stock.InventoryLineLot,
        stock.MoveLot,
        module="product_company", type_="model", depends=['stock_lot'])
    Pool.register(
        stock.Plan,
        stock.PlanLine,
        module="product_company", type_="model", depends=['stock_plan'])
    Pool.register(
        stock.ProductLocation,
        module="product_company", type_="model",
        depends=['stock_product_location'])
    Pool.register(
        stock.ProductLocationPlace,
        module="product_company", type_="model",
        depends=['stock_product_location_place'])
    Pool.register(
        stock.OrderPoint,
        module="product_company", type_="model", depends=['stock_supply'])
    Pool.register(
        subscription.Service,
        module="product_company", type_="model", depends=['sale_subscription'])
    Pool.register(
        shop.WebTemplate,
        shop.Product,
        shop.WebShop,
        shop.WebShopProduct,
        module="product_company", type_="model", depends=['web_shop'])
