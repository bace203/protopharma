from datetime import datetime, time, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

from .mt_visit import VISIT_TYPES
from .mt_worker import APTITUDE_SELECTION

MONTHS_FR = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin',
             'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']


class MtDashboard(models.AbstractModel):
    _name = 'mt.dashboard'
    _description = 'Tableau de bord médecine du travail'

    @api.model
    def _local_day_bounds(self, day):
        """Bornes UTC (naïves) d'une journée locale de l'utilisateur."""
        tz = pytz.timezone(self.env.user.tz or 'Africa/Tunis')
        start = tz.localize(datetime.combine(day, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)
        return start, start + timedelta(days=1)

    @api.model
    def get_data(self):
        Visit = self.env['mt.visit']
        Worker = self.env['mt.worker']
        Partner = self.env['res.partner']
        Contribution = self.env['mt.contribution']
        today = fields.Date.context_today(self)
        day_start, day_end = self._local_day_bounds(today)
        week_start_day = today - timedelta(days=today.weekday())
        week_start, _x = self._local_day_bounds(week_start_day)
        week_end = week_start + timedelta(days=7)
        year_start, _x = self._local_day_bounds(today.replace(month=1, day=1))
        month_start, _x = self._local_day_bounds(today.replace(day=1))

        def count(model, domain):
            return model.search_count(domain)

        done_year = [('state', '=', 'done'), ('date_start', '>=', year_start)]
        done_year_count = count(Visit, done_year)
        aptitude_counts = dict(Visit._read_group(done_year, ['aptitude'], ['__count']))
        fit_count = aptitude_counts.get('fit', 0)

        contrib_year = [('year', '=', today.year), ('state', '!=', 'cancelled')]
        expected = sum(Contribution.search(contrib_year).mapped('amount'))
        collected = sum(Contribution.search(contrib_year + [('state', '=', 'paid')]).mapped('amount'))
        currency = Contribution._default_currency()

        kpis = {
            'members': count(Partner, [('is_member_company', '=', True), ('membership_state', '=', 'active')]),
            'workers': count(Worker, []),
            'today': count(Visit, [('date_start', '>=', day_start), ('date_start', '<', day_end),
                                   ('state', 'in', ('planned', 'in_progress', 'done'))]),
            'week': count(Visit, [('date_start', '>=', week_start), ('date_start', '<', week_end),
                                  ('state', 'in', ('planned', 'in_progress', 'done'))]),
            'to_plan': count(Visit, [('state', '=', 'to_plan')]),
            'late': count(Worker, [('surveillance_state', '=', 'late')]),
            'late_unplanned': count(Worker, [('surveillance_state', '=', 'late'),
                                             ('visit_ids', 'not any', [('state', 'in', ('planned', 'in_progress'))])]),
            'soon': count(Worker, [('surveillance_state', '=', 'soon')]),
            'done_month': count(Visit, [('state', '=', 'done'), ('date_start', '>=', month_start)]),
            'done_year': done_year_count,
            'fit_rate': round(100.0 * fit_count / done_year_count, 1) if done_year_count else 0.0,
            'absent_month': count(Visit, [('state', '=', 'absent'), ('date_start', '>=', month_start)]),
            'expected': expected,
            'collected': collected,
            'collect_rate': round(100.0 * collected / expected, 1) if expected else 0.0,
            'overdue_contributions': count(Contribution, [('is_overdue', '=', True)]),
            'currency': currency.symbol or currency.name,
        }

        # Visites réalisées par mois (6 derniers mois)
        monthly = []
        first_month = today.replace(day=1) - relativedelta(months=5)
        for i in range(6):
            m_start_day = first_month + relativedelta(months=i)
            m_start, _x = self._local_day_bounds(m_start_day)
            m_end, _x = self._local_day_bounds(m_start_day + relativedelta(months=1))
            monthly.append({
                'label': MONTHS_FR[m_start_day.month - 1],
                'value': count(Visit, [('state', '=', 'done'), ('date_start', '>=', m_start),
                                       ('date_start', '<', m_end)]),
            })

        type_counts = dict(Visit._read_group(
            [('date_start', '>=', year_start), ('state', 'in', ('planned', 'in_progress', 'done'))],
            ['visit_type'], ['__count']))
        by_type = [{'key': key, 'label': label, 'value': type_counts.get(key, 0)} for key, label in VISIT_TYPES]
        aptitude = [{'key': key, 'label': label, 'value': aptitude_counts.get(key, 0)}
                    for key, label in APTITUDE_SELECTION]

        today_visits = Visit.search([
            ('date_start', '>=', day_start), ('date_start', '<', day_end),
            ('state', 'in', ('planned', 'in_progress', 'done', 'absent'))], order='date_start', limit=12)
        late_workers = Worker.search([('surveillance_state', '=', 'late')], order='next_visit_date', limit=8)
        appointments = {}
        for visit in Visit.search([('worker_id', 'in', late_workers.ids),
                                   ('state', 'in', ('to_plan', 'planned', 'in_progress'))], order='date_start'):
            if visit.date_start and visit.worker_id.id not in appointments:
                appointments[visit.worker_id.id] = fields.Datetime.to_string(visit.date_start)
            else:
                appointments.setdefault(visit.worker_id.id, False)

        sectors = dict(Partner._fields['activity_sector']._description_selection(self.env))
        sector_data = Worker._read_group(
            [('employer_id.is_member_company', '=', True)], ['employer_id'], ['__count'])
        sector_totals = {}
        for employer, nb in sector_data:
            label = sectors.get(employer.activity_sector, 'Autre')
            sector_totals[label] = sector_totals.get(label, 0) + nb
        by_sector = sorted(
            [{'label': label, 'value': nb} for label, nb in sector_totals.items()],
            key=lambda item: -item['value'])

        return {
            'kpis': kpis,
            'monthly': monthly,
            'by_type': by_type,
            'aptitude': aptitude,
            'by_sector': by_sector,
            'today_visits': [v._planning_card() for v in today_visits],
            'late_workers': [{
                'id': w.id,
                'name': w.name,
                'employer': w.employer_id.name,
                'due': fields.Date.to_string(w.next_visit_date),
                'days': (today - w.next_visit_date).days,
                'has_open_visit': w.id in appointments,
                'appointment': appointments.get(w.id) or False,
            } for w in late_workers],
            'user_name': self.env.user.name,
            'today': fields.Date.to_string(today),
        }
