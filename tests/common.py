from datetime import datetime

from odoo.tests import TransactionCase


class ExamCommon(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.env = cls.env(context=dict(cls.env.context, tracking_disable=True, tz='UTC'))
        cls.env.user.tz = 'UTC'
        # keep the planner on the records of the test only
        cls.env['exam.room'].search([]).action_archive()
        cls.env['exam.invigilator'].search([]).action_archive()
        cls.program = cls.env['exam.program'].create({'name': "Génie Informatique", 'code': 'TGI'})
        cls.group_a, cls.group_b, cls.group_c = cls.env['exam.group'].create([
            {'name': 'TGI1', 'program_id': cls.program.id, 'level': '1', 'student_count': 70},
            {'name': 'TGI2', 'program_id': cls.program.id, 'level': '2', 'student_count': 35},
            {'name': 'TGI3', 'program_id': cls.program.id, 'level': '3', 'student_count': 30},
        ])
        cls.room_small, cls.room_medium, cls.room_lab = cls.env['exam.room'].create([
            {'name': 'Test R1', 'code': 'TR1', 'capacity': 30},
            {'name': 'Test R2', 'code': 'TR2', 'capacity': 40},
            {'name': 'Test Lab', 'code': 'TLAB', 'capacity': 30, 'room_type': 'computer_lab'},
        ])
        cls.invigilators = cls.env['exam.invigilator'].create([
            {'name': f"Surveillant {index}", 'employee_number': f"TST{index:03d}", 'email': f"s{index}@example.com"}
            for index in range(1, 9)
        ])
        cls.session = cls.env['exam.session'].create({
            'name': "Session de test",
            'date_start': '2030-01-14',
            'date_end': '2030-01-16',
            'state': 'planning',
            'min_invigilators': 1,
            'max_invigilators': 3,
            'students_per_invigilator': 30,
            'max_daily_invigilations': 2,
            'rest_minutes': 30,
        })
        cls.slot_1, cls.slot_2, cls.slot_3 = cls.env['exam.slot'].create([
            {'session_id': cls.session.id, 'date_start': datetime(2030, 1, 14, 9), 'date_end': datetime(2030, 1, 14, 11)},
            {'session_id': cls.session.id, 'date_start': datetime(2030, 1, 14, 14), 'date_end': datetime(2030, 1, 14, 16)},
            {'session_id': cls.session.id, 'date_start': datetime(2030, 1, 15, 9), 'date_end': datetime(2030, 1, 15, 11)},
        ])

    @classmethod
    def _create_exam(cls, name, groups, slot=None, **values):
        return cls.env['exam.exam'].create({
            'name': name,
            'session_id': cls.session.id,
            'program_id': cls.program.id,
            'group_ids': [(6, 0, groups.ids)],
            'slot_id': slot.id if slot else False,
            **values,
        })
