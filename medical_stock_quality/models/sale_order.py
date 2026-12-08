from odoo import api, fields, models


class SaleOrder(models.Model):
    _inherit = "sale.order"

    med_min_residual_pct = fields.Integer(
        string="Min. Residual Shelf Life, %",
        default=lambda self: self.env.company.med_default_residual_pct,
        help="Tender requirement, e.g. “at least 80 % of the total shelf life at the time of delivery”. "
             "Reservation picks only lots with enough shelf life left; a delivery with any other lot cannot be validated.",
    )


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    med_min_residual_pct = fields.Integer(
        string="Min. Residual Shelf Life, %", compute="_compute_med_min_residual_pct", store=True, readonly=False,
    )

    @api.depends("order_id.med_min_residual_pct", "product_id")
    def _compute_med_min_residual_pct(self):
        for line in self:
            line.med_min_residual_pct = max(line.order_id.med_min_residual_pct or 0,
                                              line.product_id.med_min_residual_pct or 0)
