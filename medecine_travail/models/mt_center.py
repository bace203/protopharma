from odoo import fields, models


class MtCenter(models.Model):
    _name = 'mt.center'
    _description = 'Centre médical'
    _order = 'sequence, name'

    name = fields.Char('Centre', required=True)
    code = fields.Char('Code', size=8)
    sequence = fields.Integer(default=10)
    street = fields.Char('Adresse')
    city = fields.Char('Ville')
    phone = fields.Char('Téléphone')
    color = fields.Integer('Couleur')
    active = fields.Boolean(default=True)
    doctor_ids = fields.Many2many(
        'res.users', string='Médecins affectés',
        domain=lambda self: self.env['mt.visit']._doctor_domain())
    member_count = fields.Integer('Entreprises rattachées', compute='_compute_member_count')

    def _compute_member_count(self):
        data = self.env['res.partner']._read_group(
            [('mt_center_id', 'in', self.ids), ('is_member_company', '=', True)],
            ['mt_center_id'], ['__count'])
        counts = {center.id: count for center, count in data}
        for center in self:
            center.member_count = counts.get(center.id, 0)
