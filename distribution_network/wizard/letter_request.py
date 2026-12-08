from odoo import _, api, fields, models


class DnLetterRequestWizard(models.TransientModel):
    _name = "dn.letter.request.wizard"
    _description = "Request Manufacturer Authorization Letter"

    lead_id = fields.Many2one("crm.lead", string="Opportunity", required=True)
    manufacturer_ids = fields.Many2many("res.partner", string="Manufacturers", required=True)
    user_id = fields.Many2one("res.users", string="Requested by", default=lambda self: self.env.user)
    note = fields.Text(string="Request",
                       default=lambda self: _("Guarantee letter / authorization letter to take part in the tender "
                                              "and supply the products to the customer."))

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        lead = self.env["crm.lead"].browse(res.get("lead_id") or self.env.context.get("default_lead_id"))
        if lead and "manufacturer_ids" in fields_list:
            makers = self._manufacturers_of(lead)
            if makers:
                res["manufacturer_ids"] = [(6, 0, makers.ids)]
        return res

    @api.model
    def _manufacturers_of(self, lead):
        """Manufacturers of the opportunity products (calculator, quotations), taken from the manufacturer field of the medical stock module if it is installed."""
        products = self.env["product.product"]
        if "deal_calc_ids" in lead._fields:
            products |= lead.deal_calc_ids.standalone_ids.product_id
        orders = lead.order_ids if "order_ids" in lead._fields else self.env["sale.order"]
        products |= orders.order_line.product_id
        field = "med_manufacturer_id"
        if field not in self.env["product.template"]._fields:
            return self.env["res.partner"]
        return products.product_tmpl_id.mapped(field)

    def action_request(self):
        self.ensure_one()
        Letter = self.env["dn.authorization.letter"]
        Agreement = self.env["dn.manufacturer.agreement"]
        products = self.env["product.product"]
        if "deal_calc_ids" in self.lead_id._fields:
            products |= self.lead_id.deal_calc_ids.standalone_ids.product_id
        tender = self.lead_id.name
        for maker in self.manufacturer_ids:
            mine = products.product_tmpl_id.filtered(
                lambda t, m=maker: "med_manufacturer_id" in t._fields and t.med_manufacturer_id == m)
            letter = Letter.create({
                "manufacturer_id": maker.id, "lead_id": self.lead_id.id, "user_id": self.user_id.id,
                "agreement_id": Agreement.search([("manufacturer_id", "=", maker.id), ("state", "!=", "expired")],
                                                 limit=1).id,
                "product_tmpl_ids": [(6, 0, mine.ids)], "note": self.note,
            })
            deadline = self.lead_id.date_deadline or fields.Date.context_today(self)
            letter.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=_("Get letter from %s", maker.display_name),
                note=_("Tender %(tender)s (%(customer)s): %(note)s", tender=tender,
                       customer=self.lead_id.partner_id.display_name or "—", note=self.note or ""),
                user_id=self.user_id.id, date_deadline=deadline,
            )
        return self.lead_id.action_dn_view_letters()
