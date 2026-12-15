from odoo import api, fields, models


class ResPartner(models.Model):
    _inherit = 'res.partner'

    is_member_company = fields.Boolean('Entreprise adhérente', index=True)
    member_code = fields.Char("N° d'adhérent", copy=False, readonly=True, index=True)
    cnss_number = fields.Char("N° d'affiliation CNSS", help="Numéro d'affiliation de l'employeur à la CNSS.")
    activity_sector = fields.Selection([
        ('industry', 'Industrie'),
        ('textile', 'Textile & habillement'),
        ('agrifood', 'Agroalimentaire'),
        ('construction', 'BTP'),
        ('tourism', 'Tourisme & hôtellerie'),
        ('health', 'Santé'),
        ('transport', 'Transport & logistique'),
        ('trade', 'Commerce'),
        ('services', 'Services'),
    ], string="Secteur d'activité")
    mt_risk_level = fields.Selection([
        ('low', 'Faible'),
        ('medium', 'Moyen'),
        ('high', 'Élevé'),
    ], string='Niveau de risque', default='medium')
    membership_date = fields.Date("Date d'adhésion")
    membership_state = fields.Selection([
        ('active', 'Active'),
        ('suspended', 'Suspendue'),
        ('terminated', 'Résiliée'),
    ], string='Adhésion', default='active', tracking=True)
    mt_center_id = fields.Many2one('mt.center', 'Centre de rattachement')
    mt_doctor_id = fields.Many2one(
        'res.users', 'Médecin référent',
        domain=lambda self: self.env['mt.visit']._doctor_domain())
    mt_worker_ids = fields.One2many('mt.worker', 'employer_id', 'Salariés suivis')
    mt_worker_count = fields.Integer('Salariés', compute='_compute_mt_stats')
    mt_overdue_count = fields.Integer('Visites en retard', compute='_compute_mt_stats')
    mt_visit_count = fields.Integer('Visites', compute='_compute_mt_stats')
    mt_contribution_ids = fields.One2many('mt.contribution', 'employer_id', 'Cotisations')
    mt_contribution_due = fields.Monetary(
        'Cotisations impayées', compute='_compute_mt_stats', currency_field='mt_currency_id')
    mt_currency_id = fields.Many2one('res.currency', compute='_compute_mt_currency')

    def _compute_mt_currency(self):
        currency = self.env['mt.contribution']._default_currency()
        for partner in self:
            partner.mt_currency_id = currency

    def _compute_mt_stats(self):
        members = self.filtered('is_member_company')
        (self - members).update({
            'mt_worker_count': 0, 'mt_overdue_count': 0,
            'mt_visit_count': 0, 'mt_contribution_due': 0.0,
        })
        if not members:
            return
        Worker = self.env['mt.worker']
        workers = dict(Worker._read_group(
            [('employer_id', 'in', members.ids)], ['employer_id'], ['__count']))
        overdue = dict(Worker._read_group(
            [('employer_id', 'in', members.ids), ('surveillance_state', '=', 'late')],
            ['employer_id'], ['__count']))
        visits = dict(self.env['mt.visit']._read_group(
            [('employer_id', 'in', members.ids)], ['employer_id'], ['__count']))
        dues = dict(self.env['mt.contribution']._read_group(
            [('employer_id', 'in', members.ids), ('state', '=', 'called')],
            ['employer_id'], ['amount:sum']))
        for partner in members:
            partner.mt_worker_count = workers.get(partner, 0)
            partner.mt_overdue_count = overdue.get(partner, 0)
            partner.mt_visit_count = visits.get(partner, 0)
            partner.mt_contribution_due = dues.get(partner, 0.0)

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            if vals.get('is_member_company') and not vals.get('member_code'):
                vals['member_code'] = self.env['ir.sequence'].sudo().next_by_code('mt.member')
                vals.setdefault('is_company', True)
                vals.setdefault('membership_date', fields.Date.context_today(self))
        return super().create(vals_list)

    def write(self, vals):
        res = super().write(vals)
        if vals.get('is_member_company'):
            for partner in self.filtered(lambda p: not p.member_code):
                partner.member_code = self.env['ir.sequence'].sudo().next_by_code('mt.member')
        return res

    def action_mt_open_workers(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('medecine_travail.action_mt_worker')
        action['domain'] = [('employer_id', '=', self.id)]
        action['context'] = {'default_employer_id': self.id}
        return action

    def action_mt_open_overdue(self):
        action = self.action_mt_open_workers()
        action['context'] = dict(action['context'], search_default_filter_late=1)
        return action

    def action_mt_open_visits(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('medecine_travail.action_mt_visit')
        action['domain'] = [('employer_id', '=', self.id)]
        action['context'] = {}
        return action

    def action_mt_open_contributions(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('medecine_travail.action_mt_contribution')
        action['domain'] = [('employer_id', '=', self.id)]
        action['context'] = {'default_employer_id': self.id}
        return action
