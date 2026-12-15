from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError

DEMO_MODULE = 'medecine_travail_demo'


class ResConfigSettings(models.TransientModel):
    _inherit = 'res.config.settings'

    mt_contribution_rate = fields.Float(
        'Cotisation annuelle par salarié (DT)',
        config_parameter='medecine_travail.contribution_rate', default=35.0)
    mt_demo_state = fields.Selection([
        ('missing', 'Module introuvable'),
        ('available', 'Non chargées'),
        ('installed', 'Chargées'),
    ], 'Données de démonstration', compute='_compute_mt_demo_state')

    @api.depends('company_id')
    def _compute_mt_demo_state(self):
        module = self.env['ir.module.module'].sudo().search([('name', '=', DEMO_MODULE)], limit=1)
        state = 'missing' if not module else ('installed' if module.state == 'installed' else 'available')
        for settings in self:
            settings.mt_demo_state = state

    def action_mt_load_demo(self):
        """Installe le module de démonstration, qui crée des données fictives :
        centres, médecins, entreprises, salariés, visites et cotisations."""
        if not self.env.user.has_group('base.group_system'):
            raise AccessError(_("Seul un administrateur peut charger les données de démonstration."))
        Module = self.env['ir.module.module']
        module = Module.search([('name', '=', DEMO_MODULE)], limit=1)
        if not module:
            Module.update_list()
            module = Module.search([('name', '=', DEMO_MODULE)], limit=1)
        if not module or module.state == 'uninstallable':
            raise UserError(_(
                "Le module « %s » est introuvable. Vérifiez qu'il est présent dans le chemin des modules "
                "(addons_path) du serveur.", DEMO_MODULE))
        if module.state == 'installed':
            return {
                'type': 'ir.actions.client',
                'tag': 'display_notification',
                'params': {
                    'type': 'info',
                    'message': _("Les données de démonstration sont déjà chargées."),
                    'next': {'type': 'ir.actions.client', 'tag': 'reload'},
                },
            }
        return module.button_immediate_install()
