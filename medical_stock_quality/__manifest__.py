{
    "name": "Medical Stock Quality",
    "version": "19.0.1.1.3",
    "category": "Inventory/Inventory",
    "summary": "Lot expiry, residual shelf life, storage zones, temperature logs, product documents and recalls "
               "for medical distributors",
    "description": """
Medical Stock Quality
=====================

Quality control for distributors of medical devices, protective equipment and disinfectants (Community edition,
built on product_expiry).

* Medical product attributes: kind, risk class, sterility, manufacturer and storage range (temperature, humidity,
  light, flammable); cold-chain products are flagged automatically.
* Lot expiry with residual shelf life in days and percent; minimum residual shelf life enforced on sale and delivery.
* Storage zones (general, cold room, flammable, quarantine) with temperature ranges; incompatible moves are blocked.
* Temperature logs per zone with out-of-range alerts and tasks for the quality officer.
* Product documents (declarations, certificates, test reports) with expiry tracking and renewal reminders.
* Lot recalls traced to customers, with remaining stock moved to quarantine.
* A Quality menu with expiry-bucket reports, and company settings for the quality officer and default shelf life.
""",
    "author": "KD4 Solutions",
    "depends": ["stock", "product_expiry", "sale_stock", "purchase_stock", "mail"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/ir_sequence.xml",
        "data/ir_cron.xml",
        "views/product_views.xml",
        "views/product_document_views.xml",
        "views/stock_lot_views.xml",
        "views/stock_location_views.xml",
        "views/stock_quant_views.xml",
        "views/temperature_log_views.xml",
        "views/recall_views.xml",
        "views/sale_order_views.xml",
        "views/res_config_settings_views.xml",
        "views/menus.xml",
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": True,
}
