# Gestion des examens (`exam_management`)

Module Odoo 20 Community de planification des examens pour un établissement universitaire ou une école
d'ingénieurs. Il accompagne le responsable des examens de la préparation d'une session jusqu'à la diffusion
des plannings et des convocations de surveillance.

## Fonctionnalités

| Domaine | Ce que fait le module |
| --- | --- |
| Salles | Référentiel (code, capacité, type, bâtiment, état), périodes d'indisponibilité, examens accueillis, salles libres par créneau. |
| Intervenants | Matricule, e-mail professionnel, département, type (permanent, vacataire, administratif), indisponibilités, limites de surveillance par jour et par session, historique. |
| Examens | Intitulé, code matière, filière, niveau, semestre, groupes, effectif calculé, responsable, type (normal, rattrapage, contrôle), type de salle requis, consignes. |
| Sessions | Période, créneaux horaires (générés automatiquement), règles de planification paramétrables, cycle Préparation > Planification > Validée > Clôturée. |
| Contrôles | Conflits de salle, de surveillant et de groupe, capacité, indisponibilités : bloqués à l'enregistrement. Nombre de surveillants, limite journalière et temps de repos : signalés dans l'onglet Contrôle du planning et bloquants à la validation. |
| Affectation automatique | Place les examens sur les créneaux, choisit les salles (répartition sur plusieurs salles si besoin) et les surveillants en équilibrant la charge. La proposition reste modifiable et n'est jamais diffusée sans validation. |
| Plannings | Planning général (PDF A4 paysage), planning individuel par intervenant (PDF), vues calendrier, liste et tableau croisé avec filtres multicritères. |
| Notifications | Convocation individuelle à la validation, avec le planning PDF en pièce jointe. Notification de mise à jour aux seuls intervenants concernés par une modification ultérieure. Historique et statut d'envoi de chaque e-mail. |

## Installation

1. Cloner le dépôt dans un dossier déclaré dans `addons_path` :

   ```bash
   git clone https://github.com/AbderrahimSadiki/exam_management.git
   ```

   Le dossier cloné doit s'appeler `exam_management` : c'est le nom technique du module.

2. Redémarrer le serveur Odoo, activer le mode développeur, puis **Applications > Mettre à jour la liste
   des applications**.
3. Rechercher **Gestion des examens** et cliquer sur **Activer**.

Dépendance : `mail` (installé avec Odoo). Pour l'envoi réel des convocations, configurer un serveur de
courrier sortant dans **Paramètres > Technique > Serveurs de messagerie sortants**.

## Utilisation

1. **Configuration** : créer les filières, les groupes d'étudiants (avec leur effectif) et les départements.
2. **Ressources** : enregistrer les salles et les intervenants, ainsi que leurs indisponibilités.
3. **Session** : créer une session, puis **Générer les créneaux** (par exemple 09:00-11:00 et 14:00-16:00).
4. **Examens** : saisir les épreuves de la session. L'effectif est calculé à partir des groupes.
5. **Planification** : cliquer sur **Démarrer la planification**, puis :
   - affecter manuellement créneau, salles et surveillants depuis chaque examen ;
   - ou lancer **Affectation automatique** et examiner la proposition.
6. **Contrôle** : l'onglet **Contrôle du planning** liste les conflits bloquants et les points d'attention.
7. **Validation** : **Valider le planning** envoie une convocation à chaque surveillant.
8. **Diffusion** : imprimer le **Planning général** et les **Plannings individuels**. Toute modification
   ultérieure est tracée dans l'historique de l'examen et notifiée aux intervenants concernés.

## Règles de planification

Paramétrables par session (onglet **Règles de planification**) :

- nombre minimal et maximal de surveillants par salle ;
- nombre d'étudiants par surveillant (un surveillant supplémentaire par tranche) ;
- nombre maximal de surveillances par jour et par intervenant ;
- temps de repos minimal entre deux surveillances.

Chaque intervenant peut aussi avoir sa propre limite journalière et une limite sur la session.

## Sécurité

| Groupe | Droits |
| --- | --- |
| Gestion des examens / Consultation | Lecture des sessions, examens, plannings et ressources. |
| Gestion des examens / Responsable des examens | Création et modification, planification, validation, notifications et configuration. |

## Structure

```
exam_management/
├── data/          format de papier, modèles d'e-mail
├── demo/          salles, intervenants, groupes et session de démonstration
├── models/        salles, intervenants, sessions, créneaux, examens, affectations, notifications
├── report/        planning général et planning individuel (QWeb PDF)
├── security/      groupes et droits d'accès (ir.access.csv)
├── tests/         tests des conflits, de l'affectation automatique et du cycle de validation
├── views/         vues liste, formulaire, calendrier, kanban, recherche et menus
└── wizard/        affectation automatique, génération des créneaux
```

## Tests

```bash
odoo-bin -d <base> -u exam_management --test-tags /exam_management --stop-after-init
```

## Licence

LGPL-3
