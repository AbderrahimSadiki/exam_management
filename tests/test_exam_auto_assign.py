from collections import Counter

from odoo.tests import tagged

from .common import ExamCommon


@tagged('post_install', '-at_install')
class TestExamAutoAssign(ExamCommon):

    def _run_wizard(self, **values):
        wizard = self.env['exam.session.auto.assign'].create({'session_id': self.session.id, **values})
        wizard.action_run()
        return wizard

    def test_full_automatic_planning(self):
        exams = (
            self._create_exam("Analyse", self.group_a)
            | self._create_exam("Java", self.group_b)
            | self._create_exam("Odoo", self.group_c, room_type='computer_lab')
            | self._create_exam("Réseaux", self.group_c)
        )
        wizard = self._run_wizard()
        self.assertEqual(wizard.state, 'done')
        self.assertTrue(all(exams.mapped('slot_id')), "every exam gets a slot")
        self.assertEqual(set(exams.mapped('state')), {'assigned'})
        for exam in exams:
            self.assertGreaterEqual(sum(exam.assignment_ids.mapped('student_count')), exam.student_count)
        analysis = exams.filtered(lambda e: e.name == "Analyse")
        self.assertGreater(len(analysis.assignment_ids), 1, "70 students are split over several rooms")
        odoo_exam = exams.filtered(lambda e: e.name == "Odoo")
        self.assertEqual(odoo_exam.room_ids, self.room_lab)
        groups_slots = [(exam.slot_id, group) for exam in exams for group in exam.group_ids]
        self.assertEqual(len(groups_slots), len(set(groups_slots)), "no group sits two exams at once")
        self.assertFalse(
            [issue for issue in self.session._get_planning_issues() if issue['level'] == 'error'])

    def test_balanced_load_and_daily_limit(self):
        exams = self.env['exam.exam']
        for slot, group in ((self.slot_1, self.group_b), (self.slot_2, self.group_b), (self.slot_3, self.group_b),
                            (self.slot_1, self.group_c), (self.slot_2, self.group_c)):
            exams |= self._create_exam(f"Epreuve {slot.id}-{group.name}", group, slot)
        self._run_wizard(assign_slots=False)
        load = Counter(invigilator for exam in exams for invigilator in exam.invigilator_ids)
        self.assertTrue(load)
        self.assertLessEqual(max(load.values()) - min(load.values()), 1)
        per_day = Counter()
        for assignment in exams.assignment_ids:
            for invigilator in assignment.invigilator_ids:
                per_day[invigilator, assignment.date_start.date()] += 1
        self.assertLessEqual(max(per_day.values()), self.session.max_daily_invigilations)

    def test_reports_missing_rooms(self):
        self.room_small.state = self.room_lab.state = 'unavailable'
        exam = self._create_exam("Analyse", self.group_a, self.slot_1)
        wizard = self._run_wizard()
        self.assertIn("sans place", wizard.result_html)
        self.assertEqual(exam.state, 'scheduled')

    def test_reset_existing(self):
        exam = self._create_exam("Java", self.group_b, self.slot_1)
        self._run_wizard()
        first_rooms = exam.room_ids
        self.assertTrue(first_rooms)
        self._run_wizard(reset_existing=True)
        self.assertEqual(len(exam.assignment_ids), len(first_rooms))
        self.assertEqual(exam.state, 'assigned')

    def test_slot_generation(self):
        session = self.env['exam.session'].create({
            'name': "Rattrapage", 'date_start': '2027-06-14', 'date_end': '2027-06-20', 'session_type': 'retake'})
        wizard = self.env['exam.slot.generate'].create({'session_id': session.id})
        self.assertEqual(len(wizard.line_ids), 2)
        wizard.action_generate()
        self.assertEqual(len(session.slot_ids), 12, "6 days (Sunday excluded) x 2 slots")
        wizard = self.env['exam.slot.generate'].create({'session_id': session.id})
        wizard.action_generate()
        self.assertEqual(len(session.slot_ids), 12, "existing slots are not duplicated")
