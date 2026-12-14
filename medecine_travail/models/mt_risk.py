from odoo import fields, models


class MtRisk(models.Model):
    _name = 'mt.risk'
    _description = 'Risque professionnel'
    _order = 'category, name'

    name = fields.Char('Risque', required=True, translate=True)
    category = fields.Selection([
        ('physical', 'Physique'),
        ('chemical', 'Chimique'),
        ('biological', 'Biologique'),
        ('ergonomic', 'Ergonomique'),
        ('psychosocial', 'Psychosocial'),
        ('organisational', 'Organisationnel'),
    ], string='Famille', required=True, default='physical')
    periodicity_months = fields.Integer(
        'Périodicité de visite (mois)', default=12, required=True,
        help="Délai maximal entre deux visites pour un salarié exposé à ce risque.")
    reinforced = fields.Boolean(
        'Surveillance renforcée',
        help="Le risque impose une surveillance médicale renforcée (examens complémentaires).")
    description = fields.Text('Mesures de prévention')
    color = fields.Integer('Couleur')
    active = fields.Boolean(default=True)

    _sql_constraints = [
        ('periodicity_positive', 'CHECK(periodicity_months > 0)',
         'La périodicité doit être supérieure à zéro.'),
    ]
