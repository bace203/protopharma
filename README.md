# Médecine du Travail — prototype Odoo 18

Prototype d'un système d'information pour un service de santé au travail inter-entreprises :
suivi médical des salariés des entreprises adhérentes, planning des visites, dossier médical
protégé par le secret médical, cotisations et pilotage.

Modules (Odoo 18 Community) :

* `medecine_travail` : le module métier (dépendances : `base`, `mail`, `web`), sans aucune donnée de démonstration.
* `medecine_travail_demo` : les données de démonstration, à charger depuis les paramètres.

## Fonctionnalités

| Domaine | Ce que fait le prototype |
|---|---|
| **Tableau de bord** | Indicateurs cliquables comparés à l'an dernier (visites réalisées, taux d'aptitude, taux d'absence, suivis en retard, visites à planifier, cotisations encaissées), filtres centre, médecin et période (ce mois, 3 mois, année, 12 mois ou dates libres), trois vues (vue d'ensemble, activité médicale, entreprises & cotisations). Chaque chiffre, barre ou part ouvre un panneau de détail qui descend niveau par niveau (médecin, entreprise, type, secteur, risque…) avec fil d'Ariane, « Voir la liste » et export Excel. Chaque bloc s'agrandit en plein écran et s'exporte en Excel (chiffres affichés ou fiches détaillées, sans donnée médicale). Blocs masquables avec « Personnaliser ». |
| **Planning des visites** | Vue semaine par médecin et par centre, glisser-déposer depuis la liste « À planifier » ou d'un créneau à l'autre (pas de 15 min), contrôle des conflits d'agenda du médecin, recherche, génération des visites dues. Également : calendrier, kanban par état, liste. |
| **Visites médicales** | Embauche, périodique, reprise, pré-reprise, à la demande. Cycle : à planifier → planifiée → en cours → terminée (ou absent / annulée). Seul le médecin rend l'avis d'aptitude et clôture la visite ; la prochaine échéance est calculée automatiquement selon les risques du poste. |
| **Entreprises adhérentes** | Fiche adhérent (n° d'adhésion, secteur, niveau de risque, centre et médecin référents), compteurs salariés / retards / visites / cotisations dues. |
| **Salariés suivis** | Poste, risques professionnels, périodicité de surveillance (la plus courte des risques), état du suivi (à jour, bientôt, en retard). |
| **Dossier médical** | Antécédents, allergies, traitements, vaccinations, constantes et examen clinique des visites. Réservé au personnel médical, avec **journal des accès** (consultation, création, modification, utilisateur, adresse IP). |
| **Cotisations** | Génération annuelle par entreprise (effectif × tarif paramétrable), appel, encaissement, relances en retard, analyse croisée. |
| **Documents** | Convocation à une visite et fiche d'aptitude (sans aucune donnée médicale) au format PDF. |
| **Automatisation** | Tâche planifiée quotidienne qui crée les visites à planifier pour les échéances des 30 prochains jours. |

## Rôles et secret médical

| Rôle | Accès |
|---|---|
| Secrétariat | Adhérents, salariés, planning, cotisations. **Aucune donnée médicale.** |
| Infirmier(e) | + dossiers médicaux et constantes des visites. |
| Médecin du travail | + avis d'aptitude, clôture des visites, journal des accès. |
| Direction | Pilotage, cotisations, configuration. **Aucune donnée médicale.** |

Les champs médicaux sont protégés au niveau du serveur (droits d'accès et champs restreints par groupe),
pas seulement masqués dans l'écran.

## Installation

```bash
# Ajouter le dossier de ce dépôt à addons_path, puis :
odoo-bin -c odoo.conf -d demo_mt -i medecine_travail
```

### Données de démonstration

Dans **Paramètres > Médecine du Travail > Démonstration**, le bouton **Charger les données de démonstration**
(administrateur uniquement) installe `medecine_travail_demo`. Cela fonctionne aussi sur une base créée
sans données de démonstration. En ligne de commande : `-i medecine_travail_demo`.

La démonstration est un service de santé au travail **entièrement fictif** du Sahel tunisien, en français
et en dinars :

* 4 centres (Sousse, Msaken, Monastir, Enfidha), 3 médecins, une infirmière, le secrétariat et la direction ;
* 11 entreprises adhérentes typiques de la région (confection à Ksar Hellal et Moknine, huilerie à Msaken,
  plasturgie à Monastir, câblage automobile et logistique à Enfidha, hôtellerie à El Kantaoui, clinique à
  Sahloul, BTP, centre d'appels, transport depuis Sfax), avec matricule fiscal, n° CNSS, adresse, code postal
  et téléphone au format tunisien ;
* 142 salariés (CIN, n° d'assuré CNSS, mobile +216) avec leur dossier médical, leurs risques et vaccinations ;
* deux ans de visites pour comparer avec l'année précédente : tous les types de visite et tous les avis
  (apte, apte avec réserves, inapte temporaire, inapte définitif avec proposition de reclassement),
  absences, reprise après arrêt, contrôle programmé après une inaptitude temporaire ;
* le planning de la semaine passée, en cours et suivante (jours fériés tunisiens laissés libres),
  des visites en retard et à planifier ;
* les cotisations payées, appelées, en retard et préparées pour l'année suivante, dont un adhérent suspendu
  pour impayés ;
* un journal des accès aux dossiers médicaux sur six semaines.

Les dates sont calculées par rapport au jour du chargement.

### Comptes de démonstration

| Identifiant | Mot de passe | Rôle |
|---|---|---|
| `admin` | `admin` | Administrateur (tous les droits) |
| `dr.bensalem`, `dr.trabelsi`, `dr.jaziri` | identique à l'identifiant | Médecins du travail |
| `infirmiere` | `infirmiere` | Infirmière |
| `secretariat` | `secretariat` | Secrétariat |
| `direction` | `direction` | Direction |

Le compte administrateur a tous les droits mais n'apparaît pas dans les listes de médecins.

### Impression PDF

Comme pour tout Odoo, utilisez la version de wkhtmltopdf recommandée par Odoo (0.12.6 « with patched qt »)
pour avoir l'en-tête et le pied de page de la société sur les documents.

## Tests

```bash
odoo-bin -c odoo.conf -d demo_mt -u medecine_travail,medecine_travail_demo --test-enable \
    --test-tags /medecine_travail,/medecine_travail_demo --stop-after-init
```

`medecine_travail` : 49 tests (calcul des échéances, cycle des visites, conflits d'agenda, planning,
secret médical par rôle, journal des accès, cotisations, tableau de bord, documents, vues et menus par rôle,
paramètres). `medecine_travail_demo` : 8 tests sur le contenu de la démonstration (tous les cas présents,
formats tunisiens, aucun rendez-vous un week-end ou un jour férié, aucun double rendez-vous, comptes et rôles).
