{
    "name": "Distribution Network",
    "version": "19.0.1.0.4",
    "category": "Sales/Sales",
    "summary": "Manufacturer agreements and authorization letters, plus own dealers with tiers, regions, plans, "
               "consignment and portal access",
    "description": """
Distribution Network
====================

**Upstream: manufacturers.** Distribution and dealer agreements with a validity term, exclusivity and territory.
Manufacturer authorization letters requested for a specific tender or opportunity: requested, received, valid
until. An opportunity that needs a letter it does not have yet shows a warning. Expiring agreements and letters
become activities for the network manager.

**Downstream: dealers.** Dealer tiers (Partner / Silver / Gold), each one a pricelist with a discount. Dealer
regions: opportunities from a dealer's region show the "Region Dealer". Quarterly plans against actual sales from
confirmed orders, a consignment location at the dealer, and portal access so a dealer sees its own orders and invoices.
""",
    "author": "KD4 Solutions",
    "depends": ["crm", "sale_management", "sale_stock", "stock", "portal"],
    "data": [
        "security/security.xml",
        "security/ir.model.access.csv",
        "data/ir_cron.xml",
        "data/pricelist_feature.xml",
        "views/manufacturer_views.xml",
        "views/dealer_views.xml",
        "views/crm_lead_views.xml",
        "wizard/letter_request_views.xml",
        "views/menus.xml",
    ],
    "license": "LGPL-3",
    "installable": True,
    "application": True,
}
