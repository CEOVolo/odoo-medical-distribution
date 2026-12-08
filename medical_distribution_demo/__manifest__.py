{
    "name": "Medical Distribution - Demo Data",
    "version": "19.0.1.0.0",
    "category": "Hidden",
    "summary": "Demo data for a fictional medical distributor: catalog, lots, storage zones, "
               "temperature logs, a lot recall, dealers and tender opportunities",
    "description": """
Demo data for a fictional medical distributor, Larkspur Medical Supply Ltd.

Installing the module adds only the home page action of the demo user. Load the
data once on a fresh database
(created with ``odoo db init <name> --country GB``) from ``odoo shell``::

    env["medical.demo.seed"].run()
    env.cr.commit()

All dates are relative to the day of the run. Every company, person and product
is invented. If the Deal Calculator (``deal_calc_owl``) is installed, the tenders
are priced with calculator variants and the won tender goes all the way to a
delivered sales order.
""",
    "author": "KD4 Solutions",
    "license": "LGPL-3",
    "depends": ["medical_stock_quality", "distribution_network", "sale_crm", "mrp"],
    "data": ["data/demo_actions.xml"],
    "installable": True,
    "application": False,
}
