from odoo import fields, models


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    mt_contribution_rate = fields.Float(
        'Cotisation annuelle par salarié (DT)',
        config_parameter='medecine_travail.contribution_rate', default=35.0)
