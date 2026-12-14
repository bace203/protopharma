from odoo import api, fields, models
from odoo.http import request


class MtMedicalFile(models.Model):
    """Dossier médical du salarié.

    Le modèle n'est accessible qu'au personnel médical (droits d'accès) et
    chaque consultation ou modification est tracée dans le journal des accès.
    """
    _name = 'mt.medical.file'
    _description = 'Dossier médical'
    _order = 'worker_id'
    _rec_name = 'worker_id'

    worker_id = fields.Many2one('mt.worker', 'Salarié', required=True, ondelete='cascade', index=True)
    employer_id = fields.Many2one(related='worker_id.employer_id', string='Entreprise', store=True)
    matricule = fields.Char(related='worker_id.matricule')
    job_title = fields.Char(related='worker_id.job_title', string='Poste')
    gender = fields.Selection(related='worker_id.gender')
    age = fields.Integer(related='worker_id.age')
    risk_ids = fields.Many2many(related='worker_id.risk_ids', string='Risques professionnels')
    last_aptitude = fields.Selection(related='worker_id.last_aptitude')
    next_visit_date = fields.Date(related='worker_id.next_visit_date')
    avatar_128 = fields.Image(related='worker_id.avatar_128')

    blood_group = fields.Selection([
        ('a+', 'A+'), ('a-', 'A−'), ('b+', 'B+'), ('b-', 'B−'),
        ('ab+', 'AB+'), ('ab-', 'AB−'), ('o+', 'O+'), ('o-', 'O−'),
    ], 'Groupe sanguin')
    allergies = fields.Text('Allergies')
    medical_history = fields.Text('Antécédents médicaux')
    surgical_history = fields.Text('Antécédents chirurgicaux')
    family_history = fields.Text('Antécédents familiaux')
    current_treatment = fields.Text('Traitement en cours')
    tobacco = fields.Selection([('no', 'Non-fumeur'), ('former', 'Ancien fumeur'), ('yes', 'Fumeur')], 'Tabac')
    notes = fields.Html('Notes du médecin')
    vaccination_ids = fields.One2many('mt.vaccination', 'file_id', 'Vaccinations')
    visit_ids = fields.One2many(related='worker_id.visit_ids', string='Historique des visites')
    access_log_ids = fields.One2many(
        'mt.access.log', 'file_id', "Journal des accès", groups='medecine_travail.group_mt_doctor')

    _sql_constraints = [
        ('worker_uniq', 'unique(worker_id)', 'Un salarié ne peut avoir qu\'un seul dossier médical.'),
    ]

    # ------------------------------------------------------------------
    # Traçabilité des accès
    # ------------------------------------------------------------------
    def _mt_log_access(self, action):
        if not self or self.env.su:
            return
        ip = False
        if request:
            ip = request.httprequest.remote_addr
        self.env['mt.access.log'].sudo().create([{
            'file_id': record.id,
            'worker_id': record.worker_id.id,
            'user_id': self.env.uid,
            'action': action,
            'ip_address': ip,
        } for record in self])

    # web_read est appelé par le formulaire à l'ouverture d'un dossier.
    def web_read(self, specification):
        result = super().web_read(specification)
        if not self.env.context.get('mt_no_access_log'):
            self._mt_log_access('read')
        return result

    # Le web_read standard est marqué « lecture seule » (@api.readonly) : le serveur web
    # ouvrirait alors une transaction en lecture seule et l'écriture du journal échouerait.
    # On déclare explicitement que cette surcharge a besoin d'un curseur en écriture.
    web_read._readonly = False

    def web_save(self, vals, specification, next_id=None):
        return super(MtMedicalFile, self.with_context(mt_no_access_log=True)).web_save(
            vals, specification, next_id=next_id)

    @api.model_create_multi
    def create(self, vals_list):
        records = super().create(vals_list)
        records._mt_log_access('create')
        return records

    def write(self, vals):
        res = super().write(vals)
        self._mt_log_access('write')
        return res


class MtVaccination(models.Model):
    _name = 'mt.vaccination'
    _description = 'Vaccination'
    _order = 'date desc'

    file_id = fields.Many2one('mt.medical.file', 'Dossier', required=True, ondelete='cascade')
    vaccine = fields.Selection([
        ('dtp', 'Diphtérie-Tétanos-Polio'),
        ('hepb', 'Hépatite B'),
        ('hepa', 'Hépatite A'),
        ('typhoid', 'Typhoïde'),
        ('flu', 'Grippe saisonnière'),
        ('covid', 'COVID-19'),
        ('other', 'Autre'),
    ], 'Vaccin', required=True)
    date = fields.Date('Date', required=True, default=fields.Date.context_today)
    booster_date = fields.Date('Rappel prévu')
    note = fields.Char('Remarque')
