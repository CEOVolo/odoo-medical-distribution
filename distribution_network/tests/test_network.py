from datetime import timedelta

from odoo import fields
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestNetwork(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env["res.partner"])
        cls.region = cls.env["res.country.state"].create({
            "name": "Test Region", "code": "TRG", "country_id": cls.env.ref("base.us").id,
        })
        # dealers already in the database (demo data) must not capture the test region
        cls.env["res.partner"].search([("dn_is_dealer", "=", True)]).write({"dn_region_ids": [(5, 0, 0)]})
        cls.maker = cls.env["res.partner"].create({"name": "Glove Manufacturer (test)", "is_company": True})
        cls.tier = cls.env["dn.dealer.tier"].create({"name": "Silver (test)", "discount": 10})
        cls.dealer = cls.env["res.partner"].create({
            "name": "East Region Dealer (test)", "is_company": True, "dn_is_dealer": True,
            "dn_region_ids": [(6, 0, cls.region.ids)],
        })
        cls.product = cls.env["product.template"].create({
            "name": "Medical mask (test)", "type": "consu", "list_price": 100.0, "sale_ok": True,
        }).product_variant_id

    def test_tier_pricelist(self):
        self.assertTrue(self.env["res.groups"]._is_feature_enabled("product.group_product_pricelist"),
                        "without the Pricelists feature a dealer quotation takes the full price")
        self.assertTrue(self.tier.pricelist_id)
        self.dealer.dn_tier_id = self.tier
        self.assertEqual(self.dealer.property_product_pricelist, self.tier.pricelist_id)
        order = self.env["sale.order"].create({
            "partner_id": self.dealer.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 10})],
        })
        self.assertEqual(order.pricelist_id, self.tier.pricelist_id)
        self.assertAlmostEqual(order.order_line.price_unit, 90.0, places=2)
        self.tier.discount = 15
        order2 = self.env["sale.order"].create({
            "partner_id": self.dealer.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
        })
        self.assertAlmostEqual(order2.order_line.price_unit, 85.0, places=2)
        # an ordinary customer gets the base pricelist, not a dealer one (first by sequence)
        hospital = self.env["res.partner"].create({"name": "City Hospital (test)", "is_company": True})
        order3 = self.env["sale.order"].create({
            "partner_id": hospital.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 1})],
        })
        self.assertNotIn(order3.pricelist_id, self.env["dn.dealer.tier"].search([]).pricelist_id)
        self.assertAlmostEqual(order3.order_line.price_unit, 100.0, places=2)

    def test_plan_fact(self):
        quarter = str((self.today.month - 1) // 3 + 1)
        plan = self.env["dn.dealer.plan"].create({
            "dealer_id": self.dealer.id, "year": self.today.year, "quarter": quarter, "amount_plan": 10000,
        })
        order = self.env["sale.order"].create({
            "partner_id": self.dealer.id,
            "order_line": [(0, 0, {"product_id": self.product.id, "product_uom_qty": 20, "price_unit": 100})],
        })
        order.action_confirm()
        plan.invalidate_recordset(["amount_fact", "percent"])
        self.assertAlmostEqual(plan.amount_fact, 2000.0, places=2)
        self.assertAlmostEqual(plan.percent, 20.0, places=1)

    def test_letters(self):
        lead = self.env["crm.lead"].create({"name": "Masks for hospital (test)", "type": "opportunity"})
        wizard = self.env["dn.letter.request.wizard"].with_context(default_lead_id=lead.id).create({
            "manufacturer_ids": [(6, 0, self.maker.ids)],
        })
        wizard.action_request()
        letter = lead.dn_letter_ids
        self.assertEqual(len(letter), 1)
        self.assertEqual(letter.state, "requested")
        self.assertTrue(letter.activity_ids)
        self.assertIn(self.maker.name, lead.dn_letter_warning)
        letter.action_mark_received()
        self.assertFalse(lead.dn_letter_warning)
        self.assertFalse(letter.activity_ids)

    def test_region_dealer(self):
        lead = self.env["crm.lead"].create({
            "name": "Gloves (test)", "type": "opportunity", "state_id": self.region.id,
        })
        self.assertEqual(lead.dn_region_dealer_id, self.dealer)
        self.dealer.dn_region_ids = [(5, 0, 0)]
        lead.invalidate_recordset(["dn_region_dealer_id"])
        self.assertFalse(lead.dn_region_dealer_id)

    def test_agreement_state(self):
        agreement = self.env["dn.manufacturer.agreement"].create({
            "name": "A-1/26", "manufacturer_id": self.maker.id, "date_end": self.today + timedelta(days=20),
        })
        self.assertEqual(agreement.state, "expiring")
        self.env["dn.authorization.letter"]._cron_refresh()
        self.assertTrue(agreement.reminded)
        self.assertTrue(agreement.activity_ids)

    def test_consignment_outside_warehouse(self):
        """Goods at a dealer are our stock but not in the warehouse: warehouse shipment reservation does not see them."""
        self.dealer.action_dn_create_consignment()
        location = self.dealer.dn_consignment_location_id
        self.assertEqual(location.usage, "internal")
        self.assertFalse(location.warehouse_id, "consignment is not under any company warehouse")
        self.dealer.action_dn_create_consignment()
        self.assertEqual(self.dealer.dn_consignment_location_id, location, "second call returns the same location")
