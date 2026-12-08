from datetime import timedelta

from odoo import api, fields, models

DOC_TYPES = [
    ("declaration", "Declaration of Conformity"),
    ("certificate", "Certificate of Conformity"),
    ("registration", "Registration Certificate"),
    ("sanitary", "Safety / Hygiene Assessment"),
    ("iso", "Manufacturer ISO 13485 / GMP Certificate"),
    ("instruction", "Instructions for Use"),
    ("test_report", "Test Report"),
    ("other", "Other"),
]
EXPIRING_DAYS = 30


class MedProductDocument(models.Model):
    _name = "med.product.document"
    _description = "Medical product document"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "product_tmpl_id, date_expiry, id"

    product_tmpl_id = fields.Many2one("product.template", string="Product", required=True, ondelete="cascade",
                                      index=True, tracking=True)
    doc_type = fields.Selection(DOC_TYPES, string="Document Type", required=True, default="declaration",
                                tracking=True)
    name = fields.Char(string="Number", required=True, tracking=True)
    issuer = fields.Char(string="Issued By")
    date_issue = fields.Date(string="Issue Date")
    date_expiry = fields.Date(string="Valid Until", tracking=True)
    no_expiry = fields.Boolean(string="No Expiry")
    file = fields.Binary(string="File", attachment=True)
    file_name = fields.Char(string="File Name")
    note = fields.Text(string="Note")
    active = fields.Boolean(default=True)
    state = fields.Selection([
        ("valid", "Valid"), ("expiring", "Expiring"), ("expired", "Expired"),
    ], string="Status", compute="_compute_state", store=True, tracking=True)
    days_left = fields.Integer(string="Days Left", compute="_compute_days_left")
    reminded = fields.Boolean(string="Reminded", copy=False)

    @api.depends("date_expiry", "no_expiry")
    def _compute_state(self):
        today = fields.Date.context_today(self)
        for doc in self:
            if doc.no_expiry or not doc.date_expiry:
                doc.state = "valid"
            elif doc.date_expiry < today:
                doc.state = "expired"
            elif doc.date_expiry <= today + timedelta(days=EXPIRING_DAYS):
                doc.state = "expiring"
            else:
                doc.state = "valid"

    @api.depends("date_expiry", "no_expiry")
    def _compute_days_left(self):
        today = fields.Date.context_today(self)
        for doc in self:
            doc.days_left = (doc.date_expiry - today).days if doc.date_expiry and not doc.no_expiry else 0

    def write(self, vals):
        if "date_expiry" in vals or "no_expiry" in vals:
            vals = dict(vals, reminded=False)  # a replacement document needs a new reminder
        return super().write(vals)

    @api.model
    def _cron_refresh(self):
        """Daily: document status changes with the date; 30 days before expiry the responsible user gets a task."""
        docs = self.search([("no_expiry", "=", False), ("date_expiry", "!=", False)])
        self.env.add_to_compute(self._fields["state"], docs)  # the stored compute depends on today's date, so recompute it
        docs.flush_recordset(["state"])
        todo = self.env.ref("mail.mail_activity_data_todo", raise_if_not_found=False)
        for doc in docs.filtered(lambda d: d.state in ("expiring", "expired") and not d.reminded):
            user = (doc.product_tmpl_id.responsible_id if "responsible_id" in doc.product_tmpl_id._fields else False) \
                or doc.product_tmpl_id.company_id.med_quality_user_id or self.env.company.med_quality_user_id \
                or self.env.ref("base.user_admin")
            doc.activity_schedule(
                activity_type_id=todo.id if todo else False,
                summary="Document expiring: %s" % doc.display_name,
                note="“%s”: %s No. %s is valid until %s. Request a new one from the manufacturer, otherwise the product cannot be offered in tenders." % (
                    doc.product_tmpl_id.display_name, dict(DOC_TYPES)[doc.doc_type], doc.name,
                    doc.date_expiry.strftime("%d.%m.%Y")),
                user_id=user.id,
                date_deadline=min(doc.date_expiry, fields.Date.context_today(self) + timedelta(days=7)),
            )
            doc.reminded = True
        return True

    @api.depends("doc_type", "name")
    def _compute_display_name(self):
        types = dict(DOC_TYPES)
        for doc in self:
            doc.display_name = "%s No. %s" % (types.get(doc.doc_type, ""), doc.name or "")
