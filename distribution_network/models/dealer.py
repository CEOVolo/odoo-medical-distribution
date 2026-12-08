from datetime import date

from odoo import _, api, fields, models

QUARTERS = [("1", "Q1"), ("2", "Q2"), ("3", "Q3"), ("4", "Q4")]


class DnDealerTier(models.Model):
    _name = "dn.dealer.tier"
    _description = "Dealer Tier"
    _order = "sequence, id"

    name = fields.Char(string="Tier", required=True)
    sequence = fields.Integer(default=10)
    discount = fields.Float(string="Discount from List Price, %", digits=(5, 2))
    pricelist_id = fields.Many2one("product.pricelist", string="Pricelist", readonly=True)
    dealer_count = fields.Integer(string="Dealers", compute="_compute_dealer_count")
    color = fields.Integer()

    def _compute_dealer_count(self):
        groups = self.env["res.partner"]._read_group([("dn_tier_id", "in", self.ids)], ["dn_tier_id"],
                                                     ["__count"])
        counts = {tier.id: count for tier, count in groups}
        for tier in self:
            tier.dealer_count = counts.get(tier.id, 0)

    def _sync_pricelist(self):
        """Tier pricelist: all products at the sales price minus the tier discount."""
        Pricelist = self.env["product.pricelist"].sudo()
        for tier in self:
            item = {"applied_on": "3_global", "compute_price": "percentage", "percent_price": tier.discount}
            if not tier.pricelist_id:
                # after the base pricelist: a partner without its own pricelist gets the first one by sequence
                tier.pricelist_id = Pricelist.create({
                    "name": _("Dealers: %s", tier.name), "item_ids": [(0, 0, item)], "sequence": 100 + tier.sequence,
                })
            else:
                tier.pricelist_id.write({"name": _("Dealers: %s", tier.name),
                                         "item_ids": [(5, 0, 0), (0, 0, item)]})
            dealers = self.env["res.partner"].sudo().search([("dn_tier_id", "=", tier.id)])
            dealers.write({"property_product_pricelist": tier.pricelist_id.id})

    @api.model
    def _dn_enable_pricelists(self):
        """Enable the "Pricelists" feature (like the checkbox in Sales settings); without it a partner's pricelist is ignored.

        Also make sure a base pricelist comes first by sequence: a partner without its own pricelist gets the
        FIRST available one, so without a base pricelist it would be "Dealers: Gold" and ordinary customers
        would get the dealer discount on every quotation.
        """
        self.env.ref("base.group_user").sudo()._apply_group(self.env.ref("product.group_product_pricelist"))
        Pricelist = self.env["product.pricelist"].sudo()
        tier_pricelists = self.sudo().search([]).pricelist_id
        base = Pricelist.search([("id", "not in", tier_pricelists.ids)], order="sequence, id", limit=1)
        if not base:
            base = Pricelist.create({"name": _("Base Pricelist"), "sequence": 1,
                                     "currency_id": self.env.company.currency_id.id})
        late = tier_pricelists.filtered(lambda p: p.sequence <= base.sequence)
        if late:
            late.write({"sequence": base.sequence + 100})
        return True

    @api.model_create_multi
    def create(self, vals_list):
        tiers = super().create(vals_list)
        tiers._sync_pricelist()
        tiers._dn_enable_pricelists()
        return tiers

    def write(self, vals):
        res = super().write(vals)
        if "discount" in vals or "name" in vals:
            self._sync_pricelist()
        return res


class ResPartner(models.Model):
    _inherit = "res.partner"

    dn_is_dealer = fields.Boolean(string="Network Dealer", index=True)
    dn_tier_id = fields.Many2one("dn.dealer.tier", string="Dealer Tier")
    dn_region_ids = fields.Many2many("res.country.state", "dn_partner_region_rel", "partner_id", "state_id",
                                       string="Dealer Regions")
    dn_manager_id = fields.Many2one("res.users", string="Network Manager")
    dn_consignment_location_id = fields.Many2one("stock.location", string="Consignment Location")
    dn_plan_ids = fields.One2many("dn.dealer.plan", "dealer_id", string="Plans")
    dn_sales_year = fields.Monetary(string="Sales This Year", compute="_compute_dn_stats",
                                      currency_field="dn_currency_id")
    dn_currency_id = fields.Many2one("res.currency", compute="_compute_dn_stats")
    dn_order_count = fields.Integer(string="Orders", compute="_compute_dn_stats")

    def _compute_dn_stats(self):
        start = date(fields.Date.context_today(self).year, 1, 1)
        Order = self.env["sale.order"].sudo()
        for partner in self:
            orders = Order.search([("partner_id", "child_of", partner.commercial_partner_id.id),
                                   ("state", "=", "sale"), ("date_order", ">=", start)]) if partner.id else Order
            partner.dn_sales_year = sum(orders.mapped("amount_untaxed"))
            partner.dn_currency_id = self.env.company.currency_id
            partner.dn_order_count = len(orders)

    def write(self, vals):
        if vals.get("dn_tier_id"):
            tier = self.env["dn.dealer.tier"].browse(vals["dn_tier_id"])
            if tier.pricelist_id:
                vals = dict(vals, property_product_pricelist=tier.pricelist_id.id)
        return super().write(vals)

    def action_dn_create_consignment(self):
        """Consignment location: our stock physically at the dealer, in its own location under "Consignment".

        "Consignment" is a separate root outside the company warehouses: the goods stay ours (internal stock,
        valuation), but warehouse shipment reservation does not see them, because they sit at the dealer, not on
        our shelf. Under a warehouse root (shipments reserve from the whole warehouse) they would be reserved
        for our own quotations.
        """
        company = self.env.company
        Location = self.env["stock.location"].sudo()
        for partner in self.filtered(lambda p: not p.dn_consignment_location_id):
            parent = Location.search([("name", "=", "Consignment"), ("location_id", "=", False),
                                      ("usage", "=", "view"), ("company_id", "=", company.id)], limit=1) \
                or Location.create({"name": "Consignment", "usage": "view", "company_id": company.id})
            partner.dn_consignment_location_id = Location.create({
                "name": partner.name, "usage": "internal", "location_id": parent.id, "company_id": company.id})
        return True

    def action_dn_view_consignment(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Consignment: %s", self.name),
            "res_model": "stock.quant",
            "view_mode": "list",
            "domain": [("location_id", "child_of", self.dn_consignment_location_id.id)],
        }

    def action_dn_view_orders(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": _("Orders: %s", self.name),
            "res_model": "sale.order",
            "view_mode": "list,form",
            "domain": [("partner_id", "child_of", self.commercial_partner_id.id)],
            "context": {"default_partner_id": self.id},
        }


class DnDealerPlan(models.Model):
    _name = "dn.dealer.plan"
    _description = "Dealer Sales Plan"
    _order = "year desc, quarter desc, dealer_id"

    dealer_id = fields.Many2one("res.partner", string="Dealer", required=True, index=True,
                                domain=[("dn_is_dealer", "=", True)])
    year = fields.Integer(string="Year", required=True, default=lambda self: fields.Date.context_today(self).year)
    quarter = fields.Selection(QUARTERS, string="Quarter", required=True,
                               default=lambda self: str((fields.Date.context_today(self).month - 1) // 3 + 1))
    currency_id = fields.Many2one("res.currency", default=lambda self: self.env.company.currency_id)
    amount_plan = fields.Monetary(string="Plan, excl. VAT")
    amount_fact = fields.Monetary(string="Actual, excl. VAT", compute="_compute_fact")
    percent = fields.Float(string="Achievement, %", digits=(5, 0), compute="_compute_fact")
    region_ids = fields.Many2many(related="dealer_id.dn_region_ids", string="Regions")
    tier_id = fields.Many2one(related="dealer_id.dn_tier_id", string="Tier", store=True)

    def _period(self):
        self.ensure_one()
        month = (int(self.quarter) - 1) * 3 + 1
        start = date(self.year, month, 1)
        end = date(self.year + 1, 1, 1) if month == 10 else date(self.year, month + 3, 1)
        return start, end

    @api.depends("dealer_id", "year", "quarter", "amount_plan")
    def _compute_fact(self):
        Order = self.env["sale.order"].sudo()
        for plan in self:
            if not (plan.dealer_id and plan.year and plan.quarter):
                plan.amount_fact = plan.percent = 0.0
                continue
            start, end = plan._period()
            orders = Order.search([("partner_id", "child_of", plan.dealer_id.commercial_partner_id.id),
                                   ("state", "=", "sale"), ("date_order", ">=", start), ("date_order", "<", end)])
            plan.amount_fact = sum(orders.mapped("amount_untaxed"))
            plan.percent = plan.amount_fact * 100.0 / plan.amount_plan if plan.amount_plan else 0.0
