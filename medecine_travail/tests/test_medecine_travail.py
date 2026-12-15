import base64
import io
import zipfile
from datetime import date, datetime, timedelta

from dateutil.relativedelta import relativedelta

from odoo import fields
from odoo.exceptions import AccessError, UserError, ValidationError
from odoo.tests import Form, new_test_user, tagged
from odoo.tests.common import TransactionCase
from odoo.tools import mute_logger


@tagged('post_install', '-at_install', 'medecine_travail')
class MtCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tz='Africa/Tunis', tracking_disable=True))
        cls.doctor = new_test_user(cls.env, 'mt_test_doctor', groups='medecine_travail.group_mt_doctor',
                                   name='Dr Test', tz='Africa/Tunis')
        cls.doctor2 = new_test_user(cls.env, 'mt_test_doctor2', groups='medecine_travail.group_mt_doctor',
                                    name='Dr Second', tz='Africa/Tunis')
        cls.nurse = new_test_user(cls.env, 'mt_test_nurse', groups='medecine_travail.group_mt_nurse',
                                  name='Infirmière Test')
        cls.secretary = new_test_user(cls.env, 'mt_test_secretary', groups='medecine_travail.group_mt_secretary',
                                      name='Secrétaire Test')
        cls.manager = new_test_user(cls.env, 'mt_test_manager', groups='medecine_travail.group_mt_manager',
                                    name='Direction Test')
        cls.center = cls.env['mt.center'].create({'name': 'Centre Test', 'code': 'TST'})
        cls.company = cls.env['res.partner'].create({
            'name': 'Entreprise Test',
            'is_company': True,
            'is_member_company': True,
            'mt_center_id': cls.center.id,
            'mt_doctor_id': cls.doctor.id,
        })
        cls.noise = cls.env.ref('medecine_travail.risk_noise')
        cls.chemical = cls.env.ref('medecine_travail.risk_chemical')
        cls.worker = cls.env['mt.worker'].create({
            'name': 'Salarié Test',
            'employer_id': cls.company.id,
            'gender': 'male',
            'birth_date': date(1990, 5, 4),
            'hire_date': date(2020, 1, 6),
            'job_title': 'Opérateur',
            'risk_ids': [(6, 0, cls.noise.ids)],
        })
        # Un créneau lointain pour ne jamais croiser les données de démonstration
        cls.slot = datetime(2031, 3, 4, 8, 0)

    def _visit(self, **vals):
        values = {'worker_id': self.worker.id, 'visit_type': 'periodique'}
        values.update(vals)
        return self.env['mt.visit'].create(values)


@tagged('post_install', '-at_install', 'medecine_travail')
class TestMembers(MtCommon):

    def test_sequences(self):
        self.assertTrue(self.company.member_code.startswith('ADH-'))
        self.assertTrue(self.worker.matricule.startswith('SAL-'))
        visit = self._visit()
        self.assertTrue(visit.name.startswith('VM/'))

    def test_member_defaults_on_visit(self):
        visit = self._visit()
        self.assertEqual(visit.doctor_id, self.doctor)
        self.assertEqual(visit.center_id, self.center)
        self.assertEqual(visit.employer_id, self.company)
        self.assertEqual(visit.state, 'to_plan')

    def test_member_stats_and_actions(self):
        self.assertEqual(self.company.mt_worker_count, 1)
        for method in ('action_mt_open_workers', 'action_mt_open_overdue',
                       'action_mt_open_visits', 'action_mt_open_contributions'):
            action = getattr(self.company, method)()
            self.assertEqual(action['type'], 'ir.actions.act_window')


@tagged('post_install', '-at_install', 'medecine_travail')
class TestSurveillance(MtCommon):

    def test_periodicity_from_risks(self):
        self.assertEqual(self.worker.periodicity_months, 12)
        self.worker.risk_ids = [(4, self.chemical.id)]
        self.assertEqual(self.worker.periodicity_months, 6)
        self.worker.risk_ids = [(5, 0, 0)]
        self.assertEqual(self.worker.periodicity_months, 12)

    def test_new_hire_is_late_without_visit(self):
        self.assertFalse(self.worker.last_visit_date)
        self.assertEqual(self.worker.next_visit_date, date(2020, 1, 6))
        self.assertEqual(self.worker.surveillance_state, 'late')
        late = self.env['mt.worker'].search([('surveillance_state', '=', 'late')])
        self.assertIn(self.worker, late)

    def test_done_visit_sets_next_date_and_state(self):
        today = fields.Date.today()
        visit = self._visit(date_start=fields.Datetime.now() - timedelta(hours=2))
        visit.with_user(self.doctor).action_start()
        visit.with_user(self.doctor).aptitude = 'fit'
        visit.with_user(self.doctor).action_done()
        self.assertEqual(visit.state, 'done')
        self.assertEqual(self.worker.last_aptitude, 'fit')
        self.assertEqual(self.worker.next_visit_date, visit.next_visit_date)
        self.assertGreater(self.worker.next_visit_date, today + timedelta(days=300))
        self.assertEqual(self.worker.surveillance_state, 'ok')
        Worker = self.env['mt.worker']
        self.assertIn(self.worker, Worker.search([('surveillance_state', '=', 'ok')]))
        self.assertNotIn(self.worker, Worker.search([('surveillance_state', 'in', ['late', 'soon'])]))
        self.assertIn(self.worker, Worker.search([('surveillance_state', '!=', 'late')]))

    def test_soon_state(self):
        soon_worker = self.worker.copy({'name': 'Bientôt', 'hire_date': fields.Date.today() + timedelta(days=10)})
        self.assertEqual(soon_worker.surveillance_state, 'soon')
        self.assertIn(soon_worker, self.env['mt.worker'].search([('surveillance_state', '=', 'soon')]))

    def test_generate_due_visits_is_idempotent(self):
        Visit = self.env['mt.visit']
        Visit.generate_due_visits()
        due = Visit.search([('worker_id', '=', self.worker.id), ('state', '=', 'to_plan')])
        self.assertEqual(len(due), 1)
        self.assertEqual(due.visit_type, 'embauche')
        self.assertEqual(Visit.generate_due_visits(), 0)
        result = Visit.planning_generate_due()
        self.assertEqual(result['count'], 0)
        self.assertTrue(result['message'])

    def test_suspended_member_not_generated(self):
        self.company.membership_state = 'suspended'
        self.env['mt.visit'].generate_due_visits()
        self.assertFalse(self.env['mt.visit'].search([('worker_id', '=', self.worker.id)]))

    def test_cron_runs(self):
        cron = self.env.ref('medecine_travail.ir_cron_mt_generate_due_visits')
        cron.method_direct_trigger()
        self.assertTrue(self.worker.has_open_visit)


@tagged('post_install', '-at_install', 'medecine_travail')
class TestVisitWorkflow(MtCommon):

    def test_date_plans_visit(self):
        visit = self._visit()
        self.assertEqual(visit.state, 'to_plan')
        visit.date_start = self.slot
        self.assertEqual(visit.state, 'planned')
        self.assertEqual(visit.date_end, self.slot + timedelta(minutes=30))

    def test_doctor_overlap_is_refused(self):
        self._visit(date_start=self.slot)
        other = self.worker.copy({'name': 'Autre salarié'})
        with self.assertRaises(ValidationError):
            self.env['mt.visit'].create({'worker_id': other.id, 'date_start': self.slot + timedelta(minutes=15)})
        # Un autre médecin au même moment : accepté
        ok = self.env['mt.visit'].create({'worker_id': other.id, 'doctor_id': self.doctor2.id,
                                          'date_start': self.slot})
        self.assertEqual(ok.state, 'planned')
        # Juste après : accepté
        ok2 = self._visit(date_start=self.slot + timedelta(minutes=30))
        self.assertEqual(ok2.state, 'planned')

    def test_cancelled_visit_frees_slot(self):
        first = self._visit(date_start=self.slot)
        first.action_cancel()
        second = self._visit(date_start=self.slot)
        self.assertEqual(second.state, 'planned')

    def test_invalid_duration(self):
        with self.assertRaises(ValidationError):
            self._visit(date_start=self.slot, duration=0)

    def test_plan_requires_date(self):
        visit = self._visit()
        with self.assertRaises(UserError):
            visit.action_plan()

    def test_done_requires_aptitude_and_doctor(self):
        visit = self._visit(date_start=self.slot)
        with self.assertRaises(AccessError):
            visit.with_user(self.nurse).action_done()
        with self.assertRaises(UserError):
            visit.with_user(self.doctor).action_done()
        with self.assertRaises(AccessError):
            visit.with_user(self.secretary).write({'aptitude': 'fit'})
        visit.with_user(self.doctor).write({'aptitude': 'fit_reserve', 'restrictions': 'Port de protections auditives'})
        visit.with_user(self.doctor).action_done()
        self.assertEqual(visit.state, 'done')
        self.assertEqual(visit.next_visit_date, self.slot.date() + relativedelta(months=12))

    def test_temporary_unfit_short_delay(self):
        visit = self._visit(date_start=self.slot)
        visit.with_user(self.doctor).write({'aptitude': 'unfit_temp'})
        visit.with_user(self.doctor).action_done()
        self.assertLessEqual(visit.next_visit_date, self.slot.date() + relativedelta(months=1))

    def test_done_visit_is_protected(self):
        visit = self._visit(date_start=self.slot)
        visit.with_user(self.doctor).write({'aptitude': 'fit'})
        visit.with_user(self.doctor).action_done()
        with self.assertRaises(UserError):
            visit.unlink()
        with self.assertRaises(UserError):
            visit.action_cancel()
        with self.assertRaises(UserError):
            visit.action_reschedule()

    def test_absent_and_reschedule(self):
        visit = self._visit(date_start=self.slot)
        visit.action_absent()
        self.assertEqual(visit.state, 'absent')
        visit.action_reschedule()
        self.assertEqual(visit.state, 'to_plan')
        self.assertFalse(visit.date_start)

    def test_bmi(self):
        visit = self._visit(date_start=self.slot)
        visit.write({'weight': 80.0, 'height': 180.0})
        self.assertAlmostEqual(visit.bmi, 24.7, places=1)

    def test_visit_form_as_secretary(self):
        with Form(self.env['mt.visit'].with_user(self.secretary)) as form:
            form.worker_id = self.worker
            form.visit_type = 'embauche'
            form.date_start = self.slot
        visit = form.save()
        self.assertEqual(visit.state, 'planned')
        self.assertEqual(visit.doctor_id, self.doctor)


@tagged('post_install', '-at_install', 'medecine_travail')
class TestPlanningBoard(MtCommon):

    def test_get_planning_data(self):
        visit = self._visit(date_start=self.slot)
        backlog = self._visit()
        data = self.env['mt.visit'].with_user(self.secretary).get_planning_data(
            '2031-03-03 00:00:00', '2031-03-08 00:00:00', self.doctor.id, self.center.id)
        self.assertEqual([v['id'] for v in data['visits']], [visit.id])
        self.assertIn(backlog.id, [v['id'] for v in data['to_plan']])
        self.assertIn(self.doctor.id, [d['id'] for d in data['doctors']])
        self.assertEqual(data['hours'], [8, 17])
        self.assertNotIn(self.env.ref('base.user_admin').id, [d['id'] for d in data['doctors']])
        card = data['visits'][0]
        self.assertEqual(card['worker'], 'Salarié Test')
        self.assertEqual(card['start'], '2031-03-04 08:00:00')

    def test_schedule_from_board(self):
        backlog = self._visit()
        Visit = self.env['mt.visit'].with_user(self.secretary)
        result = Visit.planning_schedule(backlog.id, '2031-03-05 09:00:00', self.doctor.id)
        self.assertTrue(result['ok'], result.get('message'))
        self.assertEqual(backlog.state, 'planned')
        self.assertEqual(result['visit']['start'], '2031-03-05 09:00:00')

    def test_schedule_conflict_returns_message(self):
        self._visit(date_start=self.slot)
        other = self.worker.copy({'name': 'Autre salarié'})
        backlog = self.env['mt.visit'].create({'worker_id': other.id})
        result = self.env['mt.visit'].with_user(self.secretary).planning_schedule(
            backlog.id, fields.Datetime.to_string(self.slot), self.doctor.id)
        self.assertFalse(result['ok'])
        self.assertIn('Dr Test', result['message'])
        self.assertEqual(backlog.state, 'to_plan')
        self.assertFalse(backlog.date_start)

    def test_schedule_refuses_done_or_missing(self):
        Visit = self.env['mt.visit']
        self.assertFalse(Visit.planning_schedule(999999999, '2031-03-05 09:00:00')['ok'])
        visit = self._visit(date_start=self.slot)
        visit.with_user(self.doctor).write({'aptitude': 'fit'})
        visit.with_user(self.doctor).action_done()
        self.assertFalse(Visit.planning_schedule(visit.id, '2031-03-06 09:00:00')['ok'])


@tagged('post_install', '-at_install', 'medecine_travail')
class TestMedicalSecrecy(MtCommon):

    def test_secretary_and_manager_cannot_read_medical_file(self):
        file = self.env['mt.medical.file'].create({'worker_id': self.worker.id, 'allergies': 'Pénicilline'})
        for user in (self.secretary, self.manager):
            with self.assertRaises(AccessError):
                file.with_user(user).read(['allergies'])
            with self.assertRaises(UserError):
                self.worker.with_user(user).action_open_medical_file()

    def test_medical_fields_hidden_from_secretary(self):
        visit = self._visit(date_start=self.slot)
        visit.write({'weight': 70.0, 'medical_conclusion': 'RAS'})
        as_secretary = visit.with_user(self.secretary)
        self.assertEqual(as_secretary.read(['name'])[0]['name'], visit.name)
        with self.assertRaises(AccessError):
            as_secretary.read(['medical_conclusion'])
        self.assertNotIn('weight', as_secretary.fields_get())
        self.assertIn('weight', visit.with_user(self.nurse).fields_get())

    def test_nurse_opens_medical_file_and_access_is_logged(self):
        action = self.worker.with_user(self.nurse).action_open_medical_file()
        file = self.env['mt.medical.file'].browse(action['res_id'])
        self.assertEqual(file.worker_id, self.worker)
        # Ouverture du formulaire
        file.with_user(self.nurse).web_read({'allergies': {}})
        logs = self.env['mt.access.log'].search([('file_id', '=', file.id)])
        self.assertEqual(set(logs.mapped('action')), {'create', 'read'})
        self.assertEqual(set(logs.mapped('user_id').ids), {self.nurse.id})
        # Le journal est consultable par le médecin, pas par l'infirmière
        self.assertTrue(self.env['mt.access.log'].with_user(self.doctor).search_count([('file_id', '=', file.id)]))
        with self.assertRaises(AccessError):
            self.env['mt.access.log'].with_user(self.nurse).search([])
        with self.assertRaises(AccessError):
            logs.with_user(self.doctor).unlink()
        # Un second clic réutilise le même dossier
        again = self.worker.with_user(self.nurse).action_open_medical_file()
        self.assertEqual(again['res_id'], file.id)

    def test_save_logs_write_once(self):
        file = self.env['mt.medical.file'].with_user(self.doctor).create({'worker_id': self.worker.id})
        file.with_user(self.doctor).web_save({'allergies': 'Aucune'}, {'allergies': {}})
        actions = self.env['mt.access.log'].search([('file_id', '=', file.id)]).mapped('action')
        self.assertEqual(sorted(actions), ['create', 'write'])

    @mute_logger('odoo.sql_db')
    def test_one_file_per_worker(self):
        self.env['mt.medical.file'].create({'worker_id': self.worker.id})
        with self.assertRaises(Exception), self.cr.savepoint():
            self.env['mt.medical.file'].create({'worker_id': self.worker.id})


@tagged('post_install', '-at_install', 'medecine_travail')
class TestContributions(MtCommon):

    def test_contribution_flow(self):
        Contribution = self.env['mt.contribution'].with_user(self.secretary)
        year = fields.Date.today().year
        self.env['mt.contribution'].search([('year', '=', year)]).unlink()
        res = self.env['mt.contribution'].with_user(self.manager).action_generate_year()
        self.assertEqual(res['tag'], 'display_notification')
        contrib = Contribution.search([('employer_id', '=', self.company.id), ('year', '=', year)])
        self.assertEqual(len(contrib), 1)
        self.assertEqual(contrib.headcount, 1)
        self.assertEqual(contrib.amount, contrib.unit_amount)
        self.assertEqual(contrib.currency_id, self.env.ref('base.TND'))
        res = self.env['mt.contribution'].with_user(self.manager).action_generate_year()
        self.assertEqual(res['params']['type'], 'info')
        contrib.action_call()
        self.assertEqual(contrib.state, 'called')
        self.assertEqual(contrib.due_date, date(year, 3, 31))
        contrib.due_date = fields.Date.today() - timedelta(days=1)
        self.assertTrue(contrib.is_overdue)
        self.assertIn(contrib, Contribution.search([('is_overdue', '=', True)]))
        self.assertNotIn(contrib, Contribution.search([('is_overdue', '=', False)]))
        contrib.action_paid()
        self.assertEqual(contrib.state, 'paid')
        self.assertFalse(contrib.is_overdue)
        with self.assertRaises(UserError):
            contrib.action_cancel()

    def test_rate_setting(self):
        settings = self.env['res.config.settings'].create({'mt_contribution_rate': 42.0})
        settings.execute()
        contrib = self.env['mt.contribution'].create({
            'employer_id': self.company.id, 'year': 2031, 'headcount': 10})
        self.assertEqual(contrib.amount, 420.0)

    @mute_logger('odoo.sql_db')
    def test_unique_per_year(self):
        self.env['mt.contribution'].create({'employer_id': self.company.id, 'year': 2032, 'headcount': 1})
        with self.assertRaises(Exception), self.cr.savepoint():
            self.env['mt.contribution'].create({'employer_id': self.company.id, 'year': 2032, 'headcount': 1})


@tagged('post_install', '-at_install', 'medecine_travail')
class TestDashboardAndReports(MtCommon):

    def _done_visit_yesterday(self, conclusion='RAS'):
        day = fields.Date.context_today(self.env['mt.visit']) - timedelta(days=1)
        visit = self._visit(date_start=datetime.combine(day, datetime.min.time()) + timedelta(hours=8))
        visit.with_user(self.doctor).write({'aptitude': 'fit', 'medical_conclusion': conclusion})
        visit.with_user(self.doctor).action_done()
        return visit, day

    def test_dashboard_for_each_role(self):
        visit, day = self._done_visit_yesterday()
        period = {'date_from': fields.Date.to_string(day - timedelta(days=40)), 'date_to': fields.Date.to_string(day)}
        for user in (self.secretary, self.nurse, self.doctor, self.manager):
            Dashboard = self.env['mt.dashboard'].with_user(user)
            filters = Dashboard.get_filters()
            self.assertIn(self.doctor.id, [d['id'] for d in filters['doctors']])
            self.assertEqual(filters['default_doctor_id'], user.id if user == self.doctor else False)
            data = Dashboard.get_dashboard(**period)
            self.assertEqual(len(data['monthly']), 12)
            self.assertEqual(data['monthly'][-1]['key'], day.strftime('%Y-%m'))
            kpis = data['kpis']
            self.assertGreaterEqual(kpis['done'], 1)
            self.assertGreaterEqual(kpis['workers'], 1)
            self.assertGreaterEqual(kpis['late'], kpis['late_unplanned'])
            self.assertEqual(sum(s['count'] for s in data['journey']['stages']), data['journey']['total'])
            self.assertIn(self.doctor.id, [d['id'] for d in data['doctors']])
            self.assertEqual(len(data['aptitude']), 4)
            # Chaque détail compte exactement les fiches que « Voir la liste » ouvre
            for kind, extra in (('visits', {}), ('visits', {'state': 'absent'}), ('visits', {'state': 'to_plan'}),
                                ('visits', {'month': day.strftime('%Y-%m'), 'doctor_id': self.doctor.id}),
                                ('visits', {'aptitude': 'fit', 'employer_id': self.company.id}),
                                ('workers', {}), ('workers', {'stage': 'late_all'}), ('workers', {'stage': 'ok'}),
                                ('workers', {'risk_id': self.noise.id, 'employer_id': self.company.id}),
                                ('contributions', {}), ('contributions', {'state': 'overdue'})):
                drill = Dashboard.get_drill(kind, extra=extra, **period)
                action = Dashboard.get_drill_action(kind, extra=extra, title='Détail', **period)
                self.assertEqual(self.env[action['res_model']].with_user(user).search_count(action['domain']),
                                 drill['total'], (user.login, kind, extra))
            mine = Dashboard.get_drill('visits', extra={'employer_id': self.company.id}, **period)
            self.assertEqual(mine['total'], 1)
            self.assertEqual(mine['by_doctor'][0]['id'], self.doctor.id)
            sheet = Dashboard.export_xlsx([{'name': 'Indicateurs / test', 'columns': ['A', 'B'],
                                            'rows': [['x', 1], ['y', 2.5]]}], 'Indicateurs')
            self.assertEqual(sheet['filename'], 'Indicateurs.xlsx')
            self.assertTrue(base64.b64decode(sheet['data']).startswith(b'PK'))

    def test_dashboard_scope_and_errors(self):
        visit, day = self._done_visit_yesterday()
        period = {'date_from': fields.Date.to_string(day), 'date_to': fields.Date.to_string(day)}
        Dashboard = self.env['mt.dashboard'].with_user(self.manager)
        other = Dashboard.get_dashboard(doctor_id=self.doctor2.id, **period)
        self.assertNotIn(self.doctor.id, [d['id'] for d in other['doctors']])
        center = Dashboard.get_dashboard(center_id=self.center.id, **period)
        self.assertEqual(center['kpis']['done'], 1)
        self.assertEqual(center['scope']['center'], 'Centre Test')
        # Une période à l'envers est remise dans l'ordre
        swapped = Dashboard.get_dashboard(date_from=period['date_to'],
                                          date_to=fields.Date.to_string(day - timedelta(days=3)))
        self.assertLessEqual(swapped['scope']['date_from'], swapped['scope']['date_to'])
        with self.assertRaises(UserError):
            Dashboard.get_drill('unknown')

    def test_detail_export_has_no_medical_data(self):
        visit, day = self._done_visit_yesterday('SECRET-MEDICAL-XYZ')
        period = {'date_from': fields.Date.to_string(day), 'date_to': fields.Date.to_string(day)}
        for user in (self.secretary, self.doctor):
            for kind in ('visits', 'workers'):
                result = self.env['mt.dashboard'].with_user(user).export_detail(
                    kind, extra={'employer_id': self.company.id}, title='Détail', **period)
                with zipfile.ZipFile(io.BytesIO(base64.b64decode(result['data']))) as book:
                    content = ''.join(book.read(name).decode() for name in book.namelist() if name.endswith('.xml'))
                self.assertIn('Salarié Test', content)
                self.assertNotIn('SECRET-MEDICAL-XYZ', content)
                self.assertNotIn('Bruit', content)

    def test_reports_render(self):
        visit = self._visit(date_start=self.slot)
        Report = self.env['ir.actions.report']
        html, _ = Report._render_qweb_html('medecine_travail.report_mt_convocation', visit.ids)
        self.assertIn('Salarié Test', html.decode())
        visit.with_user(self.doctor).write({'aptitude': 'fit_reserve', 'restrictions': 'Pas de travail en hauteur',
                                            'medical_conclusion': 'SECRET-MEDICAL-XYZ'})
        visit.with_user(self.doctor).action_done()
        html, _ = Report._render_qweb_html('medecine_travail.report_mt_aptitude', visit.ids)
        content = html.decode()
        self.assertIn('Pas de travail en hauteur', content)
        # La fiche d'aptitude remise à l'employeur ne contient aucune donnée médicale
        self.assertNotIn('SECRET-MEDICAL-XYZ', content)
        action = visit.with_context(discard_logo_check=True).action_print_aptitude()
        self.assertEqual(action['report_name'], 'medecine_travail.report_mt_aptitude')

    def test_print_guards(self):
        visit = self._visit()
        with self.assertRaises(UserError):
            visit.action_print_convocation()
        with self.assertRaises(UserError):
            visit.action_print_aptitude()


@tagged('post_install', '-at_install', 'medecine_travail')
class TestViews(MtCommon):

    def test_all_views_render_for_each_role(self):
        models = ['mt.visit', 'mt.worker', 'mt.medical.file', 'mt.contribution', 'mt.center', 'mt.risk',
                  'mt.access.log', 'res.partner']
        views = self.env['ir.ui.view'].search([('model', 'in', models), ('type', '!=', 'qweb'),
                                               ('inherit_id', '=', False)])
        self.assertTrue(views)
        for user in (self.secretary, self.doctor, self.manager):
            for model in ['mt.visit', 'mt.worker', 'mt.contribution', 'res.partner']:
                for view_type in ('list', 'form', 'search', 'kanban'):
                    self.env[model].with_user(user).get_views([(False, view_type)])
            for view in views.filtered(lambda v: v.model == 'mt.visit'):
                self.env['mt.visit'].with_user(user).get_views([(view.id, view.type)])

    def test_menus_visible_per_role(self):
        root = self.env.ref('medecine_travail.menu_mt_root')
        def visible(user):
            return self.env['ir.ui.menu'].with_user(user)._visible_menu_ids()
        self.assertIn(root.id, visible(self.secretary))
        files_menu = self.env.ref('medecine_travail.menu_mt_medical')
        self.assertNotIn(files_menu.id, visible(self.secretary))
        self.assertNotIn(files_menu.id, visible(self.manager))
        self.assertIn(files_menu.id, visible(self.nurse))


@tagged('post_install', '-at_install', 'medecine_travail')
class TestDemoSetting(MtCommon):

    def test_demo_setting_state_and_access(self):
        module = self.env['ir.module.module'].search([('name', '=', 'medecine_travail_demo')])
        settings = self.env['res.config.settings'].create({})
        if not module:
            self.assertEqual(settings.mt_demo_state, 'missing')
        else:
            self.assertEqual(settings.mt_demo_state,
                             'installed' if module.state == 'installed' else 'available')
        # Charger la démo installe un module : réservé aux administrateurs
        manager_settings = self.env['res.config.settings'].with_user(self.manager)
        with self.assertRaises(AccessError):
            manager_settings.browse(settings.id).action_mt_load_demo()

    def test_core_module_has_no_demo_records(self):
        """Le module principal ne crée plus aucune donnée de démonstration."""
        demo_data = self.env['ir.model.data'].search([
            ('module', '=', 'medecine_travail'),
            ('model', 'in', ('res.users', 'mt.center', 'mt.worker', 'res.partner', 'mt.visit')),
        ])
        self.assertFalse(demo_data)

    def test_cnss_and_fiscal_ids_are_searchable(self):
        self.company.write({'vat': '1234567A/A/M/000', 'cnss_number': '12345678-12'})
        self.worker.cnss_number = '87654321-21'
        Partner = self.env['res.partner']
        self.assertIn(self.company, Partner.search([('cnss_number', 'ilike', '12345678')]))
        self.assertIn(self.worker, self.env['mt.worker'].search([('cnss_number', '=', '87654321-21')]))
