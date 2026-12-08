"""Demo data for a fictional medical distributor, Larkspur Medical Supply Ltd.

Run it once on a fresh database, from ``odoo shell``::

    env["medical.demo.seed"].run()
    env.cr.commit()

The builder goes step by step: company and people, warehouse zones, catalog,
product documents, lots and stock, cold room logs, the dealer network, CRM
tenders, calculator variants (when the Deal Calculator is installed), orders
and deliveries, and finally a lot recall traced to the customers who received
the lot. Dates are relative to the day of the run, and a fixed random seed
keeps the numbers the same on every rebuild.
"""
import base64
import logging
import random
import secrets
import time
from datetime import datetime, timedelta

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import file_open

_logger = logging.getLogger(__name__)

TZ = "Europe/London"
VAT = 1.2  # the calculator keeps costs incl. VAT; standard UK rate
EMAIL_DOMAIN = "larkspur-medical.example"

CONTEXT = {
    "mail_create_nolog": True,
    "mail_create_nosubscribe": True,
    "mail_notrack": True,
    "mail_auto_subscribe_no_notify": True,
    "mail_activity_quick_update": True,
    "tracking_disable": True,
    "no_reset_password": True,
    "tz": TZ,
}

COMPANY = {
    "name": "Larkspur Medical Supply Ltd",
    "street": "Unit 7, Larkspur Business Park",
    "city": "Leeds",
}

STAFF = [
    # key, name, login, job title, groups (base.group_user is added)
    ("sales_manager", "Olivia Bennett", "olivia.bennett", "Head of Sales", [
        "sales_team.group_sale_manager", "stock.group_stock_user", "mrp.group_mrp_user",
        "purchase.group_purchase_user", "distribution_network.group_dn_manager",
    ]),
    ("salesperson", "Daniel Hughes", "daniel.hughes", "Tender Specialist", [
        "sales_team.group_sale_salesman", "stock.group_stock_user", "distribution_network.group_dn_user",
    ]),
    ("quality", "Priya Shah", "priya.shah", "Quality and Regulatory Officer", [
        "medical_stock_quality.group_med_quality", "stock.group_stock_manager",
        "sales_team.group_sale_salesman", "purchase.group_purchase_user",
    ]),
    ("warehouse", "Tom Fletcher", "tom.fletcher", "Warehouse Lead", [
        "stock.group_stock_manager", "mrp.group_mrp_user",
    ]),
]
DEMO_USER = ("Alex Morgan", "Operations Manager")
DEMO_GROUPS = [
    "sales_team.group_sale_manager", "stock.group_stock_manager", "mrp.group_mrp_user",
    "purchase.group_purchase_manager", "account.group_account_invoice",
    "medical_stock_quality.group_med_quality", "distribution_network.group_dn_manager",
]

# GB regions as named in Odoo's base data (created when missing)
REGIONS = {
    "west_yorkshire": "West Yorkshire", "north_yorkshire": "North Yorkshire",
    "south_yorkshire": "South Yorkshire", "lancashire": "Lancashire", "cheshire": "Cheshire",
    "london": "London", "kent": "Kent", "surrey": "Surrey",
    "lanarkshire": "Lanarkshire", "midlothian": "Midlothian", "fife": "Fife",
}

MANUFACTURERS = [
    # key, name, country code, city, lot prefix, lead time in days
    ("zentavo", "Zentavo Surgical GmbH", "DE", "Tuttlingen", "ZS", 21),
    ("merrow", "Merrowfield Wound Care Oy", "FI", "Tampere", "MW", 14),
    ("quillon", "Quillon Diagnostics Ltd", "IE", "Galway", "QD", 10),
    ("ambrette", "Ambrette Gloves Sdn Bhd", "MY", "Ipoh", "AG", 45),
    ("pellucid", "Pellucid Hygiene BV", "NL", "Eindhoven", "PH", 7),
    ("lumentra", "Lumentra Devices Ltd", "GB", "Cambridge", "LD", 10),
]

CUSTOMERS = [
    # key, name, city, region
    ("westbrook", "Westbrook General Hospital", "Bradford", "west_yorkshire"),
    ("aldric", "St Aldric's Hospital", "York", "north_yorkshire"),
    ("harrowgate", "Harrowgate Surgical Centre", "Harrogate", "north_yorkshire"),
    ("riverside", "Riverside Community Clinic", "Preston", "lancashire"),
    ("meadowview", "Meadowview Care Home", "Chester", "cheshire"),
    ("kingsbridge", "Kingsbridge Dental Practice", "London", "london"),
]

CATEGORIES = {
    "instruments": "Surgical Instruments",
    "wound": "Wound Care",
    "ppe": "Protective Equipment",
    "ivd": "Diagnostics",
    "disinfection": "Disinfection",
    "equipment": "Monitoring Equipment",
    "kits": "Kits",
}


def _product(code, name, categ, maker, kind, risk=False, sterile=False, storage=(0.0, 0.0), humidity=0.0,
             light=False, flammable=False, shelf=0, cost=0.0, price=0.0):
    return {
        "code": code, "name": name, "categ": categ, "maker": maker, "kind": kind, "risk": risk,
        "sterile": sterile, "storage": storage, "humidity": humidity, "light": light,
        "flammable": flammable, "shelf": shelf, "cost": cost, "price": price,
    }


PRODUCTS = [
    _product("INS-SC170", "Mayo Scissors, curved, 170 mm", "instruments", "zentavo", "device", "i",
             cost=14.20, price=24.90),
    _product("INS-NH160", "Mayo-Hegar Needle Holder, 160 mm", "instruments", "zentavo", "device", "i",
             cost=16.80, price=29.50),
    _product("INS-AF120", "Adson Tissue Forceps 1x2, 120 mm", "instruments", "zentavo", "device", "i",
             cost=9.40, price=16.90),
    _product("WND-PGA30", "PGA Absorbable Suture 3-0, 75 cm, box of 12", "wound", "merrow", "device", "iib",
             sterile=True, storage=(0.0, 25.0), shelf=1825, cost=38.00, price=64.00),
    _product("WND-GZ100", "Sterile Gauze Swabs 10 x 10 cm, pack of 100", "wound", "merrow", "device", "is",
             sterile=True, storage=(0.0, 25.0), shelf=1825, cost=6.10, price=11.50),
    _product("WND-HC10", "Hydrocolloid Dressing 10 x 10 cm, box of 10", "wound", "merrow", "device", "iib",
             sterile=True, storage=(0.0, 25.0), shelf=1095, cost=21.00, price=36.00),
    _product("PPE-NGM", "Nitrile Examination Gloves, size M, box of 100", "ppe", "ambrette", "ppe",
             storage=(0.0, 30.0), light=True, shelf=1825, cost=4.20, price=7.90),
    _product("PPE-FFP2", "FFP2 Respirator, box of 20", "ppe", "ambrette", "ppe",
             storage=(0.0, 30.0), humidity=80.0, shelf=1095, cost=9.80, price=17.50),
    _product("PPE-MSK", "Type IIR Surgical Mask, box of 50", "ppe", "ambrette", "device", "i",
             storage=(0.0, 30.0), humidity=80.0, shelf=1825, cost=3.60, price=6.90),
    _product("IVD-STA25", "Rapid Strep A Antigen Test, kit of 25", "ivd", "quillon", "ivd", "ivd_other",
             storage=(2.0, 30.0), shelf=540, cost=42.00, price=69.00),
    _product("IVD-GLU50", "Blood Glucose Test Strips, box of 50", "ivd", "quillon", "ivd", "ivd_self",
             storage=(4.0, 30.0), light=True, shelf=540, cost=7.50, price=13.90),
    _product("IVD-A1C", "HbA1c Reagent Kit, 100 tests", "ivd", "quillon", "ivd", "ivd_other",
             storage=(2.0, 8.0), light=True, shelf=365, cost=185.00, price=289.00),
    _product("IVD-ABD", "Blood Grouping Reagents Anti-A/B/D, 3 x 10 ml", "ivd", "quillon", "ivd", "ivd_a",
             storage=(2.0, 8.0), light=True, shelf=540, cost=64.00, price=98.00),
    _product("DIS-HR500", "Alcohol Hand Rub 70%, 500 ml", "disinfection", "pellucid", "disinfectant",
             storage=(0.0, 25.0), flammable=True, shelf=1095, cost=2.90, price=5.40),
    _product("DIS-WP200", "Surface Disinfectant Wipes, tub of 200", "disinfection", "pellucid", "disinfectant",
             storage=(0.0, 25.0), flammable=True, shelf=730, cost=5.60, price=9.90),
    _product("EQP-IRT", "Non-contact Infrared Thermometer", "equipment", "lumentra", "device", "iia",
             cost=19.00, price=34.00),
    _product("EQP-OXI", "Fingertip Pulse Oximeter", "equipment", "lumentra", "device", "iia",
             cost=24.00, price=42.00),
]

KITS = [
    # code, name, calculator kit type, components
    ("KIT-MSS", "Minor Surgery Instrument Set", "standard",
     [("INS-SC170", 1), ("INS-NH160", 1), ("INS-AF120", 2), ("WND-GZ100", 1), ("WND-PGA30", 1)]),
    ("KIT-WCP", "Wound Care Pack", "standard",
     [("WND-HC10", 2), ("WND-GZ100", 1), ("PPE-NGM", 1), ("DIS-HR500", 1)]),
    ("KIT-POC", "Point-of-Care Diagnostics Set", "premium",
     [("IVD-A1C", 1), ("IVD-STA25", 2), ("EQP-IRT", 1), ("EQP-OXI", 1)]),
]

SERVICES = [
    # code, name, cost, price
    ("SRV-DLV", "Delivery and Installation", 45.0, 90.0),
    ("SRV-TRN", "Staff Training Session (2 hours)", 120.0, 240.0),
    ("SRV-WTY", "Extended Warranty, 24 months", 15.0, 35.0),
]

# lots per product: (tag, days until expiry or None, quantity[, zone key])
LOTS = {
    "INS-SC170": [("a", None, 60)],
    "INS-NH160": [("a", None, 55)],
    "INS-AF120": [("a", None, 120)],
    "WND-PGA30": [("a", 1210, 90), ("b", 1690, 60)],
    "WND-GZ100": [("recall", 420, 300), ("b", 1610, 500)],
    "WND-HC10": [("a", 33, 120), ("b", 980, 260)],
    "PPE-NGM": [("a", 540, 1500), ("b", 1590, 1800)],
    "PPE-FFP2": [("a", 760, 1400), ("b", 1010, 1200)],
    "PPE-MSK": [("a", 980, 1200), ("b", 1700, 1000)],
    "IVD-STA25": [("expired", -4, 12, "quarantine"), ("b", 250, 70)],
    "IVD-GLU50": [("a", 41, 30), ("b", 470, 160)],
    "IVD-A1C": [("a", 95, 14), ("b", 300, 20)],
    "IVD-ABD": [("a", 20, 6), ("b", 400, 12)],
    "DIS-HR500": [("a", 610, 1400), ("b", 960, 1200)],
    "DIS-WP200": [("a", 380, 1300), ("b", 690, 900)],
    "EQP-IRT": [("a", None, 45)],
    "EQP-OXI": [("a", None, 38)],
}

ZONES = [
    # zone type, name, t° from, t° to
    ("cold", "Cold Room 1", 2.0, 8.0),
    ("flammable", "Flammables Store", 15.0, 25.0),
    ("quarantine", "Quarantine", 0.0, 0.0),
]

# certificate of conformity expiry, days from today (others are valid for a year or more)
CERT_EXPIRY = {"WND-HC10": 18, "IVD-GLU50": 26, "PPE-FFP2": -6}

AGREEMENTS = [
    # manufacturer, number, type, exclusive, territory, regions, start, end (days from today), products
    ("zentavo", "DA-2024/017", "distribution", True, "all", [], -420, 45,
     ["INS-SC170", "INS-NH160", "INS-AF120"]),
    ("merrow", "DA-2025/003", "distribution", False, "all", [], -210, 520,
     ["WND-PGA30", "WND-GZ100", "WND-HC10"]),
    ("quillon", "DD-2025/011", "dealer", True, "regions",
     ["west_yorkshire", "north_yorkshire", "south_yorkshire", "lancashire", "cheshire"], -150, 580,
     ["IVD-STA25", "IVD-GLU50", "IVD-A1C", "IVD-ABD"]),
    ("ambrette", "SA-2023/044", "supply", False, "all", [], -790, -12, ["PPE-NGM", "PPE-FFP2", "PPE-MSK"]),
    ("pellucid", "SA-2025/020", "supply", False, "all", [], -95, 635, ["DIS-HR500", "DIS-WP200"]),
    ("lumentra", "DA-2025/031", "distribution", False, "all", [], -60, 1035, ["EQP-IRT", "EQP-OXI"]),
]

TIERS = [("Partner", 5.0, 10), ("Silver", 10.0, 20), ("Gold", 15.0, 30)]

DEALERS = [
    # key, name, city, region, tier, covered regions, order size, plan achievement (previous, current quarter)
    ("pennine", "Pennine Clinical Supplies Ltd", "Sheffield", "south_yorkshire", "Gold",
     ["west_yorkshire", "north_yorkshire", "south_yorkshire"], 1.0, (1.06, 0.74)),
    ("thameside", "Thameside Healthcare Distribution Ltd", "Croydon", "surrey", "Silver",
     ["london", "kent", "surrey"], 0.7, (0.93, 0.61)),
    ("caledon", "Caledon Medical Supplies Ltd", "Glasgow", "lanarkshire", "Partner",
     ["lanarkshire", "midlothian", "fife"], 0.4, (0.81, 0.48)),
]
DEALER_PRODUCTS = ["PPE-NGM", "PPE-MSK", "PPE-FFP2", "DIS-HR500", "DIS-WP200"]

LEADS = [
    {"key": "westbrook_sets", "name": "Minor surgery instrument sets, 40 sets", "partner": "westbrook",
     "stage": "crm.stage_lead3", "user": "salesperson", "revenue": 5400.0, "probability": 60, "deadline": 9,
     "tags": ["Tender"],
     "description": "Open tender. Budget 6,200.00 excl. VAT. Manufacturer authorization letters required."},
    {"key": "riverside_poc", "name": "Point-of-care diagnostics, 6 starter sets", "partner": "riverside",
     "stage": "crm.stage_lead2", "user": "salesperson", "revenue": 3900.0, "probability": 35, "deadline": 21,
     "tags": ["Tender", "Diagnostics"],
     "description": "One set per community site. Reagents must arrive in a validated cold chain."},
    {"key": "harrowgate_wound", "name": "Wound care packs and PPE, Q4 tender", "partner": "harrowgate",
     "stage": "crm.stage_lead3", "user": "sales_manager", "revenue": 4300.0, "probability": 80, "deadline": -24,
     "tags": ["Tender"], "description": "Won on price; delivered in one shipment."},
    {"key": "aldric_framework", "name": "Wound care framework, 12 months", "partner": "aldric",
     "stage": "crm.stage_lead3", "user": "sales_manager", "revenue": 18500.0, "probability": 90,
     "deadline": -10, "tags": ["Framework agreement"],
     "description": "Monthly call-offs. Every delivery must have at least 80 % of its shelf life left."},
    {"key": "kingsbridge_ic", "name": "Infection control consumables", "partner": "kingsbridge",
     "stage": "crm.stage_lead1", "user": "salesperson", "revenue": 1200.0, "probability": 10, "deadline": 30,
     "tags": []},
    {"key": "westbrook_gloves", "name": "Examination gloves, annual supply", "partner": "westbrook",
     "stage": "crm.stage_lead3", "user": "salesperson", "revenue": 7600.0, "probability": 40, "deadline": -40,
     "tags": ["Tender"]},
]


class MedicalDemoSeed(models.AbstractModel):
    _name = "medical.demo.seed"
    _description = "Medical Distribution Demo Data"

    @api.model
    def run(self, demo_login=None, demo_password=None):
        """Load the demo data. ``demo_login`` / ``demo_password`` add a shared demo user."""
        admin = self.env.ref("base.user_admin")
        env = self.env(user=admin.id, su=True, context=dict(self.env.context, **CONTEXT))
        _Builder(env, demo_login, demo_password).build()
        return True


class _Builder:
    """Creates the demo records; one ``_step_*`` method per area."""

    STEPS = [
        "company", "users", "settings", "warehouse", "regions", "partners", "catalog", "documents",
        "stock", "temperature_logs", "network", "crm", "tenders", "direct_sales", "recall", "finish",
    ]

    def __init__(self, env, demo_login=None, demo_password=None):
        self.env = env
        self.demo_login = demo_login
        self.demo_password = demo_password
        self.today = fields.Date.context_today(env["res.partner"])
        self.now = fields.Datetime.now()
        self.rnd = random.Random(1207)
        self.users, self.regions, self.makers, self.customers = {}, {}, {}, {}
        self.categories, self.templates, self.products, self.lots = {}, {}, {}, {}
        self.zones, self.tiers, self.dealers, self.leads, self.orders = {}, {}, {}, {}, {}
        self.warehouse = env["stock.warehouse"]

    def build(self):
        for step in self.STEPS:
            started = time.monotonic()
            getattr(self, "_step_" + step)()
            self.env.flush_all()
            _logger.info("medical demo: %s done in %.1f s", step, time.monotonic() - started)

    # ------------------------------------------------------------------ helpers
    def ref(self, xmlid):
        return self.env.ref(xmlid, raise_if_not_found=False)

    def groups(self, xmlids):
        groups = self.env["res.groups"]
        for xmlid in xmlids:
            group = self.ref(xmlid)
            if group:
                groups |= group
            else:
                _logger.warning("medical demo: group %s not found", xmlid)
        return groups

    def days(self, count):
        """The date ``count`` days from today (negative = in the past)."""
        return self.today + timedelta(days=count)

    def moment(self, days_ago, hour=10, minute=0):
        """A naive UTC datetime ``days_ago`` days before today, at the given hour."""
        day = self.today - timedelta(days=days_ago)
        return datetime(day.year, day.month, day.day, hour, minute)

    def lang(self):
        codes = self.env["res.lang"].search([("active", "=", True)]).mapped("code")
        return "en_GB" if "en_GB" in codes else (codes[0] if codes else "en_US")

    def zone_for(self, template):
        if template.med_cold_chain:
            return self.zones["cold"]
        if template.med_flammable:
            return self.zones["flammable"]
        return self.zones["general"]

    @staticmethod
    def quarter_start(day):
        return day.replace(month=(day.month - 1) // 3 * 3 + 1, day=1)

    def order(self, partner, lines, user=None, residual=0, opportunity=None, ref=None):
        """A confirmed sales order; ``lines`` are (product code, quantity)."""
        Order = self.env["sale.order"]
        vals = {
            "partner_id": partner.id,
            "user_id": (user or self.users["salesperson"]).id,
            "order_line": [(0, 0, {"product_id": self.products[code].id, "product_uom_qty": qty})
                           for code, qty in lines],
        }
        if residual:
            vals["med_min_residual_pct"] = residual
        if opportunity and "opportunity_id" in Order._fields:
            vals["opportunity_id"] = opportunity.id
        if ref:
            vals["client_order_ref"] = ref
        order = Order.create(vals)
        order.action_confirm()
        return order

    def deliver(self, order, days_ago):
        for picking in order.picking_ids.filtered(lambda p: p.state not in ("done", "cancel")):
            self.validate(picking, days_ago)

    def validate(self, picking, days_ago):
        """Reserve, pick everything and validate, then date the transfer ``days_ago`` days back."""
        picking.action_assign()
        short = picking.move_ids.filtered(lambda m: m.quantity < m.product_uom_qty)
        if short:
            _logger.warning("medical demo: %s is short of %s", picking.name,
                            ", ".join(short.product_id.mapped("display_name")))
        picking.move_ids.picked = True
        result = picking.with_context(
            skip_backorder=True, picking_ids_not_to_backorder=picking.ids, skip_expired=True, skip_sms=True,
        ).button_validate()
        if isinstance(result, dict):
            raise UserError("Validating %s opened %s" % (picking.name, result.get("res_model")))
        when = self.moment(days_ago, 14)
        picking.date_done = when
        picking.move_ids.write({"date": when})
        picking.move_ids.move_line_ids.write({"date": when})

    # ------------------------------------------------------------------ company and people
    def _step_company(self):
        company = self.env.company
        uk = self.ref("base.uk")
        company.write(dict(COMPANY, country_id=uk.id, zip=False, phone=False, email=False, website=False))
        with file_open("medical_distribution_demo/static/img/company_logo.png", "rb") as logo:
            company.write({"logo": base64.b64encode(logo.read()),
                           "primary_color": "#5458c4", "secondary_color": "#169696"})
        gbp = self.ref("base.GBP")
        if gbp and company.currency_id != gbp:
            gbp.active = True
            try:
                with self.env.cr.savepoint():
                    company.currency_id = gbp
            except Exception as exc:  # noqa: BLE001 - journal entries already exist
                _logger.warning("medical demo: currency stays %s: %s", company.currency_id.name, exc)

    def user(self, key, name, login, job, xmlids, password=None):
        Users = self.env["res.users"].with_context(no_reset_password=True)
        vals = {
            "name": name, "login": login, "email": "%s@%s" % (login, EMAIL_DOMAIN),
            "group_ids": [(6, 0, self.groups(["base.group_user"] + xmlids).ids)],
            "tz": TZ, "lang": self.lang(),
            "password": password or secrets.token_urlsafe(24),
        }
        user = Users.search([("login", "=", login)], limit=1)
        if user:
            user.write(vals)
        else:
            user = Users.create(vals)
        user.partner_id.function = job
        self.users[key] = user
        return user

    def _step_users(self):
        for key, name, login, job, xmlids in STAFF:
            self.user(key, name, login, job, xmlids)
        if self.demo_login:
            name, job = DEMO_USER
            self.user("demo", name, self.demo_login, job, DEMO_GROUPS, self.demo_password)
        self.ref("base.user_admin").write({"tz": TZ, "lang": self.lang()})
        self.env.company.write({"med_quality_user_id": self.users["quality"].id, "med_default_residual_pct": 0})
        team = self.ref("sales_team.team_sales_department")
        if team:
            members = [self.users[key] for key in ("sales_manager", "salesperson", "demo") if key in self.users]
            team.write({
                "name": "Hospital Sales",
                "user_id": self.users["sales_manager"].id,
                "member_ids": [(4, user.id) for user in members],
            })

    def _step_settings(self):
        Settings = self.env["res.config.settings"]
        wanted = {
            "group_stock_multi_locations": True,
            "group_stock_production_lot": True,
            "group_product_pricelist": True,
        }
        Settings.create({key: value for key, value in wanted.items() if key in Settings._fields}).execute()

    # ------------------------------------------------------------------ warehouse
    def _step_warehouse(self):
        company = self.env.company
        warehouse = self.env["stock.warehouse"].search([("company_id", "=", company.id)], limit=1)
        warehouse.write({"name": "Leeds Distribution Centre", "code": "LDC"})
        self.warehouse = warehouse
        stock = warehouse.lot_stock_id
        fefo = self.ref("product_expiry.removal_fefo")
        stock.write({
            "med_zone_type": "general", "med_temp_min": 15.0, "med_temp_max": 25.0, "med_humidity_max": 60.0,
            "removal_strategy_id": fefo.id if fefo else False,
        })
        self.zones["general"] = stock
        for key, name, t_min, t_max in ZONES:
            self.zones[key] = self.env["stock.location"].create({
                "name": name, "location_id": stock.id, "usage": "internal", "company_id": company.id,
                "med_zone_type": key, "med_temp_min": t_min, "med_temp_max": t_max,
            })

    def _step_regions(self):
        uk = self.ref("base.uk")
        State = self.env["res.country.state"]
        for index, (key, name) in enumerate(REGIONS.items(), start=1):
            state = State.search([("country_id", "=", uk.id), ("name", "=", name)], limit=1)
            self.regions[key] = state or State.create({"country_id": uk.id, "name": name, "code": "X%02d" % index})

    def _step_partners(self):
        Partner = self.env["res.partner"]
        Country = self.env["res.country"]
        for key, name, country, city, _prefix, _delay in MANUFACTURERS:
            self.makers[key] = Partner.create({
                "name": name, "is_company": True, "city": city, "supplier_rank": 1,
                "country_id": Country.search([("code", "=", country)], limit=1).id,
            })
        uk = self.ref("base.uk")
        for key, name, city, region in CUSTOMERS:
            self.customers[key] = Partner.create({
                "name": name, "is_company": True, "city": city, "country_id": uk.id,
                "state_id": self.regions[region].id, "customer_rank": 1,
                "user_id": self.users["salesperson"].id,
            })

    # ------------------------------------------------------------------ catalog
    def _step_catalog(self):
        company = self.env.company
        Category = self.env["product.category"]
        Template = self.env["product.template"]
        fefo = self.ref("product_expiry.removal_fefo")
        root = Category.create({"name": "Medical Supplies", "removal_strategy_id": fefo.id if fefo else False})
        for key, name in CATEGORIES.items():
            self.categories[key] = Category.create({"name": name, "parent_id": root.id})
        self.categories["services"] = Category.create({"name": "Services"})
        with_calc = "dc_cost_vat" in Template._fields
        delays = {key: delay for key, _n, _c, _city, _p, delay in MANUFACTURERS}

        for spec in PRODUCTS:
            maker = self.makers[spec["maker"]]
            t_min, t_max = spec["storage"]
            vals = {
                "name": spec["name"], "default_code": spec["code"],
                "categ_id": self.categories[spec["categ"]].id,
                "type": "consu", "is_storable": True, "tracking": "lot",
                "sale_ok": True, "purchase_ok": True, "invoice_policy": "delivery",
                "list_price": spec["price"], "standard_price": spec["cost"],
                "med_kind": spec["kind"], "med_risk_class": spec["risk"],
                "med_manufacturer_id": maker.id, "med_country_id": maker.country_id.id,
                "med_sterile": spec["sterile"], "med_temp_min": t_min, "med_temp_max": t_max,
                "med_humidity_max": spec["humidity"], "med_protect_light": spec["light"],
                "med_flammable": spec["flammable"],
                "seller_ids": [(0, 0, {"partner_id": maker.id, "price": spec["cost"],
                                       "delay": delays[spec["maker"]], "min_qty": 1})],
            }
            if spec["shelf"]:
                vals.update({"use_expiration_date": True, "expiration_time": spec["shelf"],
                             "use_time": 30, "removal_time": 14, "alert_time": 60})
            if "responsible_id" in Template._fields:
                vals["responsible_id"] = self.users["quality"].id
            if with_calc:
                vals["dc_cost_vat"] = round(spec["cost"] * VAT, 2)
            template = Template.create(vals)
            self.templates[spec["code"]] = template
            self.products[spec["code"]] = template.product_variant_id

        # put-away: cold-chain goods go to the cold room, flammables to their store
        stock = self.zones["general"]
        for template in self.templates.values():
            zone = self.zone_for(template)
            if zone != stock:
                self.env["stock.putaway.rule"].create({
                    "product_id": template.product_variant_id.id, "location_in_id": stock.id,
                    "location_out_id": zone.id, "company_id": company.id,
                })

        # kits: phantom bills of materials, the calculator's kit templates
        for code, name, kit_type, lines in KITS:
            cost = sum(self.templates[c].standard_price * qty for c, qty in lines)
            price = round(sum(self.templates[c].list_price * qty for c, qty in lines) * 0.95, 2)
            vals = {
                "name": name, "default_code": code, "categ_id": self.categories["kits"].id,
                "type": "consu", "is_storable": False, "sale_ok": True, "purchase_ok": False,
                "invoice_policy": "delivery", "list_price": price, "standard_price": cost,
            }
            if with_calc:
                vals.update({"dc_cost_vat": round(cost * VAT, 2), "dc_kit_type": kit_type})
            template = Template.create(vals)
            self.env["mrp.bom"].create({
                "product_tmpl_id": template.id, "type": "phantom", "product_qty": 1,
                "bom_line_ids": [(0, 0, {"product_id": self.products[c].id, "product_qty": qty})
                                 for c, qty in lines],
            })
            self.templates[code] = template
            self.products[code] = template.product_variant_id

        for code, name, cost, price in SERVICES:
            vals = {
                "name": name, "default_code": code, "categ_id": self.categories["services"].id,
                "type": "service", "sale_ok": True, "purchase_ok": False, "invoice_policy": "order",
                "list_price": price, "standard_price": cost,
            }
            if with_calc:
                vals["dc_cost_vat"] = round(cost * VAT, 2)
            template = Template.create(vals)
            self.templates[code] = template
            self.products[code] = template.product_variant_id

    def _step_documents(self):
        Doc = self.env["med.product.document"]
        notified_body = "Certification body NB-9901"
        for index, spec in enumerate(PRODUCTS):
            code = spec["code"]
            template = self.templates[code]
            maker = self.makers[spec["maker"]]
            Doc.create({
                "product_tmpl_id": template.id, "doc_type": "declaration", "name": "DoC-%s" % code,
                "issuer": maker.name, "date_issue": self.days(-400 - index * 7), "no_expiry": True,
            })
            if spec["risk"] != "i":
                expiry = CERT_EXPIRY.get(code, 300 + (index * 53) % 600)
                Doc.create({
                    "product_tmpl_id": template.id, "doc_type": "certificate",
                    "name": "CC-%05d" % (21040 + index * 17), "issuer": notified_body,
                    "date_issue": self.days(expiry - 1825), "date_expiry": self.days(expiry),
                })
            if spec["kind"] in ("device", "ivd"):
                Doc.create({
                    "product_tmpl_id": template.id, "doc_type": "instruction", "name": "IFU-%s rev. 3" % code,
                    "issuer": maker.name, "date_issue": self.days(-200 - index * 3), "no_expiry": True,
                })
        for index, code in enumerate(("IVD-A1C", "IVD-ABD"), start=1):
            Doc.create({
                "product_tmpl_id": self.templates[code].id, "doc_type": "iso", "name": "QMS-QD-%d" % (4410 + index),
                "issuer": notified_body, "date_issue": self.days(-890), "date_expiry": self.days(205),
            })

    # ------------------------------------------------------------------ stock
    def _step_stock(self):
        company = self.env.company
        prefixes = {key: prefix for key, _n, _c, _city, prefix, _d in MANUFACTURERS}
        makers = {spec["code"]: spec["maker"] for spec in PRODUCTS}
        Lot = self.env["stock.lot"]
        Quant = self.env["stock.quant"].with_context(inventory_mode=True)
        number = 100
        for code, lots in LOTS.items():
            template = self.templates[code]
            product = self.products[code]
            for tag, expiry_days, qty, *zone in lots:
                number += 37
                if expiry_days is None:
                    made = self.days(-(120 + number % 200))
                else:
                    made = self.days(expiry_days - template.expiration_time)
                vals = {
                    "name": "%s%s-%04d" % (prefixes[makers[code]], made.strftime("%y%m"), number),
                    "product_id": product.id, "company_id": company.id,
                }
                if expiry_days is not None:
                    expiry = self.days(expiry_days)
                    vals["expiration_date"] = datetime(expiry.year, expiry.month, expiry.day, 12, 0)
                lot = Lot.create(vals)
                self.lots["%s/%s" % (code, tag)] = lot
                location = self.zones[zone[0]] if zone else self.zone_for(template)
                Quant.create({
                    "product_id": product.id, "location_id": location.id, "lot_id": lot.id,
                    "inventory_quantity": qty,
                }).action_apply_inventory()
                # the stock arrived a while ago, not on the day of the rebuild
                arrived = self.moment(max(min(150, (self.today - made).days - 3), 1), 9)
                lines = self.env["stock.move.line"].search([("lot_id", "=", lot.id),
                                                            ("move_id.is_inventory", "=", True)])
                lines.write({"date": arrived})
                lines.move_id.write({"date": arrived})

    def _step_temperature_logs(self):
        Log = self.env["med.temperature.log"]
        quiet = Log.with_context(med_no_alert=True)
        rnd = self.rnd
        cold, general, flammable = self.zones["cold"], self.zones["general"], self.zones["flammable"]
        keeper = self.users["warehouse"]
        start = self.moment(7, 0)
        excursion = self.moment(2, 14, 20)
        vals = []
        moment = start
        while moment <= self.now:  # the cold room logger, every 4 hours
            if abs((moment - excursion).total_seconds()) > 3 * 3600:
                vals.append({"location_id": cold.id, "date": moment, "source": "logger", "user_id": False,
                             "temperature": round(rnd.uniform(3.4, 6.6), 1)})
            moment += timedelta(hours=4)
        for days_ago in range(7, -1, -1):  # manual rounds in the other zones
            for hour in (8, 16):
                when = self.moment(days_ago, hour)
                if when > self.now:
                    continue
                vals.append({"location_id": general.id, "date": when, "source": "manual", "user_id": keeper.id,
                             "temperature": round(rnd.uniform(18.5, 22.8), 1),
                             "humidity": round(rnd.uniform(38, 55))})
            when = self.moment(days_ago, 9)
            if when <= self.now:
                vals.append({"location_id": flammable.id, "date": when, "source": "manual", "user_id": keeper.id,
                             "temperature": round(rnd.uniform(16.5, 21.5), 1)})
        quiet.create(vals)
        # one excursion: the alert creates a task for the quality officer
        Log.create({"location_id": cold.id, "date": excursion, "temperature": 9.6, "source": "logger",
                    "user_id": False, "note": "Door held open during a delivery."})
        quiet.create({"location_id": cold.id, "date": excursion + timedelta(minutes=40), "temperature": 7.4,
                      "source": "logger", "user_id": False, "note": "Back in range after the door was closed."})

    # ------------------------------------------------------------------ dealer network
    def _step_network(self):
        Tier = self.env["dn.dealer.tier"]
        for name, discount, sequence in TIERS:
            self.tiers[name] = Tier.create({"name": name, "discount": discount, "sequence": sequence})
        uk = self.ref("base.uk")
        manager = self.users["sales_manager"]
        for key, name, city, region, tier, regions, _scale, _pct in DEALERS:
            dealer = self.env["res.partner"].create({
                "name": name, "is_company": True, "city": city, "country_id": uk.id,
                "state_id": self.regions[region].id, "customer_rank": 1,
                "dn_is_dealer": True, "dn_manager_id": manager.id, "user_id": manager.id,
                "dn_region_ids": [(6, 0, [self.regions[r].id for r in regions])],
            })
            dealer.write({"dn_tier_id": self.tiers[tier].id})  # also sets the tier pricelist
            self.dealers[key] = dealer

        # manufacturer agreements
        Agreement = self.env["dn.manufacturer.agreement"]
        for maker, number, kind, exclusive, territory, regions, start, end, codes in AGREEMENTS:
            Agreement.create({
                "name": number, "manufacturer_id": self.makers[maker].id, "agreement_type": kind,
                "exclusive": exclusive, "territory": territory,
                "region_ids": [(6, 0, [self.regions[r].id for r in regions])],
                "brand": self.makers[maker].name.split()[0],
                "product_tmpl_ids": [(6, 0, [self.templates[c].id for c in codes])],
                "date_start": self.days(start), "date_end": self.days(end), "user_id": manager.id,
            })

        # consignment stock at the biggest dealer, sent from the main warehouse
        pennine = self.dealers["pennine"]
        pennine.action_dn_create_consignment()
        stock = self.zones["general"]
        target = pennine.dn_consignment_location_id
        picking = self.env["stock.picking"].create({
            "picking_type_id": self.warehouse.int_type_id.id,
            "location_id": stock.id, "location_dest_id": target.id, "origin": "Consignment stock",
            "move_ids": [(0, 0, {
                "product_id": self.products[code].id,
                "product_uom_qty": qty, "location_id": stock.id, "location_dest_id": target.id,
            }) for code, qty in (("PPE-NGM", 150), ("PPE-MSK", 120), ("DIS-WP200", 40))],
        })
        picking.action_confirm()
        self.validate(picking, 40)

        # dealer orders in the previous and the current quarter
        current = self.quarter_start(self.today)
        previous = self.quarter_start(current - timedelta(days=1))
        following = self.quarter_start(current + timedelta(days=95))
        periods = [(previous, current - timedelta(days=1)), (current, self.today)]
        rnd = random.Random("dealer orders")  # the same orders on every rebuild, whatever the time of day
        for key, _name, _city, _region, _tier, _regions, scale, _pct in DEALERS:
            dealer = self.dealers[key]
            for first, last in periods:
                span = max((last - first).days, 1)
                for index in range(3):
                    day = first + timedelta(days=int(span * (index + 0.5) / 3))
                    codes = rnd.sample(DEALER_PRODUCTS, 3)
                    order = self.order(dealer, [(code, max(10, int(rnd.randint(6, 14) * 10 * scale)))
                                                for code in codes], user=manager)
                    days_ago = (self.today - day).days
                    order.date_order = self.moment(days_ago, 11)
                    if days_ago > 6:
                        self.deliver(order, days_ago - 2)

        # quarterly plans, sized so that achievement reads naturally
        Plan = self.env["dn.dealer.plan"]
        for key, _name, _city, _region, _tier, _regions, _scale, (prev_pct, cur_pct) in DEALERS:
            dealer = self.dealers[key]
            amounts = {}
            for start, pct in ((previous, prev_pct), (current, cur_pct)):
                plan = Plan.create({"dealer_id": dealer.id, "year": start.year,
                                    "quarter": str((start.month - 1) // 3 + 1), "amount_plan": 1.0})
                actual = plan.amount_fact
                plan.amount_plan = amounts[start] = round(actual / pct, -2) if actual else 10000.0
            Plan.create({"dealer_id": dealer.id, "year": following.year,
                         "quarter": str((following.month - 1) // 3 + 1),
                         "amount_plan": round(amounts[current] * 1.08, -2)})

    # ------------------------------------------------------------------ CRM
    def _step_crm(self):
        Tag = self.env["crm.tag"]
        tags = {name: Tag.create({"name": name}) for name in ("Tender", "Framework agreement", "Diagnostics")}
        team = self.ref("sales_team.team_sales_department")
        for spec in LEADS:
            vals = {
                "name": spec["name"], "type": "opportunity",
                "partner_id": self.customers[spec["partner"]].id,
                "user_id": self.users[spec["user"]].id, "team_id": team.id if team else False,
                "expected_revenue": spec["revenue"], "probability": spec["probability"],
                "date_deadline": self.days(spec["deadline"]),
                "tag_ids": [(6, 0, [tags[name].id for name in spec["tags"]])],
                "description": spec.get("description", ""),
            }
            stage = self.ref(spec["stage"])
            if stage:
                vals["stage_id"] = stage.id
            self.leads[spec["key"]] = self.env["crm.lead"].create(vals)

        salesperson = self.users["salesperson"]
        Wizard = self.env["dn.letter.request.wizard"]
        westbrook = self.leads["westbrook_sets"]
        Wizard.with_context(default_lead_id=westbrook.id).create({
            "manufacturer_ids": [(6, 0, [self.makers["zentavo"].id, self.makers["merrow"].id])],
            "user_id": salesperson.id,
            "note": "The tender documents ask for manufacturer authorization letters.",
        }).action_request()
        merrow_letter = westbrook.dn_letter_ids.filtered(lambda l: l.manufacturer_id == self.makers["merrow"])
        merrow_letter.action_mark_received()
        merrow_letter.write({"name": "MW-AL-2611", "date_requested": self.days(-6), "date_received": self.days(-2),
                             "date_valid_until": self.days(180)})
        (westbrook.dn_letter_ids - merrow_letter).write({"date_requested": self.days(-3)})

        riverside = self.leads["riverside_poc"]
        Wizard.with_context(default_lead_id=riverside.id).create({
            "manufacturer_ids": [(6, 0, [self.makers["quillon"].id])], "user_id": salesperson.id,
            "note": "Needed for the reagents in the starter set.",
        }).action_request()

        todo = "mail.mail_activity_data_todo"
        westbrook.activity_schedule(todo, date_deadline=self.days(5), user_id=salesperson.id,
                                    summary="Submit the tender response",
                                    note="Attach the approved price and both authorization letters.")
        riverside.activity_schedule(todo, date_deadline=self.days(2), user_id=salesperson.id,
                                    summary="Confirm cold-chain delivery slots with each site")
        self.leads["kingsbridge_ic"].activity_schedule(todo, date_deadline=self.today, user_id=salesperson.id,
                                                       summary="Call the practice manager")

    def _calc(self, lead, name, user, budget=0.0):
        return self.env["deal.calc"].create({
            "name": name, "lead_id": lead.id, "user_id": user.id,
            "tender_amount": budget, "tender_amount_vat_included": False,
        })

    def _step_tenders(self):
        """Price the tenders with calculator variants; the won one goes to a delivered order."""
        salesperson, manager = self.users["salesperson"], self.users["sales_manager"]
        harrowgate = self.leads["harrowgate_wound"]
        if "deal.calc" in self.env:
            Kit = self.env["deal.calc.kit"]
            westbrook = self.leads["westbrook_sets"]
            first = self._calc(westbrook, "Westbrook GH, A: standard margin", salesperson, 6200.0)
            first.mark_first_variant_active()
            first.add_kit_from_template(self.templates["KIT-MSS"].id, qty=40, margin=22)
            first.add_product_standalone(self.products["PPE-NGM"].id, qty=20, margin=25)
            first.add_product_standalone(self.products["SRV-DLV"].id, qty=1)
            second = self._calc(westbrook, "Westbrook GH, B: fit the budget", salesperson, 6200.0)
            kit_id = second.add_kit_from_template(self.templates["KIT-MSS"].id, qty=40, margin=22)
            second.add_product_standalone(self.products["PPE-NGM"].id, qty=20, margin=18)
            second.add_product_standalone(self.products["SRV-DLV"].id, qty=1)
            Kit.browse(kit_id).write({"target_price_novat": 128.0})  # solves the kit margin
            westbrook.expected_revenue = round(first.total_sell_novat, 2)

            riverside = self.leads["riverside_poc"]
            calc = self._calc(riverside, "Riverside CC, starter sets", salesperson)
            calc.mark_first_variant_active()
            kit_id = calc.add_kit_from_template(self.templates["KIT-POC"].id, qty=6, margin=20)
            Kit.browse(kit_id).add_service_from_product(self.products["SRV-TRN"].id, qty=1)
            calc.add_product_standalone(self.products["SRV-WTY"].id, qty=6)
            riverside.expected_revenue = round(calc.total_sell_novat, 2)

            calc = self._calc(harrowgate, "Harrowgate SC, final", manager, 4900.0)
            calc.mark_first_variant_active()
            calc.add_kit_from_template(self.templates["KIT-WCP"].id, qty=30, margin=18)
            calc.add_product_standalone(self.products["PPE-NGM"].id, qty=100, margin=20)
            calc.add_product_standalone(self.products["PPE-MSK"].id, qty=60, margin=24)
            calc.add_product_standalone(self.products["SRV-DLV"].id, qty=1)
            calc.action_create_quotation()
            order = calc.quotation_id
            order.write({"user_id": manager.id, "client_order_ref": "Tender HSC-Q4-07"})
            order.action_confirm()
            harrowgate.expected_revenue = round(calc.total_sell_novat, 2)
        else:
            order = self.order(self.customers["harrowgate"],
                               [("KIT-WCP", 30), ("PPE-NGM", 100), ("PPE-MSK", 60), ("SRV-DLV", 1)],
                               user=manager, opportunity=harrowgate, ref="Tender HSC-Q4-07")
        order.date_order = self.moment(21, 10)
        self.deliver(order, 18)
        self.orders["harrowgate"] = order
        harrowgate.action_set_won()

        aldric = self.leads["aldric_framework"]
        self.orders["aldric"] = self.order(
            self.customers["aldric"], [("WND-HC10", 100), ("WND-GZ100", 80), ("WND-PGA30", 24)],
            user=manager, residual=80, opportunity=aldric, ref="Call-off 1")
        aldric.action_set_won()

        Reason = self.env["crm.lost.reason"]
        reason = Reason.search([("name", "ilike", "expensive")], limit=1) or Reason.create({"name": "Price"})
        self.leads["westbrook_gloves"].action_set_lost(lost_reason_id=reason.id)

    def _step_direct_sales(self):
        order = self.order(self.customers["meadowview"], [("WND-GZ100", 40), ("PPE-NGM", 30), ("DIS-WP200", 10)])
        order.date_order = self.moment(28, 9)
        self.deliver(order, 26)
        self.orders["meadowview"] = order

    # ------------------------------------------------------------------ quality
    def _step_recall(self):
        self.env["med.recall"]._create_for_lot(
            self.lots["WND-GZ100/recall"],
            "Manufacturer field safety notice: possible seal defect on the sterile pouches of this lot. "
            "Stop using the lot and return unused packs.",
            initiator="manufacturer",
        )

    def _step_finish(self):
        for model, method in (("med.product.document", "_cron_refresh"),
                              ("dn.authorization.letter", "_cron_refresh"),
                              ("stock.lot", "_alert_date_exceeded")):
            if hasattr(self.env[model], method):
                getattr(self.env[model], method)()
        # reserve the framework call-off only now: the recalled lot is in quarantine
        for picking in self.orders["aldric"].picking_ids:
            picking.action_assign()
        demo = self.users.get("demo")
        action = self.ref("medical_distribution_demo.action_demo_pipeline") or self.ref("crm.crm_lead_action_pipeline")
        if demo and action:
            demo.action_id = action.id
