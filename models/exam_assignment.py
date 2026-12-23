import math
from collections import defaultdict

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError


class ExamAssignment(models.Model):
    _name = 'exam.assignment'
    _description = "Affectation de salle et de surveillants"
    _order = 'date_start, exam_id, room_id'

    exam_id = fields.Many2one('exam.exam', string="Examen", required=True, ondelete='cascade', index=True)
    session_id = fields.Many2one(related='exam_id.session_id', store=True, index=True)
    slot_id = fields.Many2one(related='exam_id.slot_id', store=True)
    date_start = fields.Datetime(related='exam_id.date_start', store=True, string="Début")
    date_end = fields.Datetime(related='exam_id.date_end', store=True, string="Fin")
    level_code = fields.Char(related='exam_id.level_code')
    room_id = fields.Many2one('exam.room', string="Salle", required=True, index=True, ondelete='restrict')
    room_capacity = fields.Integer(related='room_id.capacity', string="Capacité")
    student_count = fields.Integer("Étudiants", default=0)
    invigilator_ids = fields.Many2many(
        'exam.invigilator', 'exam_assignment_invigilator_rel', 'assignment_id', 'invigilator_id',
        string="Surveillants")
    invigilator_count = fields.Integer("Nb surveillants", compute='_compute_invigilator_count')
    required_invigilator_count = fields.Integer("Surveillants requis", compute='_compute_invigilator_count')

    _exam_room_unique = models.Constraint(
        'UNIQUE(exam_id, room_id)', "Une salle ne peut être affectée qu'une seule fois au même examen.")
    _student_count_positive = models.Constraint(
        'CHECK(student_count >= 0)', "Le nombre d'étudiants affectés ne peut pas être négatif.")

    @api.depends('invigilator_ids', 'student_count', 'session_id.min_invigilators',
                 'session_id.max_invigilators', 'session_id.students_per_invigilator')
    def _compute_invigilator_count(self):
        for assignment in self:
            assignment.invigilator_count = len(assignment.invigilator_ids)
            assignment.required_invigilator_count = assignment._get_required_invigilator_count()

    @api.depends('exam_id', 'room_id')
    def _compute_display_name(self):
        for assignment in self:
            assignment.display_name = f"{assignment.exam_id.name or ''} - {assignment.room_id.code or ''}"

    def _get_required_invigilator_count(self):
        self.ensure_one()
        session = self.session_id or self.exam_id.session_id
        required = session.min_invigilators
        if session.students_per_invigilator:
            required = max(required, math.ceil(self.student_count / session.students_per_invigilator))
        if session.max_invigilators:
            required = min(required, session.max_invigilators)
        return required

    @api.onchange('room_id')
    def _onchange_room_id(self):
        if self.room_id and not self.student_count and self.exam_id:
            others = self.exam_id.assignment_ids - self
            remaining = self.exam_id.student_count - sum(others.mapped('student_count'))
            self.student_count = max(min(self.room_id.capacity, remaining), 0)

    @api.constrains('room_id', 'student_count', 'exam_id')
    def _check_room_constraints(self):
        for assignment in self:
            room = assignment.room_id
            if assignment.student_count > room.capacity:
                raise ValidationError(self.env._(
                    "La salle %(room)s compte %(capacity)s places : impossible d'y placer %(students)s étudiants.",
                    room=room.display_name, capacity=room.capacity, students=assignment.student_count))
            if not assignment.date_start:
                continue
            if room.state == 'unavailable':
                raise ValidationError(self.env._("La salle %s est indisponible.", room.display_name))
            unavailability = self.env['exam.room.unavailability'].search([
                ('room_id', '=', room.id),
                ('date_start', '<', assignment.date_end),
                ('date_end', '>', assignment.date_start),
            ], limit=1)
            if unavailability:
                raise ValidationError(self.env._(
                    "La salle %(room)s est indisponible sur ce créneau (%(reason)s).",
                    room=room.display_name, reason=unavailability.reason or self.env._("indisponibilité déclarée")))
            clash = self.search([
                ('id', '!=', assignment.id),
                ('room_id', '=', room.id),
                ('date_start', '<', assignment.date_end),
                ('date_end', '>', assignment.date_start),
            ], limit=1)
            if clash:
                raise ValidationError(self.env._(
                    "Conflit de salle : %(room)s accueille déjà l'examen %(exam)s sur ce créneau.",
                    room=room.display_name, exam=clash.exam_id.display_name))

    @api.constrains('invigilator_ids', 'exam_id')
    def _check_invigilator_constraints(self):
        for assignment in self:
            invigilators = assignment.invigilator_ids
            if not invigilators:
                continue
            archived = invigilators.filtered(lambda i: not i.active)
            if archived:
                raise ValidationError(self.env._(
                    "L'intervenant %s est inactif et ne peut pas être affecté.", archived[0].name))
            if not assignment.date_start:
                continue
            unavailability = self.env['exam.invigilator.unavailability'].search([
                ('invigilator_id', 'in', invigilators.ids),
                ('date_start', '<', assignment.date_end),
                ('date_end', '>', assignment.date_start),
            ], limit=1)
            if unavailability:
                raise ValidationError(self.env._(
                    "%(name)s est indisponible sur ce créneau (%(reason)s).",
                    name=unavailability.invigilator_id.name,
                    reason=unavailability.reason or self.env._("indisponibilité déclarée")))
            clash = self.search([
                ('id', '!=', assignment.id),
                ('invigilator_ids', 'in', invigilators.ids),
                ('date_start', '<', assignment.date_end),
                ('date_end', '>', assignment.date_start),
            ], limit=1)
            if clash:
                names = (clash.invigilator_ids & invigilators).mapped('name')
                raise ValidationError(self.env._(
                    "Conflit de surveillant : %(names)s surveille déjà l'examen %(exam)s (salle %(room)s) sur ce créneau.",
                    names=names, exam=clash.exam_id.display_name, room=clash.room_id.code))

    # ------------------------------------------------------------
    # CRUD: changes made after validation are traced and notified
    # ------------------------------------------------------------

    def _check_session_open(self):
        if self.filtered(lambda a: a.exam_id.session_id.state == 'closed'):
            raise UserError(self.env._("Les affectations d'une session clôturée ne peuvent plus être modifiées."))

    def _notify_changes(self, invigilators_by_session, message_by_exam):
        for exam, messages in message_by_exam.items():
            exam.message_post(body="\n".join(messages))
        for session, invigilators in invigilators_by_session.items():
            session._notify_invigilators(invigilators, 'update')

    @api.model_create_multi
    def create(self, vals_list):
        assignments = super().create(vals_list)
        assignments._check_session_open()
        validated = assignments.filtered(lambda a: a.session_id.state == 'validated')
        if validated:
            invigilators_by_session = defaultdict(lambda: self.env['exam.invigilator'])
            message_by_exam = defaultdict(list)
            for assignment in validated:
                invigilators_by_session[assignment.session_id] |= assignment.invigilator_ids
                message_by_exam[assignment.exam_id].append(self.env._(
                    "Salle ajoutée après validation : %(room)s (%(names)s).",
                    room=assignment.room_id.code, names=assignment.invigilator_ids.mapped('name')))
            self._notify_changes(invigilators_by_session, message_by_exam)
        return assignments

    def write(self, vals):
        self._check_session_open()
        tracked = {'room_id', 'invigilator_ids', 'exam_id', 'student_count'}
        watched = self.filtered(lambda a: a.session_id.state == 'validated') if tracked & vals.keys() else self.browse()
        before = {a: (a.room_id, a.invigilator_ids, a.student_count) for a in watched}
        res = super().write(vals)
        if watched:
            invigilators_by_session = defaultdict(lambda: self.env['exam.invigilator'])
            message_by_exam = defaultdict(list)
            for assignment in watched:
                old_room, old_invigilators, old_count = before[assignment]
                changes = []
                if old_room != assignment.room_id:
                    changes.append(self.env._("salle %(old)s -> %(new)s",
                        old=old_room.code, new=assignment.room_id.code))
                if old_invigilators != assignment.invigilator_ids:
                    changes.append(self.env._("surveillants %(old)s -> %(new)s",
                        old=old_invigilators.mapped('name'), new=assignment.invigilator_ids.mapped('name')))
                if old_count != assignment.student_count:
                    changes.append(self.env._("effectif %(old)s -> %(new)s",
                        old=old_count, new=assignment.student_count))
                if not changes:
                    continue
                message_by_exam[assignment.exam_id].append(self.env._(
                    "Affectation modifiée après validation : %s.", "; ".join(changes)))
                invigilators_by_session[assignment.session_id] |= old_invigilators | assignment.invigilator_ids
            self._notify_changes(invigilators_by_session, message_by_exam)
        return res

    def unlink(self):
        self._check_session_open()
        validated = self.filtered(lambda a: a.session_id.state == 'validated')
        invigilators_by_session = defaultdict(lambda: self.env['exam.invigilator'])
        message_by_exam = defaultdict(list)
        for assignment in validated:
            invigilators_by_session[assignment.session_id] |= assignment.invigilator_ids
            message_by_exam[assignment.exam_id].append(self.env._(
                "Salle retirée après validation : %s.", assignment.room_id.code))
        res = super().unlink()
        if validated:
            self._notify_changes(invigilators_by_session, message_by_exam)
        return res
