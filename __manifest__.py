{
    'name': 'Gestion des examens',
    'version': '1.0.0',
    'category': 'Education',
    'summary': "Planification des sessions d'examens, des salles et des surveillances",
    'description': """
Gestion des examens
===================

Application de planification des examens pour un établissement universitaire :

* référentiel des salles et de leurs périodes d'indisponibilité ;
* gestion des intervenants, de leurs disponibilites et de leurs limites de charge ;
* sessions d'examens, créneaux horaires et épreuves ;
* affectation manuelle ou automatique des salles et des surveillants ;
* détection des conflits (salles, surveillants, groupes, capacité, indisponibilités) ;
* plannings généraux et individuels en PDF, vues calendrier et tableau ;
* convocations et notifications de mise à jour envoyées par courrier électronique.
""",
    'author': 'Abderrahim Sadiki',
    'website': 'https://github.com/AbderrahimSadiki/exam_management',
    'depends': ['mail'],
    'data': [
        'security/exam_management_security.xml',
        'security/ir.access.csv',
        'data/exam_management_data.xml',
        'data/mail_template_data.xml',
        'report/exam_reports.xml',
        'report/exam_templates.xml',
        'wizard/exam_session_auto_assign_views.xml',
        'wizard/exam_slot_generate_views.xml',
        'views/exam_department_views.xml',
        'views/exam_program_views.xml',
        'views/exam_group_views.xml',
        'views/exam_room_views.xml',
        'views/exam_invigilator_views.xml',
        'views/exam_assignment_views.xml',
        'views/exam_exam_views.xml',
        'views/exam_slot_views.xml',
        'views/exam_session_views.xml',
        'views/exam_notification_views.xml',
        'views/exam_menus.xml',
    ],
    'demo': [
        'demo/exam_management_demo.xml',
    ],
    'application': True,
    'installable': True,
    'license': 'LGPL-3',
}
