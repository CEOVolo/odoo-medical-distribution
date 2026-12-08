from odoo import fields, models


class StockMove(models.Model):
    _inherit = "stock.move"

    med_min_residual_pct = fields.Integer(string="Min. Residual Shelf Life, %",
                                            compute="_compute_med_min_residual_pct")

    def _compute_med_min_residual_pct(self):
        for move in self:
            move.med_min_residual_pct = move._med_required_pct()

    def _med_required_pct(self):
        """Residual shelf-life requirement: the order line (tender requirement) or the product, for deliveries to customers."""
        self.ensure_one()
        if self.sale_line_id.med_min_residual_pct:
            return self.sale_line_id.med_min_residual_pct
        if self.picking_code == "outgoing" or self.location_dest_id.usage == "customer":
            return self.product_id.med_min_residual_pct or 0
        return 0

    def _med_reserve_context(self, location_id):
        """Reservation context: the residual shelf-life requirement and "leave quarantine alone", unless we reserve
        from quarantine itself (moves from quarantine to destruction or back to the manufacturer reserve there as usual)."""
        ctx = {}
        pct = self._med_required_pct()
        if pct:
            ctx["med_min_residual_pct"] = pct
        if location_id and location_id._med_zone().med_zone_type != "quarantine":
            ctx["med_skip_quarantine"] = True
        return ctx

    def _update_reserved_quantity(self, need, location_id, lot_id=None, package_id=None, owner_id=None, strict=True):
        move = self.with_context(**self._med_reserve_context(location_id))
        return super(StockMove, move)._update_reserved_quantity(
            need, location_id, lot_id=lot_id, package_id=package_id, owner_id=owner_id, strict=strict)

    def _get_available_quantity(self, location_id, lot_id=None, package_id=None, owner_id=None, strict=False,
                                allow_negative=False):
        move = self.with_context(**self._med_reserve_context(location_id))
        return super(StockMove, move)._get_available_quantity(
            location_id, lot_id=lot_id, package_id=package_id, owner_id=owner_id, strict=strict,
            allow_negative=allow_negative)


class StockMoveLine(models.Model):
    _inherit = "stock.move.line"

    med_residual_pct = fields.Float(related="lot_id.med_residual_pct", string="Residual Shelf Life, %")
