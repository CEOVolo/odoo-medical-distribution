from odoo import fields, models


class StockQuant(models.Model):
    _inherit = "stock.quant"

    med_residual_days = fields.Integer(related="lot_id.med_residual_days", string="Days Left")
    med_residual_pct = fields.Float(related="lot_id.med_residual_pct", string="Residual Shelf Life, %")
    med_storage_summary = fields.Char(related="product_id.med_storage_summary", string="Storage Conditions")

    def _gather(self, product_id, location_id, lot_id=None, package_id=None, owner_id=None, strict=False, qty=0):
        """Reservation for an order sees only lots that meet the residual shelf-life requirement, and no quarantine.

        The context keys `med_min_residual_pct` / `med_skip_quarantine` are set by stock.move only for the
        duration of its own reservation (see stock_move.py): FEFO then picks the earliest expiry among suitable
        lots, not a lot the customer would refuse, and not a recalled lot sitting in quarantine.
        """
        quants = super()._gather(product_id, location_id, lot_id=lot_id, package_id=package_id,
                                 owner_id=owner_id, strict=strict, qty=qty)
        need = self.env.context.get("med_min_residual_pct")
        if need and quants:
            quants = quants.filtered(lambda q: not q.lot_id or q.lot_id._med_residual_pct() >= need)
        if self.env.context.get("med_skip_quarantine") and quants:
            quarantine = self._med_quarantine_location_ids()
            if quarantine:
                quants = quants.filtered(lambda q: q.location_id.id not in quarantine)
        return quants

    def _med_quarantine_location_ids(self):
        """Quarantine locations with all their sub-locations: recalled or blocked stock is never reserved for orders."""
        Location = self.env["stock.location"].sudo().with_context(active_test=False)
        zones = Location.search([("med_zone_type", "=", "quarantine")])
        return set(Location.search([("id", "child_of", zones.ids)]).ids) if zones else set()
