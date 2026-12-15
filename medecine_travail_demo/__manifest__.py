{
    'name': 'Médecine du Travail — données de démonstration',
    'version': '18.0.1.0.0',
    'category': 'Services/Health',
    'summary': "Service de santé au travail fictif du Sahel tunisien, pour essayer le module Médecine du Travail",
    'description': """
Données de démonstration pour Médecine du Travail
=================================================

Se charge depuis Paramètres > Médecine du Travail > Données de démonstration,
y compris sur une base créée sans données de démonstration.

Toutes les données sont fictives : centres de Sousse, Msaken, Monastir et Enfidha,
médecins, infirmière, secrétariat, direction, entreprises adhérentes du Sahel,
salariés et dossiers médicaux, deux ans de visites, planning, cotisations.
    """,
    'author': 'SRA Intégration',
    'website': 'https://www.sra-tunisie.com/',
    'license': 'LGPL-3',
    'depends': ['medecine_travail'],
    'data': [
        'data/mt_demo_data.xml',
    ],
    'installable': True,
    'application': False,
}
