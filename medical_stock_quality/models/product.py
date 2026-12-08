from odoo import api, fields, models

MED_KINDS = [
    ("device", "Medical Device"),
    ("ivd", "In Vitro Diagnostic Device"),
    ("ppe", "Personal Protective Equipment"),
    ("disinfectant", "Disinfectant"),
    ("medicine", "Medicinal Product"),
    ("hygiene", "Hygiene Product"),
    ("other", "Other"),
]
RISK_CLASSES = [
    ("i", "I"), ("is", "Is (sterile)"), ("im", "Im (measuring function)"),
    ("iia", "IIa"), ("iib", "IIb"), ("iii", "III"),
    ("ivd_a", "IVD — List A"), ("ivd_b", "IVD — List B"), ("ivd_self", "IVD — self-testing"),
    ("ivd_other", "IVD — other"),
]
COLD_CHAIN_MAX = 8.0  # an upper limit of +8 °C or below means cold chain


def fmt_temp(value):
    return ("%+.0f" % value) if float(value).is_integer() else ("%+.1f" % value)


def storage_summary(t_min, t_max, humidity, light, flammable):
    parts = []
    if t_min or t_max:
        if t_min and t_max:
            parts.append("%s…%s °C" % (fmt_temp(t_min), fmt_temp(t_max)))
        elif t_max:
            parts.append("not above %s °C" % fmt_temp(t_max))
        else:
            parts.append("not below %s °C" % fmt_temp(t_min))
    if humidity:
        parts.append("humidity ≤ %d %%" % humidity)
    if light:
        parts.append("protect from light")
    if flammable:
        parts.append("flammable")
    return " · ".join(parts)


class ProductTemplate(models.Model):
    _inherit = "product.template"

    med_kind = fields.Selection(MED_KINDS, string="Medical Product Kind")
    med_risk_class = fields.Selection(RISK_CLASSES, string="Risk Class")
    med_manufacturer_id = fields.Many2one("res.partner", string="Manufacturer")
    med_country_id = fields.Many2one("res.country", string="Country of Manufacture")
    med_sterile = fields.Boolean(string="Sterile")
    med_temp_min = fields.Float(string="Storage Temp. From, °C", digits=(4, 1))
    med_temp_max = fields.Float(string="Storage Temp. To, °C", digits=(4, 1))
    med_humidity_max = fields.Float(string="Max Humidity, %", digits=(4, 0))
    med_protect_light = fields.Boolean(string="Protect from Light")
    med_flammable = fields.Boolean(string="Flammable")
    med_cold_chain = fields.Boolean(
        string="Cold Chain", compute="_compute_med_storage", store=True,
        help="Upper storage limit of +8 °C or below: cold storage only, transport with a coolant.",
    )
    med_storage_summary = fields.Char(string="Storage Conditions", compute="_compute_med_storage", store=True)
    med_min_residual_pct = fields.Integer(
        string="Min. Residual Shelf Life on Delivery, %",
        help="Deliver only lots that still have at least this share of their shelf life left. 0 - use the "
             "order or company setting.",
    )
    med_document_ids = fields.One2many("med.product.document", "product_tmpl_id", string="Product Documents")
    med_document_state = fields.Selection([
        ("missing", "No documents"), ("valid", "Valid"), ("expiring", "Expiring"), ("expired", "Expired"),
    ], string="Document Status", compute="_compute_med_document_state", store=True)

    @api.depends("med_temp_min", "med_temp_max", "med_humidity_max", "med_protect_light", "med_flammable")
    def _compute_med_storage(self):
        for product in self:
            product.med_cold_chain = bool(product.med_temp_max) and product.med_temp_max <= COLD_CHAIN_MAX
            product.med_storage_summary = storage_summary(
                product.med_temp_min, product.med_temp_max, product.med_humidity_max,
                product.med_protect_light, product.med_flammable) or False

    @api.depends("med_document_ids.state", "med_document_ids.active")
    def _compute_med_document_state(self):
        rank = {"expired": 3, "expiring": 2, "valid": 1}
        for product in self:
            states = product.med_document_ids.filtered("active").mapped("state")
            product.med_document_state = max(states, key=lambda s: rank.get(s, 0)) if states else "missing"

    def _med_storage_range(self):
        """(from, to) for checks; None means the limit is not set."""
        self.ensure_one()
        low = self.med_temp_min if (self.med_temp_min or self.med_temp_max) else None
        high = self.med_temp_max if self.med_temp_max else None
        return low, high
