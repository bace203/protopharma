"""Génération de données de démonstration réalistes (dates relatives à aujourd'hui)."""
import random
from datetime import date, datetime, time, timedelta

import pytz
from dateutil.relativedelta import relativedelta

from odoo import api, fields, models

FIRST_M = ['Mohamed', 'Ahmed', 'Ali', 'Youssef', 'Mehdi', 'Hamza', 'Skander', 'Walid', 'Anis', 'Bilel',
           'Karim', 'Slim', 'Nabil', 'Fares', 'Omar', 'Riadh', 'Hatem', 'Sofiene', 'Amine', 'Chokri',
           'Mourad', 'Lotfi', 'Kais', 'Wassim', 'Aymen', 'Haythem', 'Marouane', 'Seifeddine', 'Nizar', 'Taoufik']
FIRST_F = ['Amira', 'Salma', 'Ines', 'Rim', 'Mariem', 'Sana', 'Olfa', 'Hela', 'Nour', 'Asma',
           'Yosra', 'Emna', 'Khadija', 'Fatma', 'Sarra', 'Wafa', 'Imen', 'Rania', 'Houda', 'Samia',
           'Najet', 'Mouna', 'Chaima', 'Ons', 'Hajer', 'Dorra', 'Afef', 'Zeineb']
LAST = ['Ben Ali', 'Kefi', 'Gharbi', 'Jebali', 'Mejri', 'Hammami', 'Bouazizi', 'Chaabane', 'Sassi',
        'Dridi', 'Ayari', 'Khelifi', 'Zouari', 'Baccouche', 'Ferchichi', 'Haddad', 'Mabrouk', 'Saidi',
        'Toumi', 'Kammoun', 'Ben Romdhane', 'Ouertani', 'Belhadj', 'Nasri', 'Mansouri', 'Rekik',
        'Ben Hassine', 'Ben Amor', 'Bouslama', 'Guesmi', 'Laabidi', 'Sfar', 'Ben Youssef', 'Karoui',
        'Mahjoub', 'Hadj Kacem', 'Ben Salah', 'Chelbi', 'Abdelli', 'Bouhlel', 'Zghal', 'Masmoudi', 'Ellouze',
        'Ben Mansour', 'Hamrouni', 'Jlassi', 'Mrad', 'Souissi', 'Ghodbane', 'Krichen']

JOBS = {
    'textile': [('Opératrice de confection', ['risk_manual', 'risk_noise']), ('Coupeur', ['risk_manual']),
                ('Repasseuse', ['risk_heat', 'risk_manual']), ('Chef d\'atelier', ['risk_stress']),
                ('Agent de teinture', ['risk_chemical', 'risk_heat']), ('Contrôleuse qualité', ['risk_screen'])],
    'agrifood': [('Opérateur de trituration', ['risk_noise', 'risk_manual', 'risk_heat']),
                 ('Agent de conditionnement', ['risk_manual']), ('Technicien qualité', ['risk_biological']),
                 ('Cariste', ['risk_driving', 'risk_manual']), ('Agent de nettoyage industriel', ['risk_chemical'])],
    'construction': [('Maçon', ['risk_height', 'risk_dust', 'risk_manual']), ('Ferrailleur', ['risk_manual', 'risk_vibration']),
                     ('Grutier', ['risk_height', 'risk_driving']), ('Conducteur d\'engins', ['risk_driving', 'risk_vibration', 'risk_noise']),
                     ('Chef de chantier', ['risk_stress', 'risk_height'])],
    'tourism': [('Réceptionniste', ['risk_screen', 'risk_night']), ('Cuisinier', ['risk_heat', 'risk_manual']),
                ('Femme de chambre', ['risk_manual', 'risk_chemical']), ('Serveur', ['risk_manual', 'risk_night']),
                ('Maître-nageur', ['risk_heat']), ('Agent de maintenance', ['risk_height'])],
    'health': [('Infirmier(ère)', ['risk_biological', 'risk_night']), ('Aide-soignant(e)', ['risk_biological', 'risk_manual']),
               ('Technicien de laboratoire', ['risk_biological', 'risk_chemical']), ('Secrétaire médicale', ['risk_screen']),
               ('Manipulateur radio', ['risk_cmr'])],
    'industry': [('Opératrice de câblage', ['risk_manual', 'risk_screen']), ('Soudeur', ['risk_noise', 'risk_chemical', 'risk_heat']),
                 ('Régleur de presses à injecter', ['risk_noise', 'risk_heat']), ('Peintre industriel', ['risk_cmr', 'risk_chemical']),
                 ('Technicien de maintenance', ['risk_height', 'risk_noise']), ('Magasinier', ['risk_manual'])],
    'transport': [('Chauffeur poids lourd', ['risk_driving', 'risk_night']), ('Chauffeur livreur', ['risk_driving', 'risk_manual']),
                  ('Mécanicien', ['risk_noise', 'risk_chemical']), ('Agent d\'exploitation', ['risk_screen', 'risk_stress'])],
    'trade': [('Préparateur de commandes', ['risk_manual']), ('Cariste', ['risk_driving', 'risk_manual']),
              ('Chef d\'équipe logistique', ['risk_stress', 'risk_night']), ('Agent de quai', ['risk_manual', 'risk_heat'])],
    'services': [('Téléconseiller(ère)', ['risk_screen', 'risk_stress']), ('Téléconseiller(ère) de nuit', ['risk_screen', 'risk_night']),
                 ('Superviseur de plateau', ['risk_screen', 'risk_stress']), ('Chargé(e) qualité', ['risk_screen']),
                 ('Technicien informatique', ['risk_screen'])],
}

# Entreprises fictives du Sahel tunisien
# (nom, secteur, ville, code postal, adresse, centre, médecin, niveau de risque, effectif)
COMPANIES = [
    ('Confection El Amel', 'textile', 'Ksar Hellal', '5070', 'Zone industrielle, route de Moknine',
     'center_monastir', 'user_dr_trabelsi', 'medium', 16),
    ('Bonneterie Nour de Moknine', 'textile', 'Moknine', '5050', 'Avenue Habib Bourguiba',
     'center_monastir', 'user_dr_trabelsi', 'medium', 10),
    ('Huilerie Zitouna du Sahel', 'agrifood', 'Msaken', '4070', 'Route de Kairouan, km 3',
     'center_msaken', 'user_dr_trabelsi', 'medium', 13),
    ('Plastiques Ennakhil', 'industry', 'Monastir', '5000', 'Zone industrielle, route de Khniss',
     'center_monastir', 'user_dr_trabelsi', 'medium', 10),
    ('Ennour Bâtiment et Travaux', 'construction', 'Sousse', '4000', 'Rue Ibn Khaldoun',
     'center_sousse', 'user_dr_bensalem', 'high', 15),
    ('Hôtel Les Mimosas d\'El Kantaoui', 'tourism', 'Hammam Sousse', '4011', 'Zone touristique El Kantaoui',
     'center_sousse', 'user_dr_bensalem', 'low', 13),
    ('Clinique Les Oliviers', 'health', 'Sousse', '4054', 'Avenue Yasser Arafat, Sahloul',
     'center_sousse', 'user_dr_jaziri', 'high', 14),
    ('Sahel Câblage Automobile', 'industry', 'Enfidha', '4030', 'Zone industrielle d\'Enfidha',
     'center_enfidha', 'user_dr_jaziri', 'high', 16),
    ('Transports Rapides Sfax-Sahel', 'transport', 'Sfax', '3000', 'Route de Gabès, km 4',
     'center_sousse', 'user_dr_bensalem', 'medium', 11),
    ('Centrale Logistique Enfidha', 'trade', 'Enfidha', '4030', 'Route de l\'aéroport',
     'center_enfidha', 'user_dr_jaziri', 'medium', 12),
    ('Sahel Contact Center', 'services', 'Sousse', '4000', 'Avenue Hédi Chaker, immeuble Les Palmiers',
     'center_sousse', 'user_dr_bensalem', 'low', 12),
]
# Indicatif téléphonique fixe par ville
AREA_CODES = {'Sfax': 74}
MOBILE_PREFIXES = [20, 22, 23, 25, 27, 29, 50, 52, 53, 55, 92, 94, 96, 97, 98, 99]
FISCAL_KEYS = 'ABCDEFGHJKLMNPQRSTVWXYZ'
# Jours fériés civils tunisiens (les fêtes religieuses varient chaque année)
PUBLIC_HOLIDAYS = {(1, 1), (3, 20), (4, 9), (5, 1), (7, 25), (8, 13), (10, 15), (12, 17)}

RESERVES = {
    'risk_manual': "Pas de port de charges supérieures à 15 kg pendant 3 mois.",
    'risk_noise': "Port obligatoire des protections auditives ; audiogramme de contrôle dans 6 mois.",
    'risk_height': "Pas de travail en hauteur jusqu'à avis contraire.",
    'risk_night': "Éviter le travail de nuit pendant 2 mois.",
    'risk_driving': "Conduite autorisée avec correction optique obligatoire.",
    'risk_screen': "Aménagement du poste : écran surélevé et siège ergonomique.",
}

TZ = pytz.timezone('Africa/Tunis')


class MtDashboardDemo(models.AbstractModel):
    _inherit = 'mt.dashboard'

    @api.model
    def _install_demo_language(self):
        """Démo en français : active fr_FR, charge les traductions d'Odoo et
        bascule les utilisateurs de démonstration en français."""
        lang = self.env['res.lang']._activate_lang('fr_FR')
        if not lang:
            return
        modules = self.env['ir.module.module'].search([('state', '=', 'installed')])
        modules._update_translations(['fr_FR'])
        users = self.env.ref('base.user_admin')
        for xmlid in ('user_dr_bensalem', 'user_dr_trabelsi', 'user_dr_jaziri',
                      'user_nurse', 'user_secretary', 'user_director'):
            users |= self.env.ref('medecine_travail_demo.%s' % xmlid)
        users.write({'lang': 'fr_FR'})
        self.env.company.partner_id.lang = 'fr_FR'

    @api.model
    def _generate_demo_data(self):
        env = self.env
        ref = lambda xmlid: env.ref('medecine_travail_demo.%s' % xmlid)
        risk_ref = lambda xmlid: env.ref('medecine_travail.%s' % xmlid)
        demo_doctors = ref('user_dr_bensalem') | ref('user_dr_trabelsi') | ref('user_dr_jaziri')
        params = env['ir.config_parameter'].sudo()
        # Une seule génération, même si le module est réinstallé ou si les médecins
        # de démonstration ont déjà un historique (base créée avec une version précédente)
        if params.get_param('medecine_travail_demo.generated') or \
                env['mt.visit'].search_count([('doctor_id', 'in', demo_doctors.ids)], limit=1):
            return
        rnd = random.Random(2030)
        today = fields.Date.context_today(self)
        now_local = datetime.now(TZ).replace(tzinfo=None)

        used_slots = {}

        def to_utc(local_dt):
            return TZ.localize(local_dt).astimezone(pytz.UTC).replace(tzinfo=None)

        def is_off(day):
            return day.weekday() >= 5 or (day.month, day.day) in PUBLIC_HOLIDAYS

        def workday(day):
            while is_off(day):
                day += timedelta(days=1)
            return day

        def spread_day(day):
            """Jour ouvré le plus proche : le samedi recule au vendredi, le dimanche passe au lundi."""
            if day.weekday() == 5:
                day -= timedelta(days=1)
                while is_off(day):
                    day -= timedelta(days=1)
                return day
            return workday(day)

        def take_slot(doctor, day, preferred=None):
            """Renvoie un créneau libre de 30 min (heure locale) pour ce médecin ce jour-là."""
            key = (doctor.id, day)
            taken = used_slots.setdefault(key, set())
            slots = [m for m in range(8 * 60 + 30, 17 * 60, 30) if not (12 * 60 <= m < 13 * 60)]
            if preferred is not None:
                slots = sorted(slots, key=lambda m: abs(m - preferred))
            for minute in slots:
                if minute not in taken:
                    taken.add(minute)
                    return to_utc(datetime.combine(day, time(minute // 60, minute % 60)))
            return None

        def medical_vals(worker, aptitude, rnd=rnd):
            height = rnd.randint(158, 188) if worker.gender == 'male' else rnd.randint(152, 175)
            bmi_target = rnd.uniform(20.5, 31)
            hearing = 'normal'
            if 'Bruit' in worker.risk_ids.mapped('name') and rnd.random() < 0.3:
                hearing = 'mild'
            return {
                'height': height,
                'weight': round(bmi_target * (height / 100.0) ** 2, 1),
                'bp_systolic': rnd.randint(110, 148),
                'bp_diastolic': rnd.randint(68, 92),
                'heart_rate': rnd.randint(60, 92),
                'visual_acuity': rnd.choice(['10/10 – 10/10', '10/10 – 9/10', '9/10 – 9/10', '8/10 – 10/10']),
                'hearing': hearing,
                'clinical_exam': '<p>Examen clinique sans particularité. Bon état général.</p>'
                                 if aptitude == 'fit' else
                                 '<p>Examen clinique : lombalgies mécaniques à l\'effort. Mobilité conservée.</p>',
                'medical_conclusion': 'RAS' if aptitude == 'fit' else 'Surveillance rapprochée recommandée.',
            }

        def pick_aptitude(rnd=rnd):
            roll = rnd.random()
            if roll < 0.86:
                return 'fit'
            if roll < 0.96:
                return 'fit_reserve'
            return 'unfit_temp'

        Visit = env['mt.visit']
        Worker = env['mt.worker']
        Partner = env['res.partner']
        MedicalFile = env['mt.medical.file']
        worker_count = 0
        all_workers = Worker
        members = Partner
        recent_hires = []
        extra_history = []

        # ------------------------------------------------------------------
        # Entreprises et salariés
        # ------------------------------------------------------------------
        for idx, (name, sector, city, zip_code, street, center, doctor, risk, size) in enumerate(COMPANIES):
            slug = ''.join(c for c in name.lower() if c.isalnum())[:16]
            area = AREA_CODES.get(city, 73)
            partner = Partner.create({
                'name': name,
                'is_member_company': True,
                'is_company': True,
                'activity_sector': sector,
                'street': street,
                'zip': zip_code,
                'city': city,
                'country_id': env.ref('base.tn').id,
                'phone': '+216 %d %03d %03d' % (area, rnd.randint(200, 499), rnd.randint(100, 999)),
                'email': 'rh@%s.example' % slug,
                # Matricule fiscal : 7 chiffres + clé / code TVA / catégorie / établissement
                'vat': '%07d%s/A/M/000' % (rnd.randint(1000000, 1899999), rnd.choice(FISCAL_KEYS)),
                'cnss_number': '%08d-%02d' % (rnd.randint(10000000, 39999999), rnd.randint(10, 99)),
                'mt_center_id': ref(center).id,
                'mt_doctor_id': ref(doctor).id,
                'mt_risk_level': risk,
                'membership_date': today - relativedelta(years=rnd.randint(1, 12), months=rnd.randint(0, 11)),
            })
            members |= partner
            jobs = JOBS[sector]
            for _i in range(size):
                worker_count += 1
                gender = 'female' if rnd.random() < (0.7 if sector in ('textile', 'health') else 0.35) else 'male'
                first = rnd.choice(FIRST_F if gender == 'female' else FIRST_M)
                job, risks = rnd.choice(jobs)
                age = rnd.randint(22, 58)
                is_new_hire = worker_count % 11 == 0
                is_recent_hire = worker_count % 13 == 6
                if is_new_hire:
                    hire_date = today - timedelta(days=rnd.randint(-10, 20))
                elif is_recent_hire:
                    hire_date = workday(today - timedelta(days=rnd.randint(25, 100)))
                else:
                    hire_date = today - relativedelta(years=rnd.randint(1, min(18, age - 19)), days=rnd.randint(0, 300))
                worker = Worker.create({
                    'name': '%s %s' % (first, rnd.choice(LAST)),
                    'employer_id': partner.id,
                    'gender': gender,
                    'birth_date': today - relativedelta(years=age, days=rnd.randint(0, 360)),
                    'national_id': '%08d' % rnd.randint(1000000, 14999999),
                    'cnss_number': '%08d-%02d' % (rnd.randint(10000000, 99999999), rnd.randint(10, 99)),
                    'phone': '+216 %d %03d %03d' % (rnd.choice(MOBILE_PREFIXES), rnd.randint(100, 999), rnd.randint(100, 999)),
                    'job_title': job,
                    'risk_ids': [(6, 0, [risk_ref(r).id for r in risks])],
                    'hire_date': hire_date,
                })
                all_workers |= worker
                MedicalFile.create({
                    'worker_id': worker.id,
                    'blood_group': rnd.choice(['o+', 'o+', 'a+', 'a+', 'b+', 'ab+', 'o-', 'a-']),
                    'tobacco': rnd.choice(['no', 'no', 'no', 'former', 'yes']),
                    'allergies': rnd.choice([False, False, False, 'Pénicilline', 'Pollens', 'Latex']),
                    'medical_history': rnd.choice([False, False, 'Asthme léger', 'Hypertension artérielle traitée',
                                                   'Diabète de type 2', 'Lombalgie chronique']),
                    'surgical_history': rnd.choice([False, False, False, 'Appendicectomie (2015)', 'Méniscectomie genou droit']),
                    'family_history': rnd.choice([False, False, 'Diabète (père)', 'HTA (mère)']),
                    'vaccination_ids': [(0, 0, {
                        'vaccine': vac,
                        'date': today - relativedelta(years=rnd.randint(0, 6), months=rnd.randint(0, 11)),
                    }) for vac in (['dtp'] + (['hepb'] if sector == 'health' else [])
                                   + (['typhoid'] if sector in ('agrifood', 'tourism') else []))],
                })

                if is_new_hire:
                    continue  # la visite d'embauche sera générée « à planifier »
                if is_recent_hire:
                    recent_hires.append((worker, partner, hire_date))
                    continue

                # Échéance cible : à jour / bientôt / en retard
                roll = rnd.random()
                if roll < 0.50:
                    due_in = rnd.randint(70, 320)
                elif roll < 0.78:
                    due_in = rnd.randint(1, 69)
                else:
                    due_in = -rnd.randint(3, 110)
                period = worker.periodicity_months
                last_day = spread_day(today + timedelta(days=due_in) - relativedelta(months=period))
                if last_day >= today:
                    last_day = spread_day(today - timedelta(days=rnd.randint(20, 60)))
                if last_day < hire_date:
                    last_day = workday(hire_date + timedelta(days=3))
                    if last_day >= today:
                        continue
                history = [last_day]
                previous = spread_day(last_day - relativedelta(months=period, days=rnd.randint(0, 20)))
                if previous > hire_date:
                    history.insert(0, previous)
                doctor_user = partner.mt_doctor_id
                for n, day in enumerate(history):
                    start = take_slot(doctor_user, day)
                    if not start:
                        continue
                    aptitude = pick_aptitude()
                    if n == len(history) - 1 and aptitude == 'unfit_temp':
                        aptitude = 'fit_reserve'  # pas d'inaptitude temporaire restée sans suite
                    vals = {
                        'worker_id': worker.id,
                        'visit_type': 'embauche' if (n == 0 and day - hire_date < timedelta(days=40)) else 'periodique',
                        'doctor_id': doctor_user.id,
                        'center_id': partner.mt_center_id.id,
                        'date_start': start,
                        'duration': 0.5,
                        'state': 'done',
                        'aptitude': aptitude,
                        'next_visit_date': day + relativedelta(months=1 if aptitude == 'unfit_temp' else period),
                    }
                    if aptitude == 'fit_reserve':
                        reserve = next((RESERVES[r] for r in risks if r in RESERVES),
                                       "Aménagement de poste à étudier avec l'employeur.")
                        vals['restrictions'] = reserve
                    elif aptitude == 'unfit_temp':
                        vals['restrictions'] = "Inaptitude temporaire : nouvel examen dans un mois."
                    vals.update(medical_vals(worker, aptitude))
                    Visit.create(vals)
                extra_history.append((worker, partner, hire_date, period, history))

        # Embauches récentes : visite d'embauche réalisée dans les jours qui suivent
        for worker, partner, hire_date in recent_hires:
            day = workday(hire_date + timedelta(days=rnd.randint(2, 12)))
            if day >= today:
                continue
            start = take_slot(partner.mt_doctor_id, day)
            if not start:
                continue
            aptitude = 'fit' if rnd.random() < 0.8 else 'fit_reserve'
            vals = {
                'worker_id': worker.id, 'visit_type': 'embauche', 'doctor_id': partner.mt_doctor_id.id,
                'center_id': partner.mt_center_id.id, 'date_start': start, 'duration': 0.5,
                'state': 'done', 'aptitude': aptitude,
                'next_visit_date': day + relativedelta(months=worker.periodicity_months),
            }
            if aptitude == 'fit_reserve':
                reserve_by_risk = {risk_ref(key).id: text for key, text in RESERVES.items()}
                vals['restrictions'] = next((reserve_by_risk[r.id] for r in worker.risk_ids if r.id in reserve_by_risk),
                                            "Aménagement de poste à étudier avec l'employeur.")
            vals.update(medical_vals(worker, aptitude))
            Visit.create(vals)

        # ------------------------------------------------------------------
        # Historique plus fourni : visites plus anciennes, absences, reprises
        # (tirage séparé, pour ne pas changer le reste des données de démo)
        # ------------------------------------------------------------------
        rnd_h = random.Random(77)
        for worker, partner, hire_date, period, history in extra_history:
            doctor_user = partner.mt_doctor_id
            last_day = history[-1]
            older = spread_day(history[0] - relativedelta(months=period, days=rnd_h.randint(0, 25)))
            if len(history) == 2 and older > hire_date + timedelta(days=5) and rnd_h.random() < 0.8:
                start = take_slot(doctor_user, older)
                if start:
                    aptitude = pick_aptitude(rnd_h)
                    if aptitude == 'unfit_temp':
                        aptitude = 'fit'
                    vals = {
                        'worker_id': worker.id, 'visit_type': 'periodique', 'doctor_id': doctor_user.id,
                        'center_id': partner.mt_center_id.id, 'date_start': start, 'duration': 0.5,
                        'state': 'done', 'aptitude': aptitude,
                        'next_visit_date': older + relativedelta(months=period),
                    }
                    if aptitude == 'fit_reserve':
                        vals['restrictions'] = "Aménagement de poste à étudier avec l'employeur."
                    vals.update(medical_vals(worker, aptitude, rnd_h))
                    Visit.create(vals)
            # convoqué une première fois, absent, puis revu quelques jours plus tard
            for seen in history:
                if rnd_h.random() >= 0.06:
                    continue
                day = spread_day(seen - timedelta(days=rnd_h.randint(7, 21)))
                if day > hire_date:
                    start = take_slot(doctor_user, day)
                    if start:
                        Visit.create({
                            'worker_id': worker.id, 'visit_type': 'periodique', 'doctor_id': doctor_user.id,
                            'center_id': partner.mt_center_id.id, 'date_start': start, 'duration': 0.5,
                            'state': 'absent',
                        })
            # visite de reprise ou à la demande entre deux visites périodiques
            if rnd_h.random() < 0.07:
                day = spread_day(last_day - timedelta(days=rnd_h.randint(30, 150)))
                if hire_date < day < last_day and day < today:
                    start = take_slot(doctor_user, day)
                    if start:
                        visit_type = rnd_h.choice(['reprise', 'demande'])
                        vals = {
                            'worker_id': worker.id, 'visit_type': visit_type, 'doctor_id': doctor_user.id,
                            'center_id': partner.mt_center_id.id, 'date_start': start, 'duration': 0.5,
                            'state': 'done', 'aptitude': 'fit',
                            'next_visit_date': last_day,
                        }
                        vals.update(medical_vals(worker, 'fit', rnd_h))
                        Visit.create(vals)

        # ------------------------------------------------------------------
        # Planning de la semaine en cours et de la suivante
        # ------------------------------------------------------------------
        week_start = today - timedelta(days=today.weekday())
        horizon = today + timedelta(days=180)
        candidates = all_workers.filtered(
            lambda w: w.last_visit_date and w.next_visit_date and w.next_visit_date <= horizon)
        candidates = candidates.sorted('next_visit_date')
        to_schedule = candidates[: int(len(candidates) * 0.85)]
        # Semaine passée, semaine en cours (deux fois plus chargée) et semaine suivante
        days = [week_start + timedelta(days=offset + i) for offset in (-7, 0, 0, 7) for i in range(5)]
        days = [day for day in days if not is_off(day)]  # les jours fériés restent libres
        preferred_slots = [8 * 60 + 30, 9 * 60, 9 * 60 + 30, 10 * 60, 10 * 60 + 30, 11 * 60,
                           14 * 60, 14 * 60 + 30, 15 * 60, 15 * 60 + 30]
        for i, worker in enumerate(to_schedule):
            day = days[i % len(days)]
            doctor_user = worker.employer_id.mt_doctor_id
            start = take_slot(doctor_user, day, preferred=rnd.choice(preferred_slots))
            if not start:
                continue
            Visit.create({
                'worker_id': worker.id,
                'visit_type': 'periodique',
                'doctor_id': doctor_user.id,
                'center_id': worker.employer_id.mt_center_id.id,
                'date_start': start,
                'duration': 0.5,
                'due_date': worker.next_visit_date,
                'state': 'planned',
            })

        # Visites de reprise / pré-reprise et à la demande
        specials = [
            ('reprise', "Retour après arrêt maladie de 45 jours (lombalgie)"),
            ('pre_reprise', "Préparation du retour après chirurgie du genou"),
            ('demande', "À la demande du salarié : douleurs cervicales"),
            ('reprise', "Retour de congé de maternité"),
        ]
        others = (all_workers - to_schedule).filtered(lambda w: w.last_visit_date)
        for (vtype, reason), worker in zip(specials, others[:len(specials)]):
            doctor_user = worker.employer_id.mt_doctor_id
            day = workday(today + timedelta(days=rnd.randint(0, 6)))
            start = take_slot(doctor_user, day, preferred=11 * 60)
            if start:
                Visit.create({
                    'worker_id': worker.id, 'visit_type': vtype, 'reason': reason,
                    'doctor_id': doctor_user.id, 'center_id': worker.employer_id.mt_center_id.id,
                    'date_start': start, 'duration': 0.5, 'state': 'planned',
                })

        # ------------------------------------------------------------------
        # Cas à montrer : inaptitudes, reprise après arrêt, contrôle programmé
        # ------------------------------------------------------------------
        def free_worker(sector, jobs=None, exclude=()):
            pool = all_workers.filtered(
                lambda w: w.employer_id.activity_sector == sector and w not in exclude
                and not w.has_open_visit and w.last_visit_date and w.last_visit_date < today - timedelta(days=45)
                and (not jobs or w.job_title in jobs))
            return pool[:1]

        def showcase_visit(worker, days_ago, vals):
            doctor_user = worker.employer_id.mt_doctor_id
            day = spread_day(today - timedelta(days=days_ago)) if days_ago > 0 else workday(today - timedelta(days=days_ago))
            start = take_slot(doctor_user, day, preferred=10 * 60)
            if not start:
                return Visit
            base = {'worker_id': worker.id, 'doctor_id': doctor_user.id,
                    'center_id': worker.employer_id.mt_center_id.id, 'date_start': start, 'duration': 0.5}
            base.update(vals)
            if base.get('state') == 'done':
                base.update(medical_vals(worker, base['aptitude']))
                base.setdefault('next_visit_date', day + relativedelta(months=worker.periodicity_months))
            return Visit.create(base)

        shown = Worker
        mason = free_worker('construction', ['Maçon', 'Ferrailleur'])
        if mason:
            shown |= mason
            showcase_visit(mason, 33, {
                'visit_type': 'reprise', 'state': 'done', 'aptitude': 'unfit',
                'reason': "Retour après accident du travail (chute d'échafaudage, fracture du poignet)",
                'restrictions': "Inapte définitif au poste de %s : port de charges et travail en hauteur "
                                "contre-indiqués. Reclassement proposé : magasinier ou pointeur de chantier."
                                % mason.job_title.lower(),
            })
        painter = free_worker('industry', ['Peintre industriel', 'Soudeur', 'Régleur de presses à injecter'], shown)
        if painter:
            shown |= painter
            showcase_visit(painter, 62, {
                'visit_type': 'demande', 'state': 'done', 'aptitude': 'unfit',
                'reason': "À la demande du médecin traitant : asthme aggravé au travail",
                'restrictions': "Inapte définitif aux postes exposés aux solvants et fumées. "
                                "Reclassement sur un poste sans exposition chimique à étudier avec l'employeur.",
            })
        driver = free_worker('transport', ['Chauffeur poids lourd', 'Chauffeur livreur'], shown)
        if driver:
            shown |= driver
            showcase_visit(driver, 19, {
                'visit_type': 'demande', 'state': 'done', 'aptitude': 'unfit_temp',
                'reason': "À la demande de l'employeur : malaise au volant",
                'restrictions': "Inapte temporaire à la conduite : bilan cardiologique demandé, nouvel examen dans un mois.",
                'next_visit_date': today + timedelta(days=11),
            })
            showcase_visit(driver, -8, {
                'visit_type': 'demande', 'state': 'planned',
                'reason': "Contrôle après inaptitude temporaire (résultats du bilan cardiologique)",
                'due_date': today + timedelta(days=11),
            })
        seamstress = free_worker('textile', ['Opératrice de confection', 'Repasseuse', 'Coupeur'], shown)
        if seamstress:
            shown |= seamstress
            showcase_visit(seamstress, 12, {
                'visit_type': 'pre_reprise', 'state': 'done', 'aptitude': 'fit_reserve',
                'reason': "Arrêt de 3 mois : canal carpien opéré",
                'restrictions': "Reprise à mi-temps thérapeutique recommandée ; pas de gestes répétitifs "
                                "à cadence élevée pendant 2 mois.",
                'next_visit_date': today + timedelta(days=6),
            })
            showcase_visit(seamstress, -6, {
                'visit_type': 'reprise', 'state': 'planned',
                'reason': "Reprise après arrêt de 3 mois (canal carpien)",
                'due_date': today + timedelta(days=6),
            })

        # Journée en cours : les premières visites sont terminées, une est en cours
        now_minutes = now_local.hour * 60 + now_local.minute
        local_week_start = to_utc(datetime.combine(week_start - timedelta(days=7), time.min))
        local_day_start = to_utc(datetime.combine(today, time.min))
        elapsed = Visit.search([('date_start', '>=', local_week_start),
                                ('date_start', '<', local_day_start + timedelta(days=1)),
                                ('state', '=', 'planned'), ('doctor_id', 'in', demo_doctors.ids)],
                               order='date_start')
        for i, visit in enumerate(elapsed):
            local_start = pytz.UTC.localize(visit.date_start).astimezone(TZ).replace(tzinfo=None)
            minutes = local_start.hour * 60 + local_start.minute
            is_past_day = local_start.date() < today
            if is_past_day and i % 9 == 4:
                visit.write({'state': 'absent'})
            elif is_past_day or minutes + 30 <= now_minutes:
                aptitude = pick_aptitude()
                vals = {'state': 'done', 'aptitude': aptitude,
                        'next_visit_date': local_start.date() + relativedelta(
                            months=1 if aptitude == 'unfit_temp' else visit.worker_id.periodicity_months)}
                if aptitude != 'fit':
                    vals['restrictions'] = "Aménagement de poste à étudier avec l'employeur."
                vals.update(medical_vals(visit.worker_id, aptitude))
                visit.write(vals)
            elif minutes <= now_minutes:
                visit.write({'state': 'in_progress', 'weight': 74.0, 'height': 176.0,
                             'bp_systolic': 128, 'bp_diastolic': 82, 'heart_rate': 72})

        # Absences de la semaine précédente
        last_week = [workday(week_start - timedelta(days=7 - i)) for i in range(5)]
        late_left = all_workers.filtered(lambda w: w.surveillance_state == 'late' and not w.has_open_visit)
        for worker, day in zip(late_left[:3], last_week[1::2]):
            doctor_user = worker.employer_id.mt_doctor_id
            start = take_slot(doctor_user, day, preferred=9 * 60)
            if start:
                Visit.create({
                    'worker_id': worker.id, 'visit_type': 'periodique',
                    'doctor_id': doctor_user.id, 'center_id': worker.employer_id.mt_center_id.id,
                    'date_start': start, 'duration': 0.5, 'state': 'absent',
                    'due_date': worker.next_visit_date,
                })

        # Visites dues restantes → colonne « À planifier »
        Visit.generate_due_visits()

        # ------------------------------------------------------------------
        # Cotisations : année précédente payée, année en cours appelée
        # ------------------------------------------------------------------
        Contribution = env['mt.contribution']
        # Un adhérent suspendu pour cotisations impayées depuis l'an dernier
        suspended = members.filtered(lambda m: m.activity_sector == 'transport')[:1]
        for i, member in enumerate(members):
            count = member.mt_worker_count
            previous = {'employer_id': member.id, 'year': today.year - 1, 'headcount': count,
                        'due_date': date(today.year - 1, 3, 31)}
            if member == suspended:
                previous['state'] = 'called'
            else:
                previous.update(state='paid', payment_date=date(today.year - 1, rnd.randint(1, 4), rnd.randint(1, 28)))
            Contribution.create(previous)
            vals = {'employer_id': member.id, 'year': today.year, 'headcount': count,
                    'due_date': date(today.year, 3, 31)}
            if i % 3 == 2 or member == suspended:
                vals['state'] = 'called'
            else:
                vals.update(state='paid', payment_date=date(today.year, rnd.randint(1, 3), rnd.randint(1, 28)))
            Contribution.create(vals)
            if today.month >= 10 and member != suspended:
                # cotisations de l'an prochain préparées, pas encore appelées
                Contribution.create({'employer_id': member.id, 'year': today.year + 1, 'headcount': count,
                                     'due_date': date(today.year + 1, 3, 31), 'state': 'draft'})
        suspended.membership_state = 'suspended'

        # Journal des accès aux dossiers médicaux sur les six dernières semaines
        staff = [ref('user_dr_bensalem'), ref('user_dr_trabelsi'), ref('user_dr_jaziri'), ref('user_nurse')]
        files = MedicalFile.search([('worker_id', 'in', all_workers.ids)])
        rnd_log = random.Random(5)
        logs = []
        for i in range(48):
            med_file = rnd_log.choice(files)
            roll = rnd_log.random()
            logs.append({
                'file_id': med_file.id, 'worker_id': med_file.worker_id.id,
                'user_id': rnd_log.choice(staff).id,
                'action': 'read' if roll < 0.72 else ('write' if roll < 0.95 else 'create'),
                'ip_address': '192.168.%d.%d' % (rnd_log.choice([10, 20, 30]), rnd_log.randint(11, 60)),
                'date': fields.Datetime.now() - timedelta(hours=i * 21 + rnd_log.randint(0, 6)),
            })
        env['mt.access.log'].create(logs)
        params.set_param('medecine_travail_demo.generated', fields.Datetime.to_string(fields.Datetime.now()))
        return True
