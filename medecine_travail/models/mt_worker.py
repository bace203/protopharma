from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import UserError

APTITUDE_SELECTION = [
    ('fit', 'Apte'),
    ('fit_reserve', 'Apte avec réserves'),
    ('unfit_temp', 'Inapte temporaire'),
    ('unfit', 'Inapte définitif'),
]

SURVEILLANCE_SELECTION = [
    ('ok', 'À jour'),
    ('soon', 'À prévoir'),
    ('late', 'En retard'),
    ('none', 'Jamais vu'),
]

# Visite "à prévoir" quand l'échéance tombe dans ce délai (jours)
DUE_SOON_DAYS = 30
DEFAULT_PERIODICITY = 12


class MtWorker(models.Model):
    _name = 'mt.worker'
    _description = 'Salarié suivi'
    _inherit = ['mail.thread', 'mail.activity.mixin', 'avatar.mixin']
    _order = 'name'

    name = fields.Char('Nom et prénom', required=True, tracking=True)
    matricule = fields.Char('Matricule', copy=False, readonly=True, index=True)
    employer_id = fields.Many2one(
        'res.partner', 'Entreprise', required=True, index=True, tracking=True,
        ondelete='restrict', domain=[('is_member_company', '=', True)])
    gender = fields.Selection([('male', 'Homme'), ('female', 'Femme')], string='Sexe')
    birth_date = fields.Date('Date de naissance')
    age = fields.Integer('Âge', compute='_compute_age')
    national_id = fields.Char('N° CIN')
    cnss_number = fields.Char("N° d'assuré social (CNSS)")
    phone = fields.Char('Téléphone')
    job_title = fields.Char('Poste occupé', tracking=True)
    risk_ids = fields.Many2many('mt.risk', string='Risques professionnels', tracking=True)
    hire_date = fields.Date("Date d'embauche", default=fields.Date.context_today)
    active = fields.Boolean(default=True)

    visit_ids = fields.One2many('mt.visit', 'worker_id', 'Visites')
    visit_count = fields.Integer('Nombre de visites', compute='_compute_visit_count')
    periodicity_months = fields.Integer(
        'Périodicité (mois)', compute='_compute_periodicity', store=True,
        help="Calculée à partir du risque le plus exigeant du poste.")
    last_visit_date = fields.Date('Dernière visite', compute='_compute_surveillance', store=True)
    last_aptitude = fields.Selection(
        APTITUDE_SELECTION, 'Dernier avis', compute='_compute_surveillance', store=True)
    next_visit_date = fields.Date(
        'Prochaine échéance', compute='_compute_surveillance', store=True, index=True)
    surveillance_state = fields.Selection(
        SURVEILLANCE_SELECTION, 'Suivi', compute='_compute_surveillance_state',
        search='_search_surveillance_state')
    has_open_visit = fields.Boolean('Visite programmée', compute='_compute_has_open_visit')
    medical_file_ids = fields.One2many(
        'mt.medical.file', 'worker_id', 'Dossier médical', groups='medecine_travail.group_mt_nurse')

    _sql_constraints = [
        ('matricule_uniq', 'unique(matricule)', 'Le matricule doit être unique.'),
    ]

    @api.depends('birth_date')
    def _compute_age(self):
        today = fields.Date.context_today(self)
        for worker in self:
            worker.age = relativedelta(today, worker.birth_date).years if worker.birth_date else 0

    def _compute_visit_count(self):
        data = dict(self.env['mt.visit']._read_group(
            [('worker_id', 'in', self.ids)], ['worker_id'], ['__count']))
        for worker in self:
            worker.visit_count = data.get(worker, 0)

    @api.depends('risk_ids.periodicity_months')
    def _compute_periodicity(self):
        for worker in self:
            periods = worker.risk_ids.mapped('periodicity_months')
            worker.periodicity_months = min(periods) if periods else DEFAULT_PERIODICITY

    @api.depends('visit_ids.state', 'visit_ids.date_start', 'visit_ids.aptitude',
                 'visit_ids.next_visit_date', 'periodicity_months', 'hire_date')
    def _compute_surveillance(self):
        for worker in self:
            done = worker.visit_ids.filtered(lambda v: v.state == 'done' and v.date_start)
            last = done.sorted('date_start', reverse=True)[:1]
            if last:
                last_date = last.date_start.date()
                worker.last_visit_date = last_date
                worker.last_aptitude = last.aptitude
                worker.next_visit_date = last.next_visit_date or (
                    last_date + relativedelta(months=worker.periodicity_months))
            else:
                worker.last_visit_date = False
                worker.last_aptitude = False
                # Sans visite : la visite d'embauche est due dès l'embauche
                worker.next_visit_date = worker.hire_date or False

    @api.depends('next_visit_date', 'last_visit_date')
    def _compute_surveillance_state(self):
        today = fields.Date.context_today(self)
        for worker in self:
            worker.surveillance_state = worker._get_surveillance_state(today)

    def _get_surveillance_state(self, today):
        self.ensure_one()
        if not self.next_visit_date:
            return 'none'
        if self.next_visit_date < today:
            return 'late'
        if self.next_visit_date <= today + timedelta(days=DUE_SOON_DAYS):
            return 'soon'
        return 'ok' if self.last_visit_date else 'none'

    def _search_surveillance_state(self, operator, value):
        if operator not in ('=', '!=', 'in', 'not in'):
            raise UserError(_("Opérateur non pris en charge."))
        values = [value] if isinstance(value, str) else list(value or [])
        today = fields.Date.context_today(self)
        soon = today + timedelta(days=DUE_SOON_DAYS)
        domains = {
            'late': [('next_visit_date', '<', today)],
            'soon': [('next_visit_date', '>=', today), ('next_visit_date', '<=', soon)],
            'ok': [('next_visit_date', '>', soon), ('last_visit_date', '!=', False)],
            'none': ['|', ('next_visit_date', '=', False),
                     '&', ('next_visit_date', '>', soon), ('last_visit_date', '=', False)],
        }
        ids = set()
        for val in values:
            if val in domains:
                ids.update(self._search(domains[val]))
        if operator in ('!=', 'not in'):
            return [('id', 'not in', list(ids))]
        return [('id', 'in', list(ids))]

    def _compute_has_open_visit(self):
        open_workers = {
            worker.id for worker, in self.env['mt.visit']._read_group(
                [('worker_id', 'in', self.ids), ('state', 'in', ('to_plan', 'planned', 'in_progress'))],
                ['worker_id'])
        }
        for worker in self:
            worker.has_open_visit = worker.id in open_workers

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence'].sudo()
        for vals in vals_list:
            if not vals.get('matricule'):
                vals['matricule'] = seq.next_by_code('mt.worker')
        return super().create(vals_list)

    # ------------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------------
    def action_open_visits(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('medecine_travail.action_mt_visit')
        action['domain'] = [('worker_id', '=', self.id)]
        action['context'] = {'default_worker_id': self.id}
        return action

    def action_open_medical_file(self):
        self.ensure_one()
        if not self.env.user.has_group('medecine_travail.group_mt_nurse'):
            raise UserError(_("Le dossier médical est couvert par le secret médical : "
                              "accès réservé au personnel médical."))
        medical_file = self.env['mt.medical.file'].search([('worker_id', '=', self.id)], limit=1)
        if not medical_file:
            medical_file = self.env['mt.medical.file'].create({'worker_id': self.id})
        return {
            'type': 'ir.actions.act_window',
            'name': _('Dossier médical'),
            'res_model': 'mt.medical.file',
            'res_id': medical_file.id,
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
        }

    def action_new_visit(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': _('Nouvelle visite'),
            'res_model': 'mt.visit',
            'view_mode': 'form',
            'views': [(False, 'form')],
            'target': 'current',
            'context': {
                'default_worker_id': self.id,
                'default_visit_type': 'periodique' if self.last_visit_date else 'embauche',
            },
        }
