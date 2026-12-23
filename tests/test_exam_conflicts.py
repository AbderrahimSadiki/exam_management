from datetime import datetime

from odoo.exceptions import ValidationError
from odoo.tests import tagged
from odoo.tools import mute_logger

from .common import ExamCommon


@tagged('post_install', '-at_install')
class TestExamConflicts(ExamCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.exam_java = cls._create_exam("Java", cls.group_b, cls.slot_1)
        cls.exam_db = cls._create_exam("Bases de données", cls.group_c, cls.slot_1)
        cls.assignment = cls.env['exam.assignment'].create({
            'exam_id': cls.exam_java.id,
            'room_id': cls.room_medium.id,
            'student_count': 35,
            'invigilator_ids': [(6, 0, cls.invigilators[0].ids)],
        })

    def test_student_count_from_groups(self):
        self.assertEqual(self.exam_java.student_count, 35)
        self.assertEqual(self.exam_java.duration, 2.0)
        self.assertEqual(self.exam_java.level_code, False)

    @mute_logger('odoo.sql_db')
    def test_room_conflict(self):
        with self.assertRaisesRegex(ValidationError, "Conflit de salle"):
            self.env['exam.assignment'].create({
                'exam_id': self.exam_db.id, 'room_id': self.room_medium.id, 'student_count': 30})

    def test_room_free_on_other_slot(self):
        exam = self._create_exam("Réseaux", self.group_c, self.slot_2)
        assignment = self.env['exam.assignment'].create({
            'exam_id': exam.id, 'room_id': self.room_medium.id, 'student_count': 30})
        self.assertEqual(assignment.room_id, self.room_medium)

    def test_invigilator_conflict(self):
        with self.assertRaisesRegex(ValidationError, "Conflit de surveillant"):
            self.env['exam.assignment'].create({
                'exam_id': self.exam_db.id,
                'room_id': self.room_small.id,
                'student_count': 30,
                'invigilator_ids': [(6, 0, self.invigilators[0].ids)],
            })

    def test_room_capacity(self):
        with self.assertRaisesRegex(ValidationError, "places"):
            self.env['exam.assignment'].create({
                'exam_id': self.exam_db.id, 'room_id': self.room_small.id, 'student_count': 31})

    def test_room_unavailability(self):
        self.env['exam.room.unavailability'].create({
            'room_id': self.room_small.id,
            'date_start': datetime(2030, 1, 14, 8),
            'date_end': datetime(2030, 1, 14, 12),
            'reason': "Travaux",
        })
        with self.assertRaisesRegex(ValidationError, "Travaux"):
            self.env['exam.assignment'].create({
                'exam_id': self.exam_db.id, 'room_id': self.room_small.id, 'student_count': 30})

    def test_room_marked_unavailable(self):
        self.room_small.state = 'unavailable'
        with self.assertRaisesRegex(ValidationError, "indisponible"):
            self.env['exam.assignment'].create({
                'exam_id': self.exam_db.id, 'room_id': self.room_small.id, 'student_count': 30})

    def test_invigilator_unavailability(self):
        self.env['exam.invigilator.unavailability'].create({
            'invigilator_id': self.invigilators[1].id,
            'date_start': datetime(2030, 1, 14, 0),
            'date_end': datetime(2030, 1, 14, 23),
            'reason': "Congé",
        })
        with self.assertRaisesRegex(ValidationError, "Congé"):
            self.env['exam.assignment'].create({
                'exam_id': self.exam_db.id,
                'room_id': self.room_small.id,
                'student_count': 30,
                'invigilator_ids': [(6, 0, self.invigilators[1].ids)],
            })

    def test_unavailability_over_planned_exam(self):
        with self.assertRaisesRegex(ValidationError, "surveille déjà"):
            self.env['exam.invigilator.unavailability'].create({
                'invigilator_id': self.invigilators[0].id,
                'date_start': datetime(2030, 1, 14, 10),
                'date_end': datetime(2030, 1, 14, 12),
            })

    def test_group_conflict(self):
        with self.assertRaisesRegex(ValidationError, "Conflit de groupe"):
            self._create_exam("Algorithmique", self.group_b, self.slot_1)

    def test_moving_exam_checks_rooms(self):
        exam = self._create_exam("Réseaux", self.group_a, self.slot_2)
        self.env['exam.assignment'].create({
            'exam_id': exam.id, 'room_id': self.room_medium.id, 'student_count': 30})
        with self.assertRaisesRegex(ValidationError, "Conflit de salle"):
            exam.slot_id = self.slot_1

    def test_slot_outside_session(self):
        with self.assertRaisesRegex(ValidationError, "en dehors"):
            self.env['exam.slot'].create({
                'session_id': self.session.id,
                'date_start': datetime(2030, 2, 1, 9),
                'date_end': datetime(2030, 2, 1, 11),
            })

    def test_available_rooms_on_slot(self):
        self.assertNotIn(self.room_medium, self.slot_1.available_room_ids)
        self.assertIn(self.room_medium, self.slot_2.available_room_ids)
        self.assertNotIn(self.invigilators[0], self.slot_1.available_invigilator_ids)
