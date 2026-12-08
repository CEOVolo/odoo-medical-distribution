from odoo import _, api, fields, models


class CrmLead(models.Model):
    _inherit = "crm.lead"

    dn_letter_ids = fields.One2many("dn.authorization.letter", "lead_id", string="Manufacturer Letters")
    dn_letter_count = fields.Integer(string="Letters", compute="_compute_dn_letters")
    dn_letter_warning = fields.Char(string="Missing Manufacturer Letters", compute="_compute_dn_letters")
    dn_region_dealer_id = fields.Many2one("res.partner", string="Region Dealer", compute="_compute_dn_region_dealer",
                                          help="Network dealer assigned to the customer's region.")

    @api.depends("state_id", "partner_id.state_id")
    def _compute_dn_region_dealer(self):
        Partner = self.env["res.partner"].sudo()
        for lead in self:
            state = lead.state_id or lead.partner_id.state_id
            lead.dn_region_dealer_id = Partner.search(
                [("dn_is_dealer", "=", True), ("dn_region_ids", "in", state.ids)], limit=1) if state else False

    @api.depends("dn_letter_ids.state", "dn_letter_ids.manufacturer_id")
    def _compute_dn_letters(self):
        for lead in self:
            lead.dn_letter_count = len(lead.dn_letter_ids)
            waiting = lead.dn_letter_ids.filtered(lambda l: l.state != "received")
            lead.dn_letter_warning = _(
                "Manufacturer letters not received: %s", ", ".join(sorted(set(
                    "%s (%s)" % (l.manufacturer_id.name, dict(l._fields["state"].selection)[l.state])
                    for l in waiting)))) if waiting else False

    def action_dn_request_letter(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Request Manufacturer Letter"),
            "res_model": "dn.letter.request.wizard",
            "view_mode": "form",
            "target": "new",
            "context": {"default_lead_id": self.id},
        }

    def action_dn_view_letters(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Manufacturer Letters"),
            "res_model": "dn.authorization.letter",
            "view_mode": "list,form",
            "domain": [("lead_id", "=", self.id)],
            "context": {"default_lead_id": self.id},
        }
