import base64
import io
import re
from datetime import datetime, time, timedelta

import pytz
import xlsxwriter
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models
from odoo.exceptions import UserError

from .mt_visit import VISIT_STATES, VISIT_TYPES
from .mt_worker import APTITUDE_SELECTION, DUE_SOON_DAYS, SURVEILLANCE_SELECTION

MONTHS_FR = ['janv.', 'févr.', 'mars', 'avr.', 'mai', 'juin',
             'juil.', 'août', 'sept.', 'oct.', 'nov.', 'déc.']
WEEKDAYS_FR = ['Lundi', 'Mardi', 'Mercredi', 'Jeudi', 'Vendredi', 'Samedi', 'Dimanche']
# Visites qui comptent dans l'activité (une absence est une visite programmée non honorée)
ACTIVITY_STATES = ('planned', 'in_progress', 'done', 'absent')
LATE_BUCKETS = [(30, "moins d'un mois"), (90, '1 à 3 mois'), (180, '3 à 6 mois'), (None, 'plus de 6 mois')]
DUE_BUCKETS = [(7, 'Échéance cette semaine'), (15, 'Échéance sous 15 jours'), (DUE_SOON_DAYS, 'Échéance sous 30 jours'),
               (90, 'Échéance dans 1 à 3 mois'), (180, 'Échéance dans 3 à 6 mois'), (None, 'Échéance dans plus de 6 mois')]
TOP = 10


class MtDashboard(models.AbstractModel):
    """Tableau de bord de pilotage : chiffres, comparaison N-1 et détail au clic (drill-down)."""

    _name = 'mt.dashboard'
    _description = 'Tableau de bord médecine du travail'

    # ------------------------------------------------------------------
    # Outils : fuseau horaire, période, périmètre
    # ------------------------------------------------------------------
    @api.model
    def _tz(self):
        return pytz.timezone(self.env.user.tz or 'Africa/Tunis')

    @api.model
    def _utc(self, day):
        """Début (UTC naïf) d'une journée locale de l'utilisateur."""
        return self._tz().localize(datetime.combine(day, time.min)).astimezone(pytz.UTC).replace(tzinfo=None)

    @api.model
    def _local_day_bounds(self, day):
        return self._utc(day), self._utc(day + timedelta(days=1))

    @api.model
    def _period(self, date_from=None, date_to=None):
        today = fields.Date.context_today(self)
        d_from = fields.Date.to_date(date_from) if date_from else today.replace(day=1)
        d_to = fields.Date.to_date(date_to) if date_to else today
        if d_from > d_to:
            d_from, d_to = d_to, d_from
        return d_from, d_to

    @api.model
    def _scope(self, center_id=None, doctor_id=None):
        """Domaines des visites, salariés, entreprises et cotisations pour le centre / médecin choisis."""
        center_id = int(center_id or 0)
        doctor_id = int(doctor_id or 0)
        visits, workers, members, contributions = [], [], [], []
        if center_id:
            visits.append(('center_id', '=', center_id))
            workers.append(('employer_id.mt_center_id', '=', center_id))
            members.append(('mt_center_id', '=', center_id))
            contributions.append(('employer_id.mt_center_id', '=', center_id))
        if doctor_id:
            visits.append(('doctor_id', '=', doctor_id))
            workers.append(('employer_id.mt_doctor_id', '=', doctor_id))
            members.append(('mt_doctor_id', '=', doctor_id))
            contributions.append(('employer_id.mt_doctor_id', '=', doctor_id))
        return {
            'center_id': center_id, 'doctor_id': doctor_id,
            'visits': visits, 'workers': workers, 'members': members, 'contributions': contributions,
        }

    @api.model
    def _period_domain(self, d_from, d_to):
        return [('date_start', '>=', self._utc(d_from)), ('date_start', '<', self._utc(d_to + timedelta(days=1)))]

    @api.model
    def _currency_label(self):
        currency = self.env['mt.contribution']._default_currency()
        return currency.symbol or currency.name

    @staticmethod
    def _rate(part, total):
        return round(100.0 * part / total, 1) if total else 0.0

    @api.model
    def _label_of(self, model, record_id):
        record = self.env[model].browse(int(record_id)).exists() if record_id else False
        return record.display_name if record else False

    # ------------------------------------------------------------------
    # Filtres de l'écran
    # ------------------------------------------------------------------
    @api.model
    def get_filters(self):
        doctors = self.env['mt.visit']._get_doctors()
        centers = self.env['mt.center'].search([], order='sequence, name')
        return {
            'centers': [{'id': c.id, 'name': c.name} for c in centers],
            'doctors': [{'id': d.id, 'name': d.name} for d in doctors],
            # Un médecin arrive sur ses propres chiffres ; la direction et le secrétariat voient tout.
            'default_doctor_id': self.env.user.id if self.env.user in doctors else False,
        }

    # ------------------------------------------------------------------
    # Écran principal
    # ------------------------------------------------------------------
    @api.model
    def _visit_figures(self, scope, d_from, d_to):
        """Réalisées, absences et avis d'aptitude d'une période."""
        rows = self.env['mt.visit']._read_group(
            scope['visits'] + self._period_domain(d_from, d_to) + [('state', 'in', ('done', 'absent'))],
            ['state', 'aptitude'], ['__count'])
        done = sum(nb for state, _apt, nb in rows if state == 'done')
        absent = sum(nb for state, _apt, nb in rows if state == 'absent')
        aptitude = {}
        for state, apt, nb in rows:
            if state == 'done' and apt:
                aptitude[apt] = aptitude.get(apt, 0) + nb
        judged = sum(aptitude.values())
        return {
            'done': done,
            'absent': absent,
            'absence_rate': self._rate(absent, done + absent),
            'aptitude': aptitude,
            'fit_rate': self._rate(aptitude.get('fit', 0), judged),
            'judged': judged,
            'unfit': aptitude.get('unfit_temp', 0) + aptitude.get('unfit', 0),
            'reserve': aptitude.get('fit_reserve', 0),
        }

    @api.model
    def _monthly(self, scope, d_to):
        """12 mois glissants se terminant au mois de fin de période, avec l'année précédente."""
        Visit = self.env['mt.visit'].with_context(tz=self._tz().zone)
        last = d_to.replace(day=1)
        first = last - relativedelta(months=11)
        first_n1 = first - relativedelta(years=1)
        rows = Visit._read_group(
            scope['visits'] + [('date_start', '>=', self._utc(first_n1)),
                               ('date_start', '<', self._utc(last + relativedelta(months=1))),
                               ('state', 'in', ('done', 'absent'))],
            ['date_start:month', 'state'], ['__count'])
        counts = {}
        for month, state, nb in rows:
            key = (month.year, month.month, state)
            counts[key] = counts.get(key, 0) + nb
        series = []
        for i in range(12):
            month = first + relativedelta(months=i)
            prev = month - relativedelta(years=1)
            series.append({
                'key': month.strftime('%Y-%m'),
                'label': '%s %s' % (MONTHS_FR[month.month - 1], month.strftime('%y')),
                'done': counts.get((month.year, month.month, 'done'), 0),
                'absent': counts.get((month.year, month.month, 'absent'), 0),
                'done_n1': counts.get((prev.year, prev.month, 'done'), 0),
            })
        return series

    @api.model
    def _journey(self, scope):
        """Où en est le suivi des salariés aujourd'hui."""
        Worker = self.env['mt.worker']
        has_rdv = [('visit_ids', 'any', [('state', 'in', ('planned', 'in_progress'))])]
        no_rdv = [('visit_ids', 'not any', [('state', 'in', ('planned', 'in_progress'))])]
        base = scope['workers']
        stages = [
            ('ok', 'À jour', 'fa-check-circle', '#1baf7a', [('surveillance_state', '=', 'ok')],
             'Prochaine visite dans plus de 30 jours'),
            ('soon', 'Échéance sous 30 j', 'fa-hourglass-half', '#eda100', [('surveillance_state', '=', 'soon')],
             None),
            ('late_rdv', 'En retard, RDV pris', 'fa-calendar-check-o', '#eb6834',
             [('surveillance_state', '=', 'late')] + has_rdv, 'Rendez-vous déjà programmé'),
            ('late', 'En retard, sans RDV', 'fa-exclamation-triangle', '#d23f3f',
             [('surveillance_state', '=', 'late')] + no_rdv, 'À convoquer en priorité'),
            ('none', 'Jamais vus', 'fa-user-plus', '#9a9893', [('surveillance_state', '=', 'none')],
             "Visite d'embauche à faire"),
        ]
        total = Worker.search_count(base)
        result = []
        for key, name, icon, color, domain, hint in stages:
            count = Worker.search_count(base + domain)
            if key == 'soon':
                hint = '%s avec rendez-vous' % Worker.search_count(base + domain + has_rdv)
            result.append({'key': key, 'name': name, 'icon': icon, 'color': color, 'count': count,
                           'share': self._rate(count, total), 'hint': hint})
        return {'total': total, 'stages': result}

    @api.model
    def _contribution_figures(self, scope, year):
        Contribution = self.env['mt.contribution']
        base = scope['contributions'] + [('year', '=', year), ('state', '!=', 'cancelled')]
        by_state = dict(Contribution._read_group(base, ['state'], ['amount:sum']))
        expected = sum(by_state.values())
        collected = by_state.get('paid', 0.0)
        overdue = Contribution.search(scope['contributions'] + [('is_overdue', '=', True)])
        labels = dict(Contribution._fields['state']._description_selection(self.env))
        return {
            'year': year,
            'expected': expected,
            'collected': collected,
            'rate': self._rate(collected, expected),
            'overdue_count': len(overdue),
            'overdue_amount': sum(overdue.mapped('amount')),
            'by_state': [{'key': key, 'name': labels[key], 'amount': by_state.get(key, 0.0)}
                         for key in ('paid', 'called', 'draft') if by_state.get(key)],
        }

    @api.model
    def get_dashboard(self, center_id=None, doctor_id=None, date_from=None, date_to=None):
        Visit = self.env['mt.visit']
        Worker = self.env['mt.worker']
        Partner = self.env['res.partner']
        scope = self._scope(center_id, doctor_id)
        d_from, d_to = self._period(date_from, date_to)
        n1_from, n1_to = d_from - relativedelta(years=1), d_to - relativedelta(years=1)
        today = fields.Date.context_today(self)
        now = fields.Datetime.now()

        current = self._visit_figures(scope, d_from, d_to)
        previous = self._visit_figures(scope, n1_from, n1_to)
        journey = self._journey(scope)
        stage = {s['key']: s['count'] for s in journey['stages']}
        monthly = self._monthly(scope, d_to)

        kpis = {
            'done': current['done'], 'done_n1': previous['done'],
            'absent': current['absent'], 'absent_n1': previous['absent'],
            'absence_rate': current['absence_rate'], 'absence_rate_n1': previous['absence_rate'],
            'fit_rate': current['fit_rate'], 'fit_rate_n1': previous['fit_rate'],
            'judged': current['judged'], 'judged_n1': previous['judged'],
            'unfit': current['unfit'], 'reserve': current['reserve'],
            'late': stage['late'] + stage['late_rdv'], 'late_unplanned': stage['late'], 'soon': stage['soon'],
            'to_plan': Visit.search_count(scope['visits'] + [('state', '=', 'to_plan')]),
            'next_7_days': Visit.search_count(scope['visits'] + [
                ('state', '=', 'planned'), ('date_start', '>=', now), ('date_start', '<', now + timedelta(days=7))]),
            'workers': journey['total'],
            'members': Partner.search_count(scope['members'] + [('is_member_company', '=', True),
                                                                 ('membership_state', '=', 'active')]),
        }

        # Types de visite sur la période
        period = scope['visits'] + self._period_domain(d_from, d_to)
        type_counts = dict(Visit._read_group(period + [('state', 'in', ACTIVITY_STATES)], ['visit_type'], ['__count']))
        by_type = [{'key': key, 'name': label, 'count': type_counts.get(key, 0)} for key, label in VISIT_TYPES]
        aptitude = [{'key': key, 'name': label, 'count': current['aptitude'].get(key, 0)}
                    for key, label in APTITUDE_SELECTION]

        # Médecins : activité de la période et portefeuille
        doctor_rows = Visit._read_group(period + [('state', 'in', ACTIVITY_STATES), ('doctor_id', '!=', False)],
                                        ['doctor_id', 'state'], ['__count'])
        fit_rows = Visit._read_group(period + [('state', '=', 'done'), ('aptitude', '!=', False),
                                               ('doctor_id', '!=', False)], ['doctor_id', 'aptitude'], ['__count'])
        upcoming = dict(Visit._read_group(scope['visits'] + [
            ('state', '=', 'planned'), ('date_start', '>=', now), ('date_start', '<', now + timedelta(days=7)),
            ('doctor_id', '!=', False)], ['doctor_id'], ['__count']))
        late_by_doctor = {}
        for employer, nb in Worker._read_group(scope['workers'] + [('surveillance_state', '=', 'late')],
                                               ['employer_id'], ['__count']):
            if employer.mt_doctor_id:
                late_by_doctor[employer.mt_doctor_id] = late_by_doctor.get(employer.mt_doctor_id, 0) + nb
        doctors = {}

        def line_of(doctor):
            return doctors.setdefault(doctor, {'done': 0, 'absent': 0, 'planned': 0, 'fit': 0, 'judged': 0})

        for doctor, state, nb in doctor_rows:
            line = line_of(doctor)
            line['done' if state == 'done' else 'absent' if state == 'absent' else 'planned'] += nb
        for doctor, apt, nb in fit_rows:
            line = line_of(doctor)
            line['judged'] += nb
            if apt == 'fit':
                line['fit'] += nb
        for doctor in set(upcoming) | {d for d in late_by_doctor if d}:
            line_of(doctor)
        doctor_list = sorted([{
            'id': doctor.id, 'name': doctor.name, 'done': line['done'], 'absent': line['absent'],
            'absence_rate': self._rate(line['absent'], line['done'] + line['absent']),
            'fit_rate': self._rate(line['fit'], line['judged']),
            'next_7_days': upcoming.get(doctor, 0),
            'late_workers': late_by_doctor.get(doctor, 0),
        } for doctor, line in doctors.items()], key=lambda d: (-d['done'], d['name']))

        # Entreprises avec le plus de salariés en retard
        totals = dict(Worker._read_group(scope['workers'], ['employer_id'], ['__count']))
        late_rows = Worker._read_group(scope['workers'] + [('surveillance_state', '=', 'late')],
                                       ['employer_id'], ['__count'])
        companies = sorted(
            [{'id': emp.id, 'name': emp.name, 'late': nb, 'workers': totals.get(emp, nb),
              'share': self._rate(nb, totals.get(emp, nb))} for emp, nb in late_rows if emp],
            key=lambda c: (-c['late'], -c['share'], c['name']))[:8]

        # Secteurs et risques professionnels des salariés suivis
        sectors = dict(Partner._fields['activity_sector']._description_selection(self.env))
        sector_totals = {}
        for employer, nb in Worker._read_group(scope['workers'], ['employer_id'], ['__count']):
            key = employer.activity_sector or 'other'
            sector_totals[key] = sector_totals.get(key, 0) + nb
        by_sector = sorted([{'key': key, 'name': sectors.get(key, 'Autre'), 'count': nb}
                            for key, nb in sector_totals.items()], key=lambda s: (-s['count'], s['name']))
        risks = sorted([{'id': risk.id, 'name': risk.name, 'count': nb}
                        for risk, nb in Worker._read_group(scope['workers'], ['risk_ids'], ['__count']) if risk],
                       key=lambda r: (-r['count'], r['name']))[:8]

        # Visites du jour
        day_start, day_end = self._local_day_bounds(today)
        today_visits = Visit.search(scope['visits'] + [
            ('date_start', '>=', day_start), ('date_start', '<', day_end),
            ('state', 'in', ('planned', 'in_progress', 'done', 'absent'))], order='date_start', limit=12)

        return {
            'scope': {
                'center': self._label_of('mt.center', scope['center_id']),
                'doctor': self._label_of('res.users', scope['doctor_id']),
                'date_from': fields.Date.to_string(d_from),
                'date_to': fields.Date.to_string(d_to),
                'n1_from': fields.Date.to_string(n1_from),
                'n1_to': fields.Date.to_string(n1_to),
            },
            'kpis': kpis,
            'monthly': monthly,
            'journey': journey,
            'by_type': by_type,
            'aptitude': aptitude,
            'doctors': doctor_list,
            'companies': companies,
            'sectors': by_sector,
            'risks': risks,
            'contributions': self._contribution_figures(scope, d_to.year),
            'today_visits': [v._planning_card() for v in today_visits],
            'currency': self._currency_label(),
            'today': fields.Date.to_string(today),
        }

    # ------------------------------------------------------------------
    # Détail au clic (panneau latéral)
    # ------------------------------------------------------------------
    @api.model
    def _drill_domain(self, kind, scope, d_from, d_to, extra):
        extra = extra or {}
        now = fields.Datetime.now()
        if kind == 'visits':
            domain = list(scope['visits'])
            state = extra.get('state') or 'done'
            if extra.get('month'):
                month = datetime.strptime(extra['month'], '%Y-%m').date()
                domain += [('date_start', '>=', self._utc(month)),
                           ('date_start', '<', self._utc(month + relativedelta(months=1)))]
            elif extra.get('next_days'):
                domain += [('date_start', '>=', now), ('date_start', '<', now + timedelta(days=int(extra['next_days'])))]
            elif extra.get('day'):
                day = fields.Date.to_date(extra['day'])
                domain += self._period_domain(day, day)
            elif state != 'to_plan':
                domain += self._period_domain(d_from, d_to)
            if state == 'activity':
                domain.append(('state', 'in', ACTIVITY_STATES))
            elif state == 'closed':
                domain.append(('state', 'in', ('done', 'absent')))
            elif state != 'all':
                domain.append(('state', '=', state))
            for key in ('doctor_id', 'employer_id', 'center_id'):
                if extra.get(key):
                    domain.append((key, '=', int(extra[key])))
            for key in ('visit_type', 'aptitude'):
                if extra.get(key):
                    domain.append((key, '=', extra[key]))
            if extra.get('unfit'):
                domain.append(('aptitude', 'in', ('unfit_temp', 'unfit')))
            if extra.get('sector'):
                domain.append(('employer_id.activity_sector', '=', extra['sector']))
            return domain
        if kind == 'workers':
            domain = list(scope['workers'])
            stage = extra.get('stage')
            open_visit = [('state', 'in', ('planned', 'in_progress'))]
            if stage in ('ok', 'soon', 'none'):
                domain.append(('surveillance_state', '=', stage))
            elif stage == 'late_rdv':
                domain += [('surveillance_state', '=', 'late'), ('visit_ids', 'any', open_visit)]
            elif stage == 'late':
                domain += [('surveillance_state', '=', 'late'), ('visit_ids', 'not any', open_visit)]
            elif stage == 'late_all':
                domain.append(('surveillance_state', '=', 'late'))
            if extra.get('employer_id'):
                domain.append(('employer_id', '=', int(extra['employer_id'])))
            if extra.get('doctor_id'):
                domain.append(('employer_id.mt_doctor_id', '=', int(extra['doctor_id'])))
            if extra.get('sector'):
                sector = extra['sector']
                domain.append(('employer_id.activity_sector', '=', False if sector == 'other' else sector))
            if extra.get('risk_id'):
                domain.append(('risk_ids', 'in', [int(extra['risk_id'])]))
            return domain
        if kind == 'contributions':
            domain = list(scope['contributions'])
            state = extra.get('state')
            if state == 'overdue':
                domain.append(('is_overdue', '=', True))
            else:
                domain += [('year', '=', int(extra.get('year') or d_to.year)), ('state', '!=', 'cancelled')]
                if state:
                    domain.append(('state', '=', state))
            if extra.get('employer_id'):
                domain.append(('employer_id', '=', int(extra['employer_id'])))
            return domain
        raise UserError("Détail inconnu : %s" % kind)

    @api.model
    def get_drill(self, kind, center_id=None, doctor_id=None, date_from=None, date_to=None, extra=None):
        scope = self._scope(center_id, doctor_id)
        d_from, d_to = self._period(date_from, date_to)
        domain = self._drill_domain(kind, scope, d_from, d_to, extra)
        result = {'kind': kind}
        if kind == 'visits':
            Visit = self.env['mt.visit'].with_context(tz=self._tz().zone)
            result['total'] = Visit.search_count(domain)
            result['by_doctor'] = sorted(
                [{'id': doc.id, 'name': doc.name, 'count': nb}
                 for doc, nb in Visit._read_group(domain + [('doctor_id', '!=', False)], ['doctor_id'], ['__count'])],
                key=lambda r: (-r['count'], r['name']))
            types = dict(Visit._read_group(domain, ['visit_type'], ['__count']))
            result['by_type'] = [{'key': key, 'name': label, 'count': types[key]}
                                 for key, label in VISIT_TYPES if types.get(key)]
            # day_of_week (PostgreSQL) : 0 = dimanche … 6 = samedi
            weekdays = dict(Visit._read_group(domain + [('date_start', '!=', False)],
                                              ['date_start:day_of_week'], ['__count']))
            result['by_weekday'] = [{'name': WEEKDAYS_FR[i], 'count': weekdays.get((i + 1) % 7, 0)}
                                    for i in range(6)]
            result['by_company'] = sorted(
                [{'id': emp.id, 'name': emp.name, 'count': nb}
                 for emp, nb in Visit._read_group(domain + [('employer_id', '!=', False)], ['employer_id'],
                                                  ['__count'])],
                key=lambda r: (-r['count'], r['name']))[:TOP]
            aptitude = dict(Visit._read_group(domain + [('aptitude', '!=', False)], ['aptitude'], ['__count']))
            result['aptitude'] = [{'key': key, 'name': label, 'count': aptitude[key]}
                                  for key, label in APTITUDE_SELECTION if aptitude.get(key)]
            states = dict(Visit._read_group(domain, ['state'], ['__count']))
            result['by_state'] = [{'key': key, 'name': label, 'count': states[key]}
                                  for key, label in VISIT_STATES if states.get(key)]
        elif kind == 'workers':
            Worker = self.env['mt.worker']
            workers = Worker.search(domain)
            today = fields.Date.context_today(self)
            result['total'] = len(workers)
            result['by_company'] = sorted(
                [{'id': emp.id, 'name': emp.name, 'count': nb}
                 for emp, nb in Worker._read_group(domain, ['employer_id'], ['__count']) if emp],
                key=lambda r: (-r['count'], r['name']))[:TOP]
            sectors = dict(self.env['res.partner']._fields['activity_sector']._description_selection(self.env))
            sector_counts = {}
            for employer, nb in Worker._read_group(domain, ['employer_id'], ['__count']):
                key = employer.activity_sector or 'other'
                sector_counts[key] = sector_counts.get(key, 0) + nb
            result['by_sector'] = sorted([{'key': key, 'name': sectors.get(key, 'Autre'), 'count': nb}
                                          for key, nb in sector_counts.items()], key=lambda r: (-r['count'], r['name']))
            result['by_risk'] = sorted(
                [{'id': risk.id, 'name': risk.name, 'count': nb}
                 for risk, nb in Worker._read_group(domain, ['risk_ids'], ['__count']) if risk],
                key=lambda r: (-r['count'], r['name']))[:TOP]
            # Ancienneté du retard, ou délai avant l'échéance
            delays = [(w.next_visit_date - today).days for w in workers if w.next_visit_date]
            by_delay = []
            lower = 0
            for limit, label in LATE_BUCKETS:
                count = sum(1 for d in delays if d < 0 and -d > lower and (limit is None or -d <= limit))
                if count:
                    by_delay.append({'name': 'En retard de %s' % label, 'count': count})
                lower = limit or lower
            lower = -1
            for limit, label in DUE_BUCKETS:
                count = sum(1 for d in delays if d >= 0 and d > lower and (limit is None or d <= limit))
                if count:
                    by_delay.append({'name': label, 'count': count})
                lower = limit or lower
            result['by_delay'] = by_delay
        else:
            Contribution = self.env['mt.contribution']
            contributions = Contribution.search(domain)
            labels = dict(Contribution._fields['state']._description_selection(self.env))
            result['total'] = len(contributions)
            result['amount'] = sum(contributions.mapped('amount'))
            by_state = dict(Contribution._read_group(domain, ['state'], ['amount:sum']))
            result['by_state'] = [{'key': key, 'name': labels[key], 'amount': by_state[key]}
                                  for key in ('paid', 'called', 'draft', 'cancelled') if by_state.get(key)]
            unpaid = domain + [('state', 'in', ('draft', 'called'))]
            result['by_company'] = sorted(
                [{'id': emp.id, 'name': emp.name, 'amount': amount}
                 for emp, amount in Contribution._read_group(unpaid, ['employer_id'], ['amount:sum']) if emp],
                key=lambda r: (-r['amount'], r['name']))[:TOP]
            centers = {}
            for employer, amount in Contribution._read_group(domain, ['employer_id'], ['amount:sum']):
                name = employer.mt_center_id.name or 'Sans centre'
                centers[name] = centers.get(name, 0.0) + amount
            result['by_center'] = sorted([{'name': name, 'amount': amount} for name, amount in centers.items()],
                                         key=lambda r: -r['amount'])
            result['currency'] = self._currency_label()
        return result

    @api.model
    def get_drill_action(self, kind, center_id=None, doctor_id=None, date_from=None, date_to=None, extra=None,
                         title=None):
        """La liste Odoo correspondant exactement au détail affiché."""
        scope = self._scope(center_id, doctor_id)
        d_from, d_to = self._period(date_from, date_to)
        domain = self._drill_domain(kind, scope, d_from, d_to, extra)
        model, views = {
            'visits': ('mt.visit', [[False, 'list'], [False, 'form'], [False, 'calendar']]),
            'workers': ('mt.worker', [[False, 'list'], [False, 'kanban'], [False, 'form']]),
            'contributions': ('mt.contribution', [[False, 'list'], [False, 'form']]),
        }[kind]
        return {
            'type': 'ir.actions.act_window',
            'name': title or self.env[model]._description,
            'res_model': model,
            'views': views,
            'domain': domain,
            'context': {'create': False},
            'target': 'current',
        }

    # ------------------------------------------------------------------
    # Export Excel d'un bloc
    # ------------------------------------------------------------------
    @staticmethod
    def _sheet_name(name, used):
        clean = re.sub(r'[\[\]:*?/\\]', ' ', name or 'Feuille').strip()[:31] or 'Feuille'
        candidate, n = clean, 2
        while candidate.lower() in used:
            suffix = ' (%s)' % n
            candidate = clean[:31 - len(suffix)] + suffix
            n += 1
        used.add(candidate.lower())
        return candidate

    @api.model
    def _xlsx(self, sheets, filename):
        output = io.BytesIO()
        book = xlsxwriter.Workbook(output, {'in_memory': True})
        head = book.add_format({'bold': True, 'bg_color': '#e8f1fb', 'border': 1})
        used = set()
        for sheet in sheets or [{'name': 'Données', 'columns': [], 'rows': []}]:
            ws = book.add_worksheet(self._sheet_name(sheet.get('name'), used))
            columns = sheet.get('columns') or []
            widths = [len(str(c)) + 2 for c in columns]
            for col, title in enumerate(columns):
                ws.write_string(0, col, str(title), head)
            for row_index, row in enumerate(sheet.get('rows') or [], start=1):
                for col, value in enumerate(row):
                    if isinstance(value, (int, float)) and not isinstance(value, bool):
                        ws.write_number(row_index, col, value)
                    else:
                        ws.write_string(row_index, col, '' if value in (None, False) else str(value))
                    if col < len(widths):
                        widths[col] = min(60, max(widths[col], len(str(value)) + 2))
            for col, width in enumerate(widths):
                ws.set_column(col, col, width)
            if columns:
                ws.freeze_panes(1, 0)
        book.close()
        safe = re.sub(r"[^\w\- '.,()·]+", ' ', filename or 'Tableau de bord').strip(' .') or 'Tableau de bord'
        return {'filename': '%s.xlsx' % safe, 'data': base64.b64encode(output.getvalue()).decode()}

    @api.model
    def export_xlsx(self, sheets, filename=None):
        """Les chiffres d'un bloc, tels qu'affichés à l'écran."""
        return self._xlsx(sheets, filename)

    @api.model
    def export_detail(self, kind, center_id=None, doctor_id=None, date_from=None, date_to=None, extra=None,
                      title=None):
        """Les fiches derrière un bloc (visites, salariés ou cotisations), sans aucune donnée médicale."""
        scope = self._scope(center_id, doctor_id)
        d_from, d_to = self._period(date_from, date_to)
        domain = self._drill_domain(kind, scope, d_from, d_to, extra)
        tz = self._tz()

        def local(dt):
            return pytz.UTC.localize(dt).astimezone(tz).strftime('%d/%m/%Y %H:%M') if dt else ''

        def day(d):
            return d.strftime('%d/%m/%Y') if d else ''

        if kind == 'visits':
            records = self.env['mt.visit'].search(domain, order='date_start desc')
            types, states = dict(VISIT_TYPES), dict(VISIT_STATES)
            aptitudes = dict(APTITUDE_SELECTION)
            columns = ['Référence', 'Date', 'Salarié', 'Entreprise', 'Type', 'Médecin', 'Centre', 'Statut', 'Aptitude']
            rows = [[v.name, local(v.date_start), v.worker_id.name, v.employer_id.name, types.get(v.visit_type),
                     v.doctor_id.name or '', v.center_id.name or '', states.get(v.state),
                     aptitudes.get(v.aptitude, '')] for v in records]
        elif kind == 'workers':
            records = self.env['mt.worker'].search(domain, order='next_visit_date, name')
            surveillance = dict(SURVEILLANCE_SELECTION)
            columns = ['Matricule', 'Salarié', 'Entreprise', 'Poste', 'Dernière visite', 'Prochaine visite', 'Suivi']
            rows = [[w.matricule or '', w.name, w.employer_id.name, w.job_title or '', day(w.last_visit_date),
                     day(w.next_visit_date), surveillance.get(w.surveillance_state, '')] for w in records]
        else:
            records = self.env['mt.contribution'].search(domain, order='year desc, employer_id')
            labels = dict(records._fields['state']._description_selection(self.env))
            columns = ['Référence', 'Entreprise', 'Année', 'Effectif', 'Montant', 'Statut', 'Échéance', 'Paiement']
            rows = [[c.name, c.employer_id.name, c.year, c.headcount, c.amount, labels.get(c.state),
                     day(c.due_date), day(c.payment_date)] for c in records]
        name = title or 'Détail'
        return self._xlsx([{'name': name, 'columns': columns, 'rows': rows}], '%s - détail' % name)
