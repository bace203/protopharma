import re
from datetime import timedelta

from odoo import fields
from odoo.tests import tagged
from odoo.tests.common import TransactionCase

PUBLIC_HOLIDAYS = {(1, 1), (3, 20), (4, 9), (5, 1), (7, 25), (8, 13), (10, 15), (12, 17)}


@tagged('post_install', '-at_install', 'medecine_travail_demo')
class TestDemoData(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.doctors = (cls.env.ref('medecine_travail_demo.user_dr_bensalem')
                       | cls.env.ref('medecine_travail_demo.user_dr_trabelsi')
                       | cls.env.ref('medecine_travail_demo.user_dr_jaziri'))
        cls.visits = cls.env['mt.visit'].search([('doctor_id', 'in', cls.doctors.ids)])
        cls.members = cls.env['res.partner'].search([('is_member_company', '=', True),
                                                     ('mt_doctor_id', 'in', cls.doctors.ids)])
        cls.workers = cls.env['mt.worker'].search([('employer_id', 'in', cls.members.ids)])
        # Une base mise à jour depuis la première version garde les données qu'elle avait :
        # les contrôles de contenu ne portent que sur les données produites par ce module.
        cls.generated = bool(cls.env['ir.config_parameter'].sudo().get_param('medecine_travail_demo.generated'))

    def _require_generated(self):
        if not self.generated:
            self.skipTest("Données de démonstration issues d'une version précédente du module")

    def test_every_feature_has_data(self):
        self._require_generated()
        self.assertGreaterEqual(len(self.members), 10)
        self.assertGreaterEqual(len(self.workers), 120)
        types = set(self.visits.mapped('visit_type'))
        self.assertEqual(types, {'embauche', 'periodique', 'reprise', 'pre_reprise', 'demande'})
        done = self.visits.filtered(lambda v: v.state == 'done')
        self.assertEqual(set(done.mapped('aptitude')), {'fit', 'fit_reserve', 'unfit_temp', 'unfit'})
        all_visits = self.env['mt.visit'].search([('worker_id', 'in', self.workers.ids)])
        self.assertTrue({'to_plan', 'planned', 'done', 'absent'} <= set(all_visits.mapped('state')))
        states = set(self.workers.mapped('surveillance_state'))
        self.assertTrue({'ok', 'soon', 'late'} <= states, states)
        # Restrictions écrites pour chaque avis avec réserves ou inaptitude
        self.assertFalse(done.filtered(lambda v: v.aptitude != 'fit' and not v.restrictions))
        # Planning de la semaine en cours et de la suivante
        today = fields.Date.today()
        upcoming = self.visits.filtered(lambda v: v.state == 'planned' and v.date_start.date() >= today)
        self.assertGreater(len(upcoming), 30)
        # Deux ans d'historique pour la comparaison avec l'année précédente
        last_year = done.filtered(lambda v: v.date_start.year == today.year - 1)
        self.assertGreater(len(last_year), 50)

    def test_contributions_and_memberships(self):
        self._require_generated()
        Contribution = self.env['mt.contribution']
        contributions = Contribution.search([('employer_id', 'in', self.members.ids)])
        self.assertTrue({'paid', 'called'} <= set(contributions.mapped('state')))
        overdue = Contribution.search([('employer_id', 'in', self.members.ids), ('is_overdue', '=', True)])
        self.assertTrue(overdue)
        suspended = self.members.filtered(lambda m: m.membership_state == 'suspended')
        self.assertEqual(len(suspended), 1)
        self.assertTrue(overdue.filtered(lambda c: c.employer_id == suspended))
        self.assertGreaterEqual(self.env['mt.access.log'].search_count(
            [('worker_id', 'in', self.workers.ids)]), 40)

    def test_tunisian_formats(self):
        self._require_generated()
        tn = self.env.ref('base.tn')
        for member in self.members:
            self.assertEqual(member.country_id, tn)
            self.assertRegex(member.phone, r'^\+216 7[34] \d{3} \d{3}$')
            self.assertRegex(member.vat, r'^\d{7}[A-Z]/A/M/000$')
            self.assertRegex(member.cnss_number, r'^\d{8}-\d{2}$')
            self.assertRegex(member.zip, r'^\d{4}$')
            self.assertTrue(member.email.endswith('.example'))
        for worker in self.workers:
            self.assertRegex(worker.phone, r'^\+216 [259]\d \d{3} \d{3}$')
            self.assertRegex(worker.national_id, r'^\d{8}$')
            self.assertRegex(worker.cnss_number, r'^\d{8}-\d{2}$')
        self.assertEqual(self.env.ref('base.main_company').currency_id, self.env.ref('base.TND'))

    def test_no_visit_on_weekend_or_public_holiday(self):
        self._require_generated()
        for visit in self.visits.filtered('date_start'):
            local = fields.Datetime.context_timestamp(visit.with_context(tz='Africa/Tunis'), visit.date_start)
            self.assertLess(local.weekday(), 5, visit.name)
            self.assertNotIn((local.month, local.day), PUBLIC_HOLIDAYS, visit.name)
            self.assertTrue(8 <= local.hour < 17, visit.name)

    def test_no_double_booking(self):
        busy = self.visits.filtered(lambda v: v.state in ('planned', 'in_progress', 'done'))
        seen = {}
        for visit in busy:
            key = (visit.doctor_id.id, visit.date_start)
            self.assertNotIn(key, seen, visit.name)
            seen[key] = visit

    def test_generation_runs_once_and_setting_shows_loaded(self):
        before = self.env['mt.worker'].search_count([])
        self.env['mt.dashboard']._generate_demo_data()
        self.assertEqual(self.env['mt.worker'].search_count([]), before)
        settings = self.env['res.config.settings'].create({})
        self.assertEqual(settings.mt_demo_state, 'installed')
        action = settings.action_mt_load_demo()
        self.assertEqual(action['tag'], 'display_notification')

    def test_demo_accounts_have_their_roles(self):
        expected = {
            'user_dr_bensalem': 'medecine_travail.group_mt_doctor',
            'user_nurse': 'medecine_travail.group_mt_nurse',
            'user_secretary': 'medecine_travail.group_mt_secretary',
            'user_director': 'medecine_travail.group_mt_manager',
        }
        for xmlid, group in expected.items():
            user = self.env.ref('medecine_travail_demo.%s' % xmlid)
            self.assertTrue(user.has_group(group), xmlid)
            self.assertEqual(user.lang, 'fr_FR')
        secretary = self.env.ref('medecine_travail_demo.user_secretary')
        self.assertFalse(secretary.has_group('medecine_travail.group_mt_nurse'))

    def test_dashboard_on_demo_data(self):
        director = self.env.ref('medecine_travail_demo.user_director')
        data = self.env['mt.dashboard'].with_user(director).get_dashboard()
        self.assertTrue(data)
