from odoo.exceptions import UserError
from odoo.tests import new_test_user, tagged

from .common import ExamCommon


@tagged('post_install', '-at_install')
class TestExamWorkflow(ExamCommon):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.exam = cls._create_exam("Java", cls.group_b, cls.slot_1, instructions="Documents interdits.")
        cls.assignment = cls.env['exam.assignment'].create({
            'exam_id': cls.exam.id,
            'room_id': cls.room_medium.id,
            'student_count': 35,
            'invigilator_ids': [(6, 0, cls.invigilators[:2].ids)],
        })

    def test_validation_blocked_by_conflicts(self):
        self._create_exam("Sans créneau", self.group_c)
        self.assertGreater(self.session.blocking_issue_count, 0)
        with self.assertRaisesRegex(UserError, "aucun créneau"):
            self.session.action_validate()
        self.assertEqual(self.session.state, 'planning')

    def test_daily_limit_is_reported(self):
        self.session.max_daily_invigilations = 1
        exam = self._create_exam("Réseaux", self.group_b, self.slot_2)
        self.env['exam.assignment'].create({
            'exam_id': exam.id, 'room_id': self.room_medium.id, 'student_count': 35,
            'invigilator_ids': [(6, 0, self.invigilators[:2].ids)],
        })
        messages = [issue['message'] for issue in self.session._get_planning_issues() if issue['level'] == 'error']
        self.assertTrue(any("limite de 1 par jour" in message for message in messages))

    def test_validation_sends_convocations(self):
        self.assertFalse(self.session.blocking_issue_count)
        self.session.action_validate()
        self.assertEqual(self.session.state, 'validated')
        self.assertEqual(self.session.validated_by_id, self.env.user)
        notifications = self.session.notification_ids
        self.assertEqual(notifications.invigilator_id, self.invigilators[:2])
        self.assertEqual(set(notifications.mapped('notification_type')), {'convocation'})
        mail = notifications[0].mail_id
        self.assertEqual(mail.state, 'outgoing')
        self.assertIn("Java", mail.body_html)
        self.assertEqual(len(mail.attachment_ids), 1)
        self.assertIn(notifications[0].invigilator_id.email, mail.email_to)

    def test_validation_notifies_linked_user_internally(self):
        user = new_test_user(self.env, login='exam_invigilator_user', groups='base.group_user')
        self.invigilators[0].user_id = user
        self.session.action_validate()
        messages = self.env['mail.message'].search([
            ('model', '=', 'exam.invigilator'),
            ('res_id', '=', self.invigilators[0].id),
            ('partner_ids', 'in', user.partner_id.ids),
        ])
        self.assertTrue(messages)
        self.assertIn(self.session.name, messages[0].body)

    def test_change_after_validation_notifies_affected_invigilators(self):
        self.session.action_validate()
        replaced, kept = self.invigilators[0], self.invigilators[1]
        newcomer = self.invigilators[2]
        self.assignment.invigilator_ids = [(6, 0, (kept | newcomer).ids)]
        updates = self.session.notification_ids.filtered(lambda n: n.notification_type == 'update')
        self.assertEqual(updates.invigilator_id, replaced | kept | newcomer)
        self.assertTrue(any("surveillants" in body for body in self.exam.message_ids.mapped('body')))

    def test_moving_exam_after_validation(self):
        self.session.action_validate()
        self.exam.slot_id = self.slot_2
        updates = self.session.notification_ids.filtered(lambda n: n.notification_type == 'update')
        self.assertEqual(updates.invigilator_id, self.invigilators[:2])

    def test_closed_session_is_locked(self):
        self.session.action_validate()
        self.session.action_close()
        with self.assertRaises(UserError):
            self.assignment.student_count = 30

    def test_reports_render(self):
        self.session.action_validate()
        html, _report_type = self.env['ir.actions.report']._render_qweb_html(
            'exam_management.action_report_session_planning', self.session.ids)
        self.assertIn(b"Java", html)
        html, _report_type = self.env['ir.actions.report']._render_qweb_html(
            'exam_management.action_report_invigilator_schedule', self.invigilators[:1].ids,
            data={'session_id': self.session.id})
        self.assertIn(b"Planning de surveillance", html)
        self.assertIn(b"TR2", html)
