from datetime import date

from odoo import _, api, fields, models
from odoo.exceptions import UserError

RATE_PARAM = 'medecine_travail.contribution_rate'
DEFAULT_RATE = 35.0


class MtContribution(models.Model):
    _name = 'mt.contribution'
    _description = 'Cotisation annuelle'
    _inherit = ['mail.thread']
    _order = 'year desc, employer_id'

    name = fields.Char('Référence', default='/', copy=False, readonly=True)
    employer_id = fields.Many2one(
        'res.partner', 'Entreprise', required=True, index=True, tracking=True,
        domain=[('is_member_company', '=', True)], ondelete='restrict')
    year = fields.Integer('Année', required=True, default=lambda self: fields.Date.context_today(self).year)
    headcount = fields.Integer('Effectif déclaré', required=True)
    unit_amount = fields.Monetary('Cotisation par salarié', required=True,
                                  default=lambda self: self._default_rate())
    amount = fields.Monetary('Montant', compute='_compute_amount', store=True)
    currency_id = fields.Many2one('res.currency', required=True, default=lambda self: self._default_currency())
    state = fields.Selection([
        ('draft', 'Brouillon'),
        ('called', 'Appelée'),
        ('paid', 'Payée'),
        ('cancelled', 'Annulée'),
    ], 'Statut', default='draft', required=True, tracking=True)
    due_date = fields.Date("Date d'échéance")
    payment_date = fields.Date('Date de paiement', tracking=True)
    is_overdue = fields.Boolean('En retard', compute='_compute_is_overdue', search='_search_is_overdue')

    _sql_constraints = [
        ('employer_year_uniq', 'unique(employer_id, year)',
         'Une seule cotisation par entreprise et par année.'),
        ('headcount_positive', 'CHECK(headcount >= 0)', "L'effectif ne peut pas être négatif."),
    ]

    @api.model
    def _default_currency(self):
        return self.env.ref('base.TND', raise_if_not_found=False) or self.env.company.currency_id

    @api.model
    def _default_rate(self):
        value = self.env['ir.config_parameter'].sudo().get_param(RATE_PARAM)
        try:
            return float(value) if value else DEFAULT_RATE
        except ValueError:
            return DEFAULT_RATE

    @api.depends('headcount', 'unit_amount')
    def _compute_amount(self):
        for rec in self:
            rec.amount = rec.headcount * rec.unit_amount

    @api.depends('state', 'due_date')
    def _compute_is_overdue(self):
        today = fields.Date.context_today(self)
        for rec in self:
            rec.is_overdue = rec.state == 'called' and bool(rec.due_date) and rec.due_date < today

    def _search_is_overdue(self, operator, value):
        today = fields.Date.context_today(self)
        domain = [('state', '=', 'called'), ('due_date', '<', today)]
        positive = (operator == '=' and value) or (operator == '!=' and not value)
        return domain if positive else ['!'] + ['&'] + domain

    @api.onchange('employer_id')
    def _onchange_employer_id(self):
        if self.employer_id:
            self.headcount = self.employer_id.mt_worker_count

    @api.model_create_multi
    def create(self, vals_list):
        seq = self.env['ir.sequence'].sudo()
        for vals in vals_list:
            if vals.get('name', '/') == '/':
                vals['name'] = seq.next_by_code('mt.contribution') or '/'
        return super().create(vals_list)

    def action_call(self):
        if any(rec.state != 'draft' for rec in self):
            raise UserError(_("Seules les cotisations en brouillon peuvent être appelées."))
        for rec in self:
            rec.write({
                'state': 'called',
                'due_date': rec.due_date or date(rec.year, 3, 31),
            })

    def action_paid(self):
        if any(rec.state != 'called' for rec in self):
            raise UserError(_("Seules les cotisations appelées peuvent être marquées payées."))
        self.write({'state': 'paid', 'payment_date': fields.Date.context_today(self)})

    def action_draft(self):
        self.write({'state': 'draft', 'payment_date': False})

    def action_cancel(self):
        if any(rec.state == 'paid' for rec in self):
            raise UserError(_("Une cotisation payée ne peut pas être annulée."))
        self.write({'state': 'cancelled'})

    @api.model
    def action_generate_year(self):
        """Prépare les cotisations de l'année en cours pour toutes les entreprises actives."""
        year = fields.Date.context_today(self).year
        members = self.env['res.partner'].search([
            ('is_member_company', '=', True), ('membership_state', '=', 'active')])
        existing = set(self.search([('year', '=', year)]).mapped('employer_id').ids)
        vals_list = [{
            'employer_id': member.id,
            'year': year,
            'headcount': member.mt_worker_count,
        } for member in members if member.id not in existing]
        created = self.create(vals_list)
        if created:
            message = _("%(count)s cotisation(s) %(year)s créée(s) en brouillon.", count=len(created), year=year)
            msg_type = 'success'
        else:
            message = _("Les cotisations %s existent déjà pour toutes les entreprises actives.", year)
            msg_type = 'info'
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'title': _('Cotisations'),
                'message': message,
                'type': msg_type,
                'sticky': False,
                'next': {'type': 'ir.actions.client', 'tag': 'soft_reload'},
            },
        }
