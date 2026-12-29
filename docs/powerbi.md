# RetailIQ Power BI Integration Guide

RetailIQ works fully standalone in the browser even when Power BI is not connected. For executive BI reporting, RetailIQ exposes clean star-schema tables and PostgreSQL analytical views.

## Recommended Connection Steps
1. Open **Power BI Desktop** -> **Get Data** -> **PostgreSQL database**.
2. Enter your RetailIQ PostgreSQL host and database (`retailiq`).
3. Import these analytical tables/views:
   - `dim_date` (mark as **Date Table** on `full_date`)
   - `dim_store`
   - `dim_product`
   - `dim_customer`
   - `fact_sales`
   - `fact_inventory_movements`
   - `fact_returns`
   - `vw_pbi_production_sales_daily` *(Production-locked executive view)*
   - `vw_pbi_inventory_snapshot`
4. Configure Star-Schema Relationships (all Single-direction 1:* from Dim -> Fact):
   - `dim_date[date_key]` -> `fact_sales[date_key]`, `fact_inventory_movements[date_key]`, `fact_returns[date_key]`
   - `dim_store[store_key]` -> `fact_sales[store_key]`, `dim_product[store_key]`, `dim_customer[store_key]`
   - `dim_product[product_key]` -> `fact_sales[product_key]`, `fact_inventory_movements[product_key]`, `fact_returns[product_key]`
   - `dim_customer[customer_key]` -> `fact_sales[customer_key]`
5. Load the DAX measures from [`powerbi/documentation/dax_measures.dax`](../powerbi/documentation/dax_measures.dax).

## Suggested 5 Report Pages
1. **Executive Sales**: KPI cards (Net Revenue, Orders, AOV, Gross Margin, Cost Coverage %), YoY/MoM trends, store slicer.
2. **Inventory Performance**: On-hand vs reorder point, low-stock SKU table, inventory value at cost vs retail.
3. **Product Analysis**: Top SKUs, category drill-through, gross margin scatter plot.
4. **Customer Analysis**: Active vs repeat customers, region & segment slicers.
5. **Profitability**: Known COGS, cost-covered revenue, gross profit (never computed from revenue alone).

## Refresh Modes & Licensing Limitations
- **Import Mode**: Fast DAX performance; Power BI Pro allows up to 8 scheduled refreshes/day (Premium/Fabric up to 48/day). Requires On-Premises Data Gateway if PostgreSQL is private.
- **DirectQuery**: Near-real-time queries directly against PostgreSQL views; slower visual rendering and limited DAX functions.
- Always filter `data_environment = 'production'` (or bind to `vw_pbi_production_sales_daily`) so demo/sandbox data never enters executive reports.
