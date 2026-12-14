from odoo import fields, models


class MtAccessLog(models.Model):
    """Journal immuable des accès aux dossiers médicaux (lecture seule pour tous)."""
    _name = 'mt.access.log'
    _description = 'Journal des accès aux dossiers médicaux'
    _order = 'create_date desc, id desc'

    file_id = fields.Many2one('mt.medical.file', 'Dossier', ondelete='set null', index=True)
    worker_id = fields.Many2one('mt.worker', 'Salarié', ondelete='set null', index=True)
    user_id = fields.Many2one('res.users', 'Utilisateur', required=True, index=True)
    action = fields.Selection([
        ('read', 'Consultation'),
        ('create', 'Création'),
        ('write', 'Modification'),
    ], 'Action', required=True)
    ip_address = fields.Char('Adresse IP')
    date = fields.Datetime('Date', default=fields.Datetime.now, required=True, readonly=True)
