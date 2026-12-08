from datetime import timedelta

from odoo import _, api, fields, models

EXPIRING_DAYS = 60


class DnManufacturerAgreement(models.Model):
    _name = "dn.manufacturer.agreement"
    _description = "Manufacturer Agreement"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_end, id"

    name = fields.Char(string="Agreement Number", required=True, tracking=True)
    manufacturer_id = fields.Many2one("res.partner", string="Manufacturer", required=True, tracking=True, index=True)
    agreement_type = fields.Selection([
        ("distribution", "Distribution"), ("dealer", "Dealer"), ("supply", "Supply"),
    ], string="Type", default="distribution", required=True)
    exclusive = fields.Boolean(string="Exclusive", tracking=True)
    territory = fields.Selection([("all", "All regions"), ("regions", "Selected regions")], string="Territory",
                                 default="all", required=True)
    region_ids = fields.Many2many("res.country.state", string="Regions")
    brand = fields.Char(string="Brands / Product Lines")
    product_tmpl_ids = fields.Many2many("product.template", string="Products")
    date_start = fields.Date(string="Valid From")
    date_end = fields.Date(string="Valid Until", tracking=True)
    file = fields.Binary(string="Agreement", attachment=True)
    file_name = fields.Char()
    note = fields.Text(string="Note")
    user_id = fields.Many2one("res.users", string="Responsible", default=lambda self: self.env.user)
    state = fields.Selection([
        ("active", "Active"), ("expiring", "Expiring"), ("expired", "Expired"),
    ], string="Status", compute="_compute_state", store=True, tracking=True)
    reminded = fields.Boolean(copy=False)
    letter_ids = fields.One2many("dn.authorization.letter", "agreement_id", string="Authorization Letters")

    @api.depends("date_end")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for agreement in self:
            if not agreement.date_end:
                agreement.state = "active"
            elif agreement.date_end < today:
                agreement.state = "expired"
            elif agreement.date_end <= today + timedelta(days=EXPIRING_DAYS):
                agreement.state = "expiring"
            else:
                agreement.state = "active"

    def write(self, vals):
        if "date_end" in vals:
            vals = dict(vals, reminded=False)
        return super().write(vals)


class DnAuthorizationLetter(models.Model):
    _name = "dn.authorization.letter"
    _description = "Manufacturer Authorization Letter for a Tender"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date_requested desc, id desc"

    name = fields.Char(string="Number / Ref.", default=lambda self: _("New"), tracking=True)
    manufacturer_id = fields.Many2one("res.partner", string="Manufacturer", required=True, tracking=True, index=True)
    agreement_id = fields.Many2one("dn.manufacturer.agreement", string="Agreement",
                                   domain="[('manufacturer_id', '=', manufacturer_id)]")
    lead_id = fields.Many2one("crm.lead", string="Opportunity", index=True, ondelete="cascade", tracking=True)
    customer_id = fields.Many2one(related="lead_id.partner_id", string="Customer", store=True)
    product_tmpl_ids = fields.Many2many("product.template", string="Products")
    date_requested = fields.Date(string="Requested On", default=fields.Date.context_today)
    date_received = fields.Date(string="Received On", tracking=True)
    date_valid_until = fields.Date(string="Valid Until", tracking=True)
    state = fields.Selection([
        ("requested", "Requested"), ("received", "Received"), ("expired", "Expired"), ("declined", "Declined"),
    ], string="Status", default="requested", required=True, tracking=True)
    file = fields.Binary(string="Letter", attachment=True)
    file_name = fields.Char()
    note = fields.Text(string="Note")
    user_id = fields.Many2one("res.users", string="Responsible", default=lambda self: self.env.user)

    @api.onchange("manufacturer_id")
    def _onchange_manufacturer_id(self):
        if self.manufacturer_id and not self.agreement_id:
            self.agreement_id = self.env["dn.manufacturer.agreement"].search(
                [("manufacturer_id", "=", self.manufacturer_id.id), ("state", "!=", "expired")], limit=1)

    def action_mark_received(self):
        for letter in self:
            letter.write({"state": "received", "date_received": letter.date_received or fields.Date.context_today(self)})
            letter.activity_feedback(["mail.mail_activity_data_todo"], feedback=_("Letter received"))

    def action_decline(self):
        self.write({"state": "declined"})

    @api.model
    def _cron_refresh(self):
        """Daily: received letters past their validity date become "Expired"; expiring agreements create activities."""
        today = fields.Date.context_today(self)
        self.search([("state", "=", "received"), ("date_valid_until", "<", today)]).write({"state": "expired"})
        Agreement = self.env["dn.manufacturer.agreement"]
        agreements = Agreement.search([("date_end", "!=", False)])
        self.env.add_to_compute(Agreement._fields["state"], agreements)
        agreements.flush_recordset(["state"])
        for agreement in agreements.filtered(lambda a: a.state in ("expiring", "expired") and not a.reminded):
            agreement.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=_("Manufacturer agreement expiring: %s", agreement.manufacturer_id.display_name),
                note=_("%(name)s is valid until %(date)s. Renew the agreement, otherwise authorization letters for "
                       "tenders will not be issued.", name=agreement.name, date=agreement.date_end.strftime("%d.%m.%Y")),
                user_id=agreement.user_id.id or self.env.uid,
            )
            agreement.reminded = True
        return True
