from datetime import datetime

from odoo.tests import HttpCase, new_test_user, tagged
from odoo.tools import mute_logger


@tagged('post_install', '-at_install', 'medecine_travail')
class TestHttpFlows(HttpCase):
    """Parcours réels à travers le serveur HTTP : connexion, client web, appels JSON-RPC par rôle."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.doctor = new_test_user(cls.env, 'mt_http_doctor', password='mt_http_doctor',
                                   groups='medecine_travail.group_mt_doctor', name='Dr Http', tz='Africa/Tunis')
        cls.secretary = new_test_user(cls.env, 'mt_http_secretary', password='mt_http_secretary',
                                      groups='medecine_travail.group_mt_secretary', name='Secrétariat Http')
        cls.company = cls.env['res.partner'].create({
            'name': 'Entreprise Http', 'is_company': True, 'is_member_company': True,
            'mt_doctor_id': cls.doctor.id,
        })
        cls.worker = cls.env['mt.worker'].create({'name': 'Salarié Http', 'employer_id': cls.company.id,
                                                  'hire_date': '2020-05-20'})
        cls.file = cls.env['mt.medical.file'].create({'worker_id': cls.worker.id, 'allergies': 'Latex'})

    def _call(self, model, method, *args, **kwargs):
        return self.make_jsonrpc_request(f'/web/dataset/call_kw/{model}/{method}', {
            'model': model, 'method': method, 'args': list(args), 'kwargs': kwargs,
        })

    def test_web_client_loads(self):
        self.authenticate('mt_http_secretary', 'mt_http_secretary')
        response = self.url_open('/odoo')
        self.assertEqual(response.status_code, 200)
        self.assertIn('web.assets_web', response.text)
        menus = self.url_open('/web/webclient/load_menus/1').json()
        names = {menu['name'] for menu in menus.values() if isinstance(menu, dict) and menu.get('name')}
        self.assertIn('Médecine du Travail', names)
        self.assertIn('Planning des visites', names)
        self.assertNotIn('Journal des accès', names)

    def test_actions_load_for_secretary(self):
        self.authenticate('mt_http_secretary', 'mt_http_secretary')
        for xmlid in ('action_mt_planning_board', 'action_mt_dashboard', 'action_mt_visit',
                      'action_mt_member', 'action_mt_worker', 'action_mt_contribution'):
            action = self.make_jsonrpc_request('/web/action/load', {'action_id': f'medecine_travail.{xmlid}'})
            self.assertTrue(action.get('type'), xmlid)

    def test_secretary_plans_from_board_over_http(self):
        self.authenticate('mt_http_secretary', 'mt_http_secretary')
        data = self._call('mt.visit', 'get_planning_data', '2031-06-02 00:00:00', '2031-06-07 00:00:00')
        self.assertIn('visits', data)
        self._call('mt.visit', 'planning_generate_due')
        visit = self.env['mt.visit'].search([('worker_id', '=', self.worker.id), ('state', '=', 'to_plan')])
        self.assertEqual(len(visit), 1)
        result = self._call('mt.visit', 'planning_schedule', visit.id, '2031-06-03 08:00:00', self.doctor.id)
        self.assertTrue(result['ok'], result)
        visit.invalidate_recordset()
        self.assertEqual(visit.state, 'planned')
        self.assertEqual(visit.date_start, datetime(2031, 6, 3, 8, 0))
        dashboard = self._call('mt.dashboard', 'get_dashboard')
        self.assertIn('kpis', dashboard)
        drill = self._call('mt.dashboard', 'get_drill', 'workers', extra={'employer_id': self.worker.employer_id.id})
        self.assertEqual(drill['total'], 1)

    @mute_logger('odoo.http', 'odoo.addons.base.models.ir_model')
    def test_secretary_blocked_from_medical_file_over_http(self):
        self.authenticate('mt_http_secretary', 'mt_http_secretary')
        with self.assertRaises(Exception):
            self._call('mt.medical.file', 'web_read', [self.file.id], specification={'allergies': {}})

    def test_doctor_form_open_is_logged_over_http(self):
        self.authenticate('mt_http_doctor', 'mt_http_doctor')
        before = self.env['mt.access.log'].search_count([('file_id', '=', self.file.id), ('action', '=', 'read')])
        # Aucun avertissement : la lecture doit partir directement sur un curseur en écriture
        with self.assertNoLogs('odoo.http', level='WARNING'):
            records = self._call('mt.medical.file', 'web_read', [self.file.id],
                                 specification={'allergies': {}, 'worker_id': {'fields': {'display_name': {}}}})
        self.assertEqual(records[0]['allergies'], 'Latex')
        after = self.env['mt.access.log'].search([('file_id', '=', self.file.id), ('action', '=', 'read')])
        self.assertEqual(len(after), before + 1)
        self.assertEqual(after[:1].user_id, self.doctor)
        self.assertTrue(after[:1].ip_address)

    def test_reports_over_http(self):
        visit = self.env['mt.visit'].create({'worker_id': self.worker.id, 'date_start': datetime(2031, 6, 4, 9, 0)})
        self.authenticate('mt_http_secretary', 'mt_http_secretary')
        response = self.url_open(f'/report/html/medecine_travail.report_mt_convocation/{visit.id}')
        self.assertEqual(response.status_code, 200)
        self.assertIn('Salarié Http', response.text)
