from odoo import _, api, fields, models
from odoo.exceptions import UserError

INITIATORS = [
    ("manufacturer", "Manufacturer"),
    ("regulator", "Regulator"),
    ("customer", "Customer complaint"),
    ("internal", "Own decision (quality)"),
]


class MedRecall(models.Model):
    _name = "med.recall"
    _description = "Lot recall"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"

    name = fields.Char(string="Number", default="New", readonly=True, copy=False)
    lot_id = fields.Many2one("stock.lot", string="Lot", required=True, tracking=True, index=True)
    product_id = fields.Many2one(related="lot_id.product_id", store=True, string="Product")
    initiator = fields.Selection(INITIATORS, string="Initiator", default="manufacturer", required=True)
    reason = fields.Text(string="Reason", required=True, tracking=True)
    date = fields.Date(string="Date", default=fields.Date.context_today, required=True)
    state = fields.Selection([
        ("draft", "New"), ("notified", "Customers notified"), ("closed", "Closed"),
    ], string="Status", default="draft", tracking=True)
    line_ids = fields.One2many("med.recall.line", "recall_id", string="Delivered To")
    customer_count = fields.Integer(string="Customers", compute="_compute_totals")
    qty_delivered = fields.Float(string="Delivered", compute="_compute_totals")
    qty_quarantined = fields.Float(string="Moved to Quarantine", readonly=True)
    company_id = fields.Many2one("res.company", default=lambda self: self.env.company)

    @api.depends("line_ids.qty", "line_ids.partner_id")
    def _compute_totals(self):
        for recall in self:
            recall.customer_count = len(recall.line_ids.mapped("partner_id"))
            recall.qty_delivered = sum(recall.line_ids.mapped("qty"))

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get("name", "New") == "New":
                vals["name"] = self.env["ir.sequence"].next_by_code("med.recall") or "New"
        return super().create(vals_list)

    def action_mark_notified(self):
        self.line_ids.write({"notified": True})
        self.write({"state": "notified"})

    def action_close(self):
        self.write({"state": "closed"})

    # ── Creation ───────────────────────────────────────────────────────────────────────────────────
    @api.model
    def _create_for_lot(self, lot, reason, initiator="manufacturer"):
        """Recall a lot: find who received it, move the remaining stock to quarantine and give salespeople tasks to notify customers."""
        lot.ensure_one()
        MoveLine = self.env["stock.move.line"].sudo()
        delivered = MoveLine.search([
            ("lot_id", "=", lot.id), ("state", "=", "done"), ("location_dest_id.usage", "=", "customer"),
        ])
        rows = {}
        for line in delivered:
            picking = line.picking_id
            order = line.move_id.sale_line_id.order_id
            partner = (picking.partner_id or order.partner_id).commercial_partner_id
            key = (partner.id, picking.id)
            row = rows.setdefault(key, {
                "partner_id": partner.id, "picking_id": picking.id or False, "sale_order_id": order.id or False,
                "user_id": (order.user_id or picking.user_id).id or False, "qty": 0.0,
                "date_done": picking.date_done or line.date,
            })
            row["qty"] += line.quantity
        recall = self.create({
            "lot_id": lot.id, "reason": reason, "initiator": initiator,
            "line_ids": [(0, 0, row) for row in rows.values()],
        })
        recall._quarantine_stock()
        for row in recall.line_ids.filtered("user_id"):
            recall.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=_("Notify %(partner)s about the recall of lot %(lot)s",
                          partner=row.partner_id.display_name, lot=lot.name),
                note=_("“%(product)s”, lot %(lot)s: delivered %(qty)s (%(picking)s). Reason: %(reason)s",
                       product=lot.product_id.display_name, lot=lot.name, qty=row.qty,
                       picking=row.picking_id.name or "—", reason=reason),
                user_id=row.user_id.id,
            )
        return recall

    def _quarantine_stock(self):
        """Move the remaining lot stock into the quarantine of its own warehouse (reservations on it are released)."""
        Location = self.env["stock.location"].sudo()
        for recall in self:
            zones = Location.search([
                ("med_zone_type", "=", "quarantine"), ("usage", "=", "internal"),
                ("company_id", "in", [recall.company_id.id, False]),
            ])
            if not zones:
                continue
            quants = self.env["stock.quant"].sudo().search([
                ("lot_id", "=", recall.lot_id.id), ("location_id.usage", "=", "internal"),
                ("location_id", "child_of", self.env["stock.warehouse"].sudo().search(
                    [("company_id", "=", recall.company_id.id)]).view_location_id.ids),
                ("location_id", "not in", Location.search([("id", "child_of", zones.ids)]).ids), ("quantity", ">", 0),
            ])
            if not quants:
                continue
            reserved = self.env["stock.move.line"].sudo().search([
                ("lot_id", "=", recall.lot_id.id), ("state", "not in", ("done", "cancel")),
                ("location_id", "in", quants.location_id.ids),
            ])
            reserved.move_id._do_unreserve()
            recall.qty_quarantined = sum(quants.mapped("quantity"))
            for warehouse in quants.warehouse_id:
                quarantine = zones.filtered(lambda z, w=warehouse: z.warehouse_id == w)[:1] or zones[:1]
                quants.filtered(lambda q, w=warehouse: q.warehouse_id == w).with_context(
                    med_skip_checks=True).move_quants(location_dest_id=quarantine,
                                                      message=_("Recall %s") % recall.name)


class MedRecallLine(models.Model):
    _name = "med.recall.line"
    _description = "Lot recall: customer"
    _order = "recall_id, date_done desc, id"

    recall_id = fields.Many2one("med.recall", required=True, ondelete="cascade", index=True)
    partner_id = fields.Many2one("res.partner", string="Customer")
    picking_id = fields.Many2one("stock.picking", string="Delivery")
    sale_order_id = fields.Many2one("sale.order", string="Order")
    user_id = fields.Many2one("res.users", string="Salesperson")
    qty = fields.Float(string="Quantity")
    date_done = fields.Datetime(string="Delivered On")
    notified = fields.Boolean(string="Notified")


class MedRecallWizard(models.TransientModel):
    _name = "med.recall.wizard"
    _description = "Recall lot"

    lot_id = fields.Many2one("stock.lot", string="Lot", required=True)
    initiator = fields.Selection(INITIATORS, string="Initiator", default="manufacturer", required=True)
    reason = fields.Text(string="Reason", required=True)

    def action_confirm(self):
        self.ensure_one()
        if not self.reason.strip():
            raise UserError(_("Please enter the recall reason."))
        recall = self.env["med.recall"]._create_for_lot(self.lot_id, self.reason, self.initiator)
        return {
            "type": "ir.actions.act_window",
            "res_model": "med.recall",
            "res_id": recall.id,
            "view_mode": "form",
            "target": "current",
        }
