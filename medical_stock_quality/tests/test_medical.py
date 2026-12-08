from datetime import timedelta

from odoo import fields
from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestMedical(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.today = fields.Date.context_today(cls.env["stock.lot"])
        cls.warehouse = cls.env["stock.warehouse"].search([("company_id", "=", cls.env.company.id)], limit=1)
        cls.stock = cls.warehouse.lot_stock_id
        Location = cls.env["stock.location"]
        cls.general = Location.create({"name": "General zone (test)", "location_id": cls.stock.id,
                                       "med_zone_type": "general", "med_temp_min": 15, "med_temp_max": 25})
        cls.cold = Location.create({"name": "Cold room (test)", "location_id": cls.stock.id,
                                    "med_zone_type": "cold", "med_temp_min": 2, "med_temp_max": 8})
        cls.quarantine = Location.create({"name": "Quarantine (test)", "location_id": cls.stock.id,
                                          "med_zone_type": "quarantine"})
        categ = cls.env["product.category"].create({
            "name": "Medical (test)", "removal_strategy_id": cls.env.ref("product_expiry.removal_fefo").id})
        Template = cls.env["product.template"]
        cls.gloves = Template.create({
            "name": "Nitrile gloves L (test)", "type": "consu", "is_storable": True, "tracking": "lot",
            "use_expiration_date": True, "expiration_time": 1000, "categ_id": categ.id, "sale_ok": True,
            "med_temp_min": 5, "med_temp_max": 25,
        }).product_variant_id
        cls.reagent = Template.create({
            "name": "Reagent (test)", "type": "consu", "is_storable": True, "tracking": "lot",
            "use_expiration_date": True, "expiration_time": 365, "categ_id": categ.id,
            "med_temp_min": 2, "med_temp_max": 8,
        }).product_variant_id
        cls.customer = cls.env["res.partner"].create({"name": "Hospital (test)"})

    def _lot(self, product, name, days_left):
        return self.env["stock.lot"].create({
            "name": name, "product_id": product.id,
            "expiration_date": fields.Datetime.to_datetime(self.today + timedelta(days=days_left)),
        })

    def _stock(self, product, lot, qty, location=None):
        self.env["stock.quant"].with_context(inventory_mode=True).create({
            "product_id": product.id, "lot_id": lot.id, "location_id": (location or self.general).id,
            "inventory_quantity": qty,
        }).action_apply_inventory()

    def _order(self, qty, pct):
        order = self.env["sale.order"].create({
            "partner_id": self.customer.id, "med_min_residual_pct": pct,
            "order_line": [(0, 0, {"product_id": self.gloves.id, "product_uom_qty": qty})],
        })
        order.action_confirm()
        return order

    def test_residual_pct(self):
        lot = self._lot(self.gloves, "L-65", 650)
        self.assertEqual(lot.med_production_date, self.today + timedelta(days=650 - 1000))
        self.assertAlmostEqual(lot._med_residual_pct(), 65.0, places=1)
        self.assertEqual(lot.med_residual_days, 650)

    def test_reservation_skips_short_lots(self):
        short = self._lot(self.gloves, "L-65", 650)
        fresh = self._lot(self.gloves, "L-90", 900)
        self._stock(self.gloves, short, 10)
        self._stock(self.gloves, fresh, 10)
        plain = self._order(5, 0)
        self.assertEqual(plain.picking_ids.move_line_ids.lot_id, short, "without a requirement FEFO takes the earliest expiry")
        strict = self._order(5, 80)
        self.assertEqual(strict.order_line.med_min_residual_pct, 80)
        self.assertEqual(strict.picking_ids.move_line_ids.lot_id, fresh, "requirement 80 %: the 65 % lot is skipped")

    def test_validation_blocks_short_lot(self):
        short = self._lot(self.gloves, "L-65", 650)
        self._stock(self.gloves, short, 10)
        order = self._order(5, 80)
        picking = order.picking_ids
        self.assertFalse(picking.move_line_ids, "no suitable lot, nothing reserved")
        self.env["stock.move.line"].create({
            "move_id": picking.move_ids.id, "picking_id": picking.id, "product_id": self.gloves.id,
            "lot_id": short.id, "quantity": 5, "location_id": self.general.id,
            "location_dest_id": picking.location_dest_id.id, "product_uom_id": self.gloves.uom_id.id,
        })
        with self.assertRaisesRegex(UserError, "below the required 80"):
            picking.button_validate()

    def test_storage_zones(self):
        receipt_type = self.warehouse.in_type_id
        supplier = self.env.ref("stock.stock_location_suppliers")
        lot = self._lot(self.reagent, "R-1", 300)

        def receive(dest):
            picking = self.env["stock.picking"].create({
                "picking_type_id": receipt_type.id, "location_id": supplier.id, "location_dest_id": dest.id,
                "move_ids": [(0, 0, {"product_id": self.reagent.id, "product_uom_qty": 3,
                                     "product_uom": self.reagent.uom_id.id, "location_id": supplier.id,
                                     "location_dest_id": dest.id})],
            })
            picking.action_confirm()
            picking.move_ids.move_line_ids.unlink()
            self.env["stock.move.line"].create({
                "move_id": picking.move_ids.id, "picking_id": picking.id, "product_id": self.reagent.id,
                "lot_id": lot.id, "quantity": 3, "location_id": supplier.id, "location_dest_id": dest.id,
                "product_uom_id": self.reagent.uom_id.id,
            })
            return picking

        with self.assertRaisesRegex(UserError, "must be stored at"):
            receive(self.general).button_validate()
        receive(self.cold).button_validate()
        self.assertEqual(self.reagent.with_context(location=self.cold.id).qty_available, 3)

    def test_temperature_alert(self):
        log = self.env["med.temperature.log"].create({"location_id": self.cold.id, "temperature": 9.4})
        self.assertTrue(log.out_of_range)
        self.assertAlmostEqual(log.deviation, 1.4, places=1)
        self.assertTrue(log.activity_ids, "deviation creates a quality task")
        ok = self.env["med.temperature.log"].create({"location_id": self.cold.id, "temperature": 4.5})
        self.assertFalse(ok.out_of_range)

    def test_documents(self):
        doc = self.env["med.product.document"].create({
            "product_tmpl_id": self.gloves.product_tmpl_id.id, "doc_type": "declaration", "name": "DOC-001",
            "date_expiry": self.today + timedelta(days=10),
        })
        self.assertEqual(doc.state, "expiring")
        self.assertEqual(self.gloves.product_tmpl_id.med_document_state, "expiring")
        self.env["med.product.document"]._cron_refresh()
        self.assertTrue(doc.reminded)
        self.assertTrue(doc.activity_ids)

    def test_recall(self):
        lot = self._lot(self.gloves, "L-RECALL", 900)
        self._stock(self.gloves, lot, 10)
        order = self._order(4, 0)
        picking = order.picking_ids
        picking.button_validate()
        self.assertEqual(picking.state, "done")
        recall = self.env["med.recall"]._create_for_lot(lot, "Manufacturer recalls the lot (test)")
        self.assertEqual(recall.customer_count, 1)
        self.assertEqual(recall.line_ids.partner_id, self.customer.commercial_partner_id)
        self.assertEqual(recall.qty_delivered, 4)
        self.assertEqual(recall.qty_quarantined, 6)
        in_quarantine = self.env["stock.quant"].search([("lot_id", "=", lot.id),
                                                        ("location_id.med_zone_type", "=", "quarantine")])
        self.assertEqual(sum(in_quarantine.mapped("quantity")), 6)
        again = self._order(2, 0)
        self.assertFalse(again.picking_ids.move_line_ids, "a recalled lot in quarantine is not reserved")
