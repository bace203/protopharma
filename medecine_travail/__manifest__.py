{
    'name': 'Médecine du Travail',
    'version': '18.0.1.0.0',
    'category': 'Services/Health',
    'summary': "Suivi médical des salariés, planning des visites, entreprises adhérentes et pilotage",
    'description': """
Médecine du Travail — prototype
===============================

Prototype de système d'information pour un service de santé au travail :

* Entreprises adhérentes, salariés suivis et cotisations annuelles
* Dossier médical protégé par le secret médical, avec journal des consultations
* Visites médicales : embauche, périodique, reprise, pré-reprise, à la demande
* Planning visuel des visites par médecin (glisser-déposer)
* Génération automatique des visites périodiques dues
* Fiche d'aptitude et convocation imprimables
* Tableau de bord de pilotage et analyses
    """,
    'author': 'SRA Intégration',
    'website': 'https://www.sra-tunisie.com/',
    'license': 'LGPL-3',
    'depends': ['base', 'mail', 'web'],
    'data': [
        'security/mt_security.xml',
        'security/ir.model.access.csv',
        'data/mt_sequence_data.xml',
        'data/mt_risk_data.xml',
        'data/mt_cron_data.xml',
        'report/mt_reports.xml',
        'report/mt_report_templates.xml',
        'views/mt_center_views.xml',
        'views/mt_risk_views.xml',
        'views/res_partner_views.xml',
        'views/mt_worker_views.xml',
        'views/mt_medical_file_views.xml',
        'views/mt_visit_views.xml',
        'views/mt_contribution_views.xml',
        'views/mt_access_log_views.xml',
        'views/res_config_settings_views.xml',
        'views/mt_menus.xml',
    ],
    'demo': [
        'demo/mt_demo.xml',
    ],
    'assets': {
        'web.assets_backend': [
            'medecine_travail/static/src/scss/mt_common.scss',
            'medecine_travail/static/src/dashboard/mt_charts.js',
            'medecine_travail/static/src/dashboard/mt_export.js',
            'medecine_travail/static/src/dashboard/mt_drill_panel.js',
            'medecine_travail/static/src/dashboard/mt_drill_panel.xml',
            'medecine_travail/static/src/dashboard/mt_dashboard.js',
            'medecine_travail/static/src/dashboard/mt_dashboard.xml',
            'medecine_travail/static/src/dashboard/mt_dashboard.scss',
            'medecine_travail/static/src/js/mt_planning_board.js',
            'medecine_travail/static/src/xml/mt_planning_board.xml',
            'medecine_travail/static/src/scss/mt_planning_board.scss',
        ],
    },
    'application': True,
    'installable': True,
}
