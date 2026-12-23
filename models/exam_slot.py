from odoo import api, fields, models
from odoo.exceptions import ValidationError
from odoo.tools import format_date


class ExamSlot(models.Model):
    _name = 'exam.slot'
    _description = "Créneau d'examen"
    _order = 'date_start'

    session_id = fields.Many2one('exam.session', string="Session", required=True, ondelete='cascade', index=True)
    date_start = fields.Datetime("Début", required=True)
    date_end = fields.Datetime("Fin", required=True)
    exam_ids = fields.One2many('exam.exam', 'slot_id', string="Examens")
    exam_count = fields.Integer("Nombre d'examens", compute='_compute_exam_stats')
    student_count = fields.Integer("Étudiants convoqués", compute='_compute_exam_stats')
    available_room_ids = fields.Many2many('exam.room', string="Salles libres", compute='_compute_availability')
    available_invigilator_ids = fields.Many2many(
        'exam.invigilator', string="Surveillants disponibles", compute='_compute_availability')
    available_capacity = fields.Integer("Places libres", compute='_compute_availability')
    available_invigilator_count = fields.Integer("Surveillants libres", compute='_compute_availability')

    _dates_check = models.Constraint('CHECK(date_end > date_start)', "La fin du créneau doit suivre son début.")

    @api.depends('date_start', 'date_end', 'session_id')
    def _compute_display_name(self):
        for slot in self:
            if not (slot.date_start and slot.date_end):
                slot.display_name = self.env._("Nouveau créneau")
                continue
            tz_slot = slot.with_context(tz=slot.session_id._get_timezone() if slot.session_id else self.env.user.tz)
            start = fields.Datetime.context_timestamp(tz_slot, slot.date_start)
            end = fields.Datetime.context_timestamp(tz_slot, slot.date_end)
            day = format_date(self.env, start.date(), date_format='EEE d MMM y')
            slot.display_name = f"{day} {start:%H:%M} - {end:%H:%M}"

    @api.depends('exam_ids.student_count')
    def _compute_exam_stats(self):
        for slot in self:
            slot.exam_count = len(slot.exam_ids)
            slot.student_count = sum(slot.exam_ids.mapped('student_count'))

    @api.depends('date_start', 'date_end')
    def _compute_availability(self):
        rooms = self.env['exam.room'].search([('state', '=', 'available')])
        invigilators = self.env['exam.invigilator'].search([])
        for slot in self:
            if not (slot.date_start and slot.date_end):
                slot.available_room_ids = False
                slot.available_invigilator_ids = False
                slot.available_capacity = 0
                slot.available_invigilator_count = 0
                continue
            free_rooms = rooms - rooms._get_busy_rooms(slot.date_start, slot.date_end)
            free_invigilators = invigilators - invigilators._get_busy_invigilators(slot.date_start, slot.date_end)
            slot.available_room_ids = free_rooms
            slot.available_invigilator_ids = free_invigilators
            slot.available_capacity = sum(free_rooms.mapped('capacity'))
            slot.available_invigilator_count = len(free_invigilators)

    @api.constrains('date_start', 'date_end', 'session_id')
    def _check_session_period(self):
        for slot in self:
            session = slot.session_id
            if not session.date_start <= session._local_date(slot.date_start) <= session.date_end:
                raise ValidationError(self.env._(
                    "Le créneau %(slot)s est en dehors de la période de la session %(session)s.",
                    slot=slot.display_name, session=session.name))

    def write(self, vals):
        moved = self.browse()
        if 'date_start' in vals or 'date_end' in vals:
            moved = self.filtered(lambda s: s.exam_ids)
            if moved.filtered(lambda s: s.session_id.state == 'closed'):
                raise ValidationError(self.env._("Les créneaux d'une session clôturée ne peuvent plus être modifiés."))
        res = super().write(vals)
        if moved:
            exams = moved.exam_ids
            exams._check_group_conflict()
            exams.assignment_ids._check_room_constraints()
            exams.assignment_ids._check_invigilator_constraints()
            for session in exams.filtered(lambda e: e.session_id.state == 'validated').session_id:
                session_exams = exams.filtered(lambda e: e.session_id == session)
                session._notify_invigilators(session_exams.assignment_ids.invigilator_ids, 'update')
        return res
