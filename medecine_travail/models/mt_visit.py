from datetime import timedelta

from dateutil.relativedelta import relativedelta

from odoo import _, api, fields, models
from odoo.exceptions import AccessError, UserError, ValidationError

from .mt_worker import APTITUDE_SELECTION

VISIT_TYPES = [
    ('embauche', "Visite d'embauche"),
    ('periodique', 'Visite périodique'),
    ('reprise', 'Visite de reprise'),
    ('pre_reprise', 'Visite de pré-reprise'),
    ('demande', 'Visite à la demande'),
]
VISIT_STATES = [
    ('to_plan', 'À planifier'),
    ('planned', 'Planifiée'),
    ('in_progress', 'En cours'),
    ('done', 'Terminée'),
    ('absent', 'Absent'),
    ('cancelled', 'Annulée'),
]
OPEN_STATES = ('to_plan', 'planned', 'in_progress')
BUSY_STATES = ('planned', 'in_progress', 'done')
MEDICAL_GROUP = 'medecine_travail.group_mt_nurse'
DOCTOR_GROUP = 'medecine_travail.group_mt_doctor'
# Plage horaire affichée par le planning (heure locale)
PLANNING_HOURS = (8, 17)
PLANNING_BREAK = (12, 13)


class MtVisit(models.Model):
    _name = 'mt.visit'
    _description = 'Visite médicale'
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'
    _rec_names_search = ['name', 'worker_id']

    name = fields.Char('Référence', default='/', copy=False, readonly=True)
    worker_id = fields.Many2one(
        'mt.worker', 'Salarié', required=True, index=True, tracking=True, ondelete='restrict')
    employer_id = fields.Many2one(
        related='worker_id.employer_id', store=True, index=True, string='Entreprise')
    job_title = fields.Char(related='worker_id.job_title', string='Poste')
    risk_ids = fields.Many2many(related='worker_id.risk_ids', string='Risques')
    visit_type = fields.Selection(
        VISIT_TYPES, 'Type de visite', required=True, default='periodique', tracking=True)
    doctor_id = fields.Many2one(
        'res.users', 'Médecin', tracking=True, index=True,
        domain=lambda self: self._doctor_domain())
    center_id = fields.Many2one('mt.center', 'Centre', tracking=True)
    date_start = fields.Datetime('Date et heure', tracking=True, index=True)
    duration = fields.Float('Durée (h)', default=0.5)
    date_end = fields.Datetime('Fin', compute='_compute_date_end', store=True)
    state = fields.Selection(
        VISIT_STATES, 'Statut', default='to_plan', required=True, tracking=True,
        group_expand='_group_expand_states')
    due_date = fields.Date('Échéance', help="Date limite à laquelle la visite doit avoir lieu.")
    reason = fields.Char('Motif')
    is_doctor = fields.Boolean(compute='_compute_is_doctor')

    # Conclusion transmise à l'employeur (non couverte par le secret médical)
    aptitude = fields.Selection(APTITUDE_SELECTION, "Avis d'aptitude", tracking=True)
    restrictions = fields.Text('Réserves / aménagement de poste')
    next_visit_date = fields.Date('Prochaine visite')

    # Données médicales : lecture et écriture réservées au personnel médical
    weight = fields.Float('Poids (kg)', groups=MEDICAL_GROUP)
    height = fields.Float('Taille (cm)', groups=MEDICAL_GROUP)
    bmi = fields.Float('IMC', compute='_compute_bmi', store=True, digits=(4, 1), groups=MEDICAL_GROUP)
    bp_systolic = fields.Integer('TA systolique', groups=MEDICAL_GROUP)
    bp_diastolic = fields.Integer('TA diastolique', groups=MEDICAL_GROUP)
    heart_rate = fields.Integer('Pouls (bpm)', groups=MEDICAL_GROUP)
    visual_acuity = fields.Char('Acuité visuelle', groups=MEDICAL_GROUP)
    hearing = fields.Selection(
        [('normal', 'Normale'), ('mild', 'Baisse légère'), ('deficit', 'Déficit')],
        'Audition', groups=MEDICAL_GROUP)
    clinical_exam = fields.Html('Examen clinique', groups=MEDICAL_GROUP, sanitize=True)
    medical_conclusion = fields.Text('Conclusion médicale', groups=MEDICAL_GROUP)

    color = fields.Integer(compute='_compute_color')

    # ------------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------------
    @api.model
    def _doctor_domain(self):
        group = self.env.ref(DOCTOR_GROUP, raise_if_not_found=False)
        if not group:
            return [('id', '=', 0)]
        # Le compte administrateur a tous les droits mais n'est pas un praticien :
        # il n'apparaît pas dans les listes de médecins.
        admin = self.env.ref('base.user_admin', raise_if_not_found=False)
        return [('groups_id', 'in', group.ids), ('id', 'not in', admin.ids if admin else [])]

    @api.model
    def _get_doctors(self):
        return self.env['res.users'].search(self._doctor_domain() + [('share', '=', False)], order='name')

    def _group_expand_states(self, states, domain):
        return [key for key, _label in VISIT_STATES if key not in ('cancelled',)]

    # ------------------------------------------------------------------
    # Computes
    # ------------------------------------------------------------------
    @api.depends('date_start', 'duration')
    def _compute_date_end(self):
        for visit in self:
            visit.date_end = visit.date_start and visit.date_start + timedelta(hours=visit.duration or 0.5)

    @api.depends('weight', 'height')
    def _compute_bmi(self):
        for visit in self:
            if visit.weight and visit.height:
                visit.bmi = round(visit.weight / ((visit.height / 100.0) ** 2), 1)
            else:
                visit.bmi = 0.0

    @api.depends_context('uid')
    def _compute_is_doctor(self):
        is_doctor = self.env.user.has_group(DOCTOR_GROUP)
        for visit in self:
            visit.is_doctor = is_doctor

    def _compute_color(self):
        colors = {'embauche': 4, 'periodique': 10, 'reprise': 2, 'pre_reprise': 6, 'demande': 7}
        for visit in self:
            visit.color = colors.get(visit.visit_type, 0)

    # ------------------------------------------------------------------
    # Constraints
    # ------------------------------------------------------------------
    @api.constrains('doctor_id', 'date_start', 'duration', 'state')
    def _check_doctor_availability(self):
        for visit in self:
            if not (visit.doctor_id and visit.date_start) or visit.state not in BUSY_STATES:
                continue
            overlap = self.search([
                ('id', '!=', visit.id),
                ('doctor_id', '=', visit.doctor_id.id),
                ('state', 'in', BUSY_STATES),
                ('date_start', '<', visit.date_end),
                ('date_end', '>', visit.date_start),
            ], limit=1)
            if overlap:
                local = fields.Datetime.context_timestamp(self, overlap.date_start)
                raise ValidationError(_(
                    "%(doctor)s a déjà une visite à ce moment-là (%(other)s – %(worker)s, %(time)s).",
                    doctor=visit.doctor_id.name, other=overlap.name,
                    worker=overlap.worker_id.name, time=local.strftime('%d/%m/%Y %H:%M')))

    @api.constrains('duration')
    def _check_duration(self):
        for visit in self:
            if visit.duration <= 0 or visit.duration > 8:
                raise ValidationError(_("La durée d'une visite doit être comprise entre 0 et 8 heures."))

    # ------------------------------------------------------------------
    # CRUD
    # ------------------------------------------------------------------
    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence'].sudo()
        workers = self.env['mt.worker'].browse([v['worker_id'] for v in vals_list if v.get('worker_id')])
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = seq.next_by_code('mt.visit') or '/'
            worker = workers.filtered(lambda w: w.id == vals.get('worker_id'))
            if worker:
                if 'doctor_id' not in vals and worker.employer_id.mt_doctor_id:
                    vals['doctor_id'] = worker.employer_id.mt_doctor_id.id
                if 'center_id' not in vals and worker.employer_id.mt_center_id:
                    vals['center_id'] = worker.employer_id.mt_center_id.id
            if vals.get('date_start') and vals.get('state', 'to_plan') == 'to_plan':
                vals['state'] = 'planned'
        self._check_aptitude_rights(vals_list)
        return super().create(vals_list)

    def write(self, vals):
        self._check_aptitude_rights([vals])
        if vals.get('date_start') and 'state' not in vals:
            to_plan = self.filtered(lambda v: v.state == 'to_plan')
            if to_plan and to_plan != self:
                (self - to_plan).write(vals)
                return to_plan.write(dict(vals, state='planned'))
            if to_plan:
                vals = dict(vals, state='planned')
        return super().write(vals)

    def _check_aptitude_rights(self, vals_list):
        if self.env.su or self.env.user.has_group(DOCTOR_GROUP):
            return
        if any(vals.get('aptitude') for vals in vals_list):
            raise AccessError(_("Seul un médecin du travail peut rendre un avis d'aptitude."))

    @api.ondelete(at_uninstall=False)
    def _unlink_except_done(self):
        if any(visit.state == 'done' for visit in self):
            raise UserError(_("Une visite terminée ne peut pas être supprimée : elle fait partie du dossier du salarié."))

    @api.onchange('worker_id')
    def _onchange_worker_id(self):
        employer = self.worker_id.employer_id
        if employer.mt_doctor_id and not self.doctor_id:
            self.doctor_id = employer.mt_doctor_id
        if employer.mt_center_id and not self.center_id:
            self.center_id = employer.mt_center_id
        if self.worker_id and not self.worker_id.last_visit_date and self.state == 'to_plan':
            self.visit_type = 'embauche'

    @api.onchange('aptitude', 'date_start')
    def _onchange_aptitude(self):
        if self.aptitude and self.date_start and not self.next_visit_date:
            months = self.worker_id.periodicity_months or 12
            if self.aptitude == 'unfit_temp':
                months = 1
            self.next_visit_date = self.date_start.date() + relativedelta(months=months)

    # ------------------------------------------------------------------
    # Workflow
    # ------------------------------------------------------------------
    def action_plan(self):
        for visit in self:
            if not visit.date_start:
                raise UserError(_("Indiquez la date et l'heure de la visite %s avant de la planifier.", visit.name))
            if not visit.doctor_id:
                raise UserError(_("Indiquez le médecin de la visite %s avant de la planifier.", visit.name))
        self.write({'state': 'planned'})

    def action_start(self):
        if any(visit.state != 'planned' for visit in self):
            raise UserError(_("Seule une visite planifiée peut être démarrée."))
        vals = {'state': 'in_progress'}
        if self.env.user.has_group(DOCTOR_GROUP):
            for visit in self.filtered(lambda v: not v.doctor_id):
                visit.doctor_id = self.env.user
        self.write(vals)

    def action_done(self):
        if not self.env.user.has_group(DOCTOR_GROUP):
            raise AccessError(_("Seul un médecin du travail peut clôturer une visite."))
        for visit in self:
            if visit.state not in ('planned', 'in_progress'):
                raise UserError(_("La visite %s ne peut pas être clôturée dans son état actuel.", visit.name))
            if not visit.aptitude:
                raise UserError(_("Renseignez l'avis d'aptitude avant de clôturer la visite %s.", visit.name))
            vals = {'state': 'done'}
            if not visit.date_start:
                vals['date_start'] = fields.Datetime.now()
            if not visit.next_visit_date:
                months = 1 if visit.aptitude == 'unfit_temp' else (visit.worker_id.periodicity_months or 12)
                start = vals.get('date_start') or visit.date_start
                vals['next_visit_date'] = start.date() + relativedelta(months=months)
            visit.write(vals)
        return True

    def action_absent(self):
        if any(visit.state not in ('planned', 'in_progress') for visit in self):
            raise UserError(_("Seule une visite planifiée peut être déclarée absente."))
        self.write({'state': 'absent'})

    def action_cancel(self):
        if any(visit.state == 'done' for visit in self):
            raise UserError(_("Une visite terminée ne peut pas être annulée."))
        self.write({'state': 'cancelled'})

    def action_reschedule(self):
        """Remet la visite dans la liste « À planifier »."""
        if any(visit.state == 'done' for visit in self):
            raise UserError(_("Une visite terminée ne peut pas être replanifiée."))
        self.write({'state': 'to_plan', 'date_start': False})

    def action_print_aptitude(self):
        if any(visit.state != 'done' for visit in self):
            raise UserError(_("La fiche d'aptitude n'est disponible que pour une visite terminée."))
        return self.env.ref('medecine_travail.action_report_mt_aptitude').report_action(self)

    def action_print_convocation(self):
        if any(not visit.date_start for visit in self):
            raise UserError(_("Planifiez la visite avant d'imprimer la convocation."))
        return self.env.ref('medecine_travail.action_report_mt_convocation').report_action(self)

    # ------------------------------------------------------------------
    # Génération des visites dues (cron + bouton du planning)
    # ------------------------------------------------------------------
    @api.model
    def generate_due_visits(self, horizon_days=30):
        """Crée une visite « À planifier » pour chaque salarié dont l'échéance
        arrive dans `horizon_days` jours et qui n'a pas déjà une visite ouverte."""
        today = fields.Date.context_today(self)
        limit = today + timedelta(days=horizon_days)
        workers = self.env['mt.worker'].search([
            ('next_visit_date', '!=', False),
            ('next_visit_date', '<=', limit),
            ('employer_id.membership_state', '=', 'active'),
        ])
        busy = {
            worker.id for worker, in self._read_group(
                [('worker_id', 'in', workers.ids), ('state', 'in', OPEN_STATES)], ['worker_id'])
        }
        vals_list = []
        for worker in workers.filtered(lambda w: w.id not in busy):
            vals_list.append({
                'worker_id': worker.id,
                'visit_type': 'periodique' if worker.last_visit_date else 'embauche',
                'due_date': worker.next_visit_date,
                'state': 'to_plan',
            })
        return len(self.create(vals_list)) if vals_list else 0

    @api.model
    def _cron_generate_due_visits(self):
        self.generate_due_visits()

    # ------------------------------------------------------------------
    # Planning board API
    # ------------------------------------------------------------------
    def _planning_card(self):
        self.ensure_one()
        type_labels = dict(VISIT_TYPES)
        state_labels = dict(VISIT_STATES)
        return {
            'id': self.id,
            'name': self.name,
            'worker': self.worker_id.name,
            'employer': self.employer_id.name or '',
            'job': self.job_title or '',
            'type': self.visit_type,
            'type_label': type_labels.get(self.visit_type, ''),
            'state': self.state,
            'state_label': state_labels.get(self.state, ''),
            'start': fields.Datetime.to_string(self.date_start) if self.date_start else False,
            'end': fields.Datetime.to_string(self.date_end) if self.date_end else False,
            'duration': self.duration,
            'doctor_id': self.doctor_id.id,
            'doctor': self.doctor_id.name or '',
            'center': self.center_id.name or '',
            'due_date': fields.Date.to_string(self.due_date) if self.due_date else False,
            'aptitude': self.aptitude or False,
        }

    @api.model
    def get_planning_data(self, date_start, date_end, doctor_id=False, center_id=False):
        domain = [
            ('date_start', '<', date_end),
            ('date_end', '>', date_start),
            ('state', 'in', BUSY_STATES + ('absent',)),
        ]
        backlog_domain = [('state', '=', 'to_plan')]
        if doctor_id:
            domain.append(('doctor_id', '=', doctor_id))
            backlog_domain += ['|', ('doctor_id', '=', doctor_id), ('doctor_id', '=', False)]
        if center_id:
            domain.append(('center_id', '=', center_id))
            backlog_domain += ['|', ('center_id', '=', center_id), ('center_id', '=', False)]
        visits = self.search(domain, order='date_start')
        backlog = self.search(backlog_domain, order='due_date, id', limit=200)
        doctors = self._get_doctors()
        user = self.env.user
        return {
            'visits': [v._planning_card() for v in visits],
            'to_plan': [v._planning_card() for v in backlog],
            'to_plan_count': self.search_count([('state', '=', 'to_plan')]),
            'doctors': [{'id': d.id, 'name': d.name} for d in doctors],
            'centers': [{'id': c.id, 'name': c.name} for c in self.env['mt.center'].search([])],
            'current_doctor_id': user.id if user in doctors else False,
            'hours': list(PLANNING_HOURS),
            'break': list(PLANNING_BREAK),
            'today': fields.Date.to_string(fields.Date.context_today(self)),
        }

    @api.model
    def planning_schedule(self, visit_id, start, doctor_id=False):
        """Planifie ou déplace une visite depuis le planning.
        Retourne {'ok': bool, 'message': str} sans lever d'erreur."""
        visit = self.browse(visit_id).exists()
        if not visit:
            return {'ok': False, 'message': _("Cette visite n'existe plus.")}
        if visit.state in ('done', 'cancelled'):
            return {'ok': False, 'message': _("Une visite terminée ou annulée ne peut pas être déplacée.")}
        doctor = self.env['res.users'].browse(doctor_id) if doctor_id else visit.doctor_id
        if not doctor:
            return {'ok': False, 'message': _("Choisissez d'abord un médecin dans le filtre du planning.")}
        vals = {'date_start': fields.Datetime.to_datetime(start), 'doctor_id': doctor.id}
        if visit.state in ('to_plan', 'absent'):
            vals['state'] = 'planned'
        try:
            with self.env.cr.savepoint():
                visit.write(vals)
        except (ValidationError, UserError, AccessError) as error:
            return {'ok': False, 'message': error.args[0] if error.args else str(error)}
        return {'ok': True, 'visit': visit._planning_card()}

    @api.model
    def planning_generate_due(self):
        count = self.generate_due_visits()
        if count:
            message = _("%s visite(s) à planifier ont été ajoutées.", count)
        else:
            message = _("Aucune nouvelle visite à générer : le suivi est à jour.")
        return {'count': count, 'message': message}
