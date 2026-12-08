from odoo import _, models
from odoo.exceptions import UserError

from .stock_location import storage_conflict


class StockPicking(models.Model):
    _inherit = "stock.picking"

    def _med_validation_problems(self):
        """What blocks validation: a product going to an incompatible storage zone, or a lot with too little shelf life left."""
        problems = []
        for picking in self:
            lines = picking.move_line_ids | picking.move_ids.move_line_ids
            for line in lines.filtered(lambda l: l.quantity and l.product_id):
                template = line.product_id.product_tmpl_id
                if line.location_dest_id.usage == "internal":
                    conflict = storage_conflict(template, line.location_dest_id)
                    if conflict:
                        problems.append(conflict)
                need = line.move_id._med_required_pct() if line.move_id else 0
                if need and line.lot_id and line.location_dest_id.usage != "internal":
                    have = line.lot_id._med_residual_pct()
                    if have < need:
                        problems.append(_(
                            "lot %(lot)s of “%(product)s”: residual shelf life %(have)d %% is below the required %(need)d %%",
                            lot=line.lot_id.name, product=template.display_name, have=have, need=need))
        return list(dict.fromkeys(problems))

    def button_validate(self):
        if not self.env.context.get("med_skip_checks"):
            problems = self._med_validation_problems()
            if problems:
                raise UserError(_("Cannot validate:\n• %s") % "\n• ".join(problems))
        return super().button_validate()
