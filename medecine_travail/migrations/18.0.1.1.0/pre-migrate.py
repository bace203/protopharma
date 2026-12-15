"""Les données de démonstration sont passées dans le module medecine_travail_demo.

Sur une base qui les contenait déjà, on rattache leurs identifiants XML au nouveau
module (pour qu'Odoo ne cherche pas à les supprimer) et on marque ce module à installer :
il est installé dans la même mise à jour, sans recréer les données."""

DEMO_XMLIDS = (
    'user_dr_bensalem', 'user_dr_trabelsi', 'user_dr_jaziri', 'user_nurse', 'user_secretary',
    'user_director', 'center_sousse', 'center_msaken', 'center_enfidha',
)


def migrate(cr, version):
    names = list(DEMO_XMLIDS) + ['%s_res_partner' % name for name in DEMO_XMLIDS if name.startswith('user_')]
    cr.execute("""
        UPDATE ir_model_data SET module = 'medecine_travail_demo'
         WHERE module = 'medecine_travail' AND name = ANY(%s)
    """, [names])
    if not cr.rowcount:
        return
    cr.execute("""
        UPDATE ir_module_module SET state = 'to install'
         WHERE name = 'medecine_travail_demo' AND state = 'uninstalled'
    """)
