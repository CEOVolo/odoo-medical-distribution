from odoo import fields, models


class ResCompany(models.Model):
    _inherit = "res.company"

    med_quality_user_id = fields.Many2one(
        "res.users", string="Quality Officer",
        help="Receives tasks for temperature deviations, expiring documents and lot recalls.",
    )
    med_default_residual_pct = fields.Integer(
        string="Default Min. Residual Shelf Life, %",
        help="Filled into new orders; 0 disables the check. Medical tenders usually require 70-80 %.",
    )


class ResConfigSettings(models.TransientModel):
    _inherit = "res.config.settings"

    med_quality_user_id = fields.Many2one(related="company_id.med_quality_user_id", readonly=False)
    med_default_residual_pct = fields.Integer(related="company_id.med_default_residual_pct", readonly=False)
