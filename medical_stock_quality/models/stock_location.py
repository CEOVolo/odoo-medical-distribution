from odoo import api, fields, models

from .product import storage_summary

ZONES = [
    ("general", "General zone"),
    ("cold", "Cold room"),
    ("flammable", "Flammable"),
    ("quarantine", "Quarantine"),
]


class StockLocation(models.Model):
    _inherit = "stock.location"

    med_zone_type = fields.Selection(ZONES, string="Storage Zone",
                                       help="Sub-locations (shelves, bins) inherit the zone of their parent.")
    med_temp_min = fields.Float(string="Temp. From, °C", digits=(4, 1))
    med_temp_max = fields.Float(string="Temp. To, °C", digits=(4, 1))
    med_humidity_max = fields.Float(string="Max Humidity, %", digits=(4, 0))
    med_zone_summary = fields.Char(string="Zone Conditions", compute="_compute_med_zone_summary")
    med_last_temp = fields.Float(string="Last Temp., °C", digits=(4, 1), compute="_compute_med_last_log")
    med_last_temp_date = fields.Datetime(string="Measured On", compute="_compute_med_last_log")
    med_last_out_of_range = fields.Boolean(string="Out of Range", compute="_compute_med_last_log")

    @api.depends("med_temp_min", "med_temp_max", "med_humidity_max")
    def _compute_med_zone_summary(self):
        for loc in self:
            loc.med_zone_summary = storage_summary(loc.med_temp_min, loc.med_temp_max, loc.med_humidity_max,
                                                     False, False) or False

    def _compute_med_last_log(self):
        Log = self.env["med.temperature.log"].sudo()
        for loc in self:
            last = Log.search([("location_id", "=", loc.id)], order="date desc, id desc", limit=1) if loc.id else Log
            loc.med_last_temp = last.temperature
            loc.med_last_temp_date = last.date
            loc.med_last_out_of_range = last.out_of_range

    def _med_zone(self):
        """The zone that applies to a location: itself or the nearest ancestor with a zone type or temperature range."""
        self.ensure_one()
        loc = self
        while loc and not (loc.med_zone_type or loc.med_temp_min or loc.med_temp_max):
            loc = loc.location_id
        return loc


def storage_conflict(template, location):
    """Whether the product may be stored in the location. Returns an explanation string if not, False if it may.

    Quarantine accepts everything. Cold-chain products go only to a zone with temperature control within the
    product range. The zone range must lie inside the product range. Flammable products go only to a
    "Flammable" zone (if zones are defined).
    """
    zone = location._med_zone()
    if zone and zone.med_zone_type == "quarantine":
        return False
    low, high = template._med_storage_range()
    zone_has_range = bool(zone) and bool(zone.med_temp_min or zone.med_temp_max)
    name = template.display_name
    where = location.display_name
    if template.med_cold_chain and not zone_has_range:
        return "“%s” is a cold-chain product (%s), but “%s” has no temperature control" % (
            name, template.med_storage_summary, where)
    if zone_has_range and (low is not None or high is not None):
        too_cold = low is not None and zone.med_temp_min < low
        too_warm = high is not None and zone.med_temp_max > high
        if too_cold or too_warm:
            return "“%s” must be stored at %s, but “%s” is %s" % (
                name, template.med_storage_summary, where, zone.med_zone_summary)
    if template.med_flammable and zone and zone.med_zone_type and zone.med_zone_type != "flammable":
        return "“%s” is flammable and may go only to a “Flammable” zone, not to “%s”" % (name, where)
    return False
