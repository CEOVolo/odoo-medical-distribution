from datetime import timedelta

from odoo import _, api, fields, models


class StockLot(models.Model):
    _inherit = "stock.lot"

    med_production_date = fields.Date(
        string="Production Date",
        help="The remaining share of shelf life is counted from it. If empty, the product shelf life is used.",
    )
    med_residual_days = fields.Integer(string="Days Left", compute="_compute_med_residual")
    med_residual_pct = fields.Float(string="Residual Shelf Life, %", digits=(5, 0), compute="_compute_med_residual")
    med_storage_summary = fields.Char(related="product_id.med_storage_summary", string="Storage Conditions")
    med_recall_ids = fields.One2many("med.recall", "lot_id", string="Recalls")

    @api.depends("expiration_date", "med_production_date")
    def _compute_med_residual(self):
        for lot in self:
            lot.med_residual_days = lot._med_residual_days()
            lot.med_residual_pct = lot._med_residual_pct()

    def _med_residual_days(self, today=None):
        self.ensure_one()
        if not self.expiration_date:
            return 0
        today = today or fields.Date.context_today(self)
        return (self.expiration_date.date() - today).days

    def _med_residual_pct(self, today=None):
        """Share of shelf life left, %. A lot without an expiry date counts as 100."""
        self.ensure_one()
        if not self.expiration_date:
            return 100.0
        today = today or fields.Date.context_today(self)
        end = self.expiration_date.date()
        start = self.med_production_date
        if not start and self.product_id.expiration_time:
            start = end - timedelta(days=self.product_id.expiration_time)
        if not start or end <= start:
            return 100.0 if end > today else 0.0
        return max(0.0, min(100.0, (end - today).days * 100.0 / (end - start).days))

    @api.model_create_multi
    def create(self, vals_list):
        lots = super().create(vals_list)
        for lot in lots.filtered(lambda l: l.expiration_date and not l.med_production_date
                                 and l.product_id.expiration_time):
            lot.med_production_date = lot.expiration_date.date() - timedelta(days=lot.product_id.expiration_time)
        return lots

    def action_med_recall(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Recall lot %s") % self.name,
            "res_model": "med.recall.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_lot_id": self.id},
        }
