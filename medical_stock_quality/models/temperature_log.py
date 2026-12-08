from odoo import _, api, fields, models

from .product import fmt_temp, storage_summary


class MedTemperatureLog(models.Model):
    _name = "med.temperature.log"
    _description = "Storage zone temperature log"
    _inherit = ["mail.thread", "mail.activity.mixin"]
    _order = "date desc, id desc"
    _rec_name = "location_id"

    location_id = fields.Many2one("stock.location", string="Zone", required=True, index=True,
                                  domain=[("usage", "=", "internal")])
    date = fields.Datetime(string="Time", required=True, default=fields.Datetime.now, index=True)
    temperature = fields.Float(string="Temp., °C", digits=(4, 1), required=True)
    humidity = fields.Float(string="Humidity, %", digits=(4, 0))
    user_id = fields.Many2one("res.users", string="Recorded By", default=lambda self: self.env.user)
    source = fields.Selection([("manual", "Manual"), ("logger", "Logger")], string="Source", default="manual")
    note = fields.Char(string="Note")
    norm = fields.Char(string="Norm", compute="_compute_range", store=True)
    deviation = fields.Float(string="Deviation, °C", digits=(4, 1), compute="_compute_range", store=True)
    out_of_range = fields.Boolean(string="Out of Range", compute="_compute_range", store=True, index=True)

    @api.depends("temperature", "humidity", "location_id.med_temp_min", "location_id.med_temp_max",
                 "location_id.med_humidity_max", "location_id.location_id")
    def _compute_range(self):
        for log in self:
            zone = log.location_id._med_zone() if log.location_id else log.location_id
            low = zone.med_temp_min if zone else 0.0
            high = zone.med_temp_max if zone else 0.0
            deviation = 0.0
            if zone and (low or high):
                if log.temperature < low:
                    deviation = log.temperature - low
                elif high and log.temperature > high:
                    deviation = log.temperature - high
            humid = bool(zone) and zone.med_humidity_max and log.humidity and log.humidity > zone.med_humidity_max
            log.deviation = deviation
            log.out_of_range = bool(deviation) or bool(humid)
            log.norm = storage_summary(low, high, zone.med_humidity_max if zone else 0, False, False) or False

    @api.model_create_multi
    def create(self, vals_list):
        logs = super().create(vals_list)
        if not self.env.context.get("med_no_alert"):
            logs.filtered("out_of_range")._med_alert()
        return logs

    def _med_alert(self):
        """Deviation: task for the quality officer (assess whether the products in the zone are still fit for use)."""
        for log in self:
            company = log.location_id.company_id or self.env.company
            user = company.med_quality_user_id or self.env.ref("base.user_admin")
            log.activity_schedule(
                "mail.mail_activity_data_todo",
                summary=_("Temperature deviation: %(t)s °C — %(zone)s", t=fmt_temp(log.temperature),
                          zone=log.location_id.display_name),
                note=_("Zone norm: %(norm)s. Check the equipment and assess whether the products in the zone are still fit for use; "
                       "move lots to quarantine if needed.", norm=log.norm or "—"),
                user_id=user.id,
            )
