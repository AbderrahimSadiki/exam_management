from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .exam_group import LEVEL_SELECTION
from .exam_room import ROOM_TYPE_SELECTION
from .exam_session import SEMESTER_SELECTION


class ExamExam(models.Model):
    _name = 'exam.exam'
    _description = "Examen"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start, name'

    name = fields.Char("Intitulé", required=True, tracking=True)
    code = fields.Char("Code matière", tracking=True)
    session_id = fields.Many2one(
        'exam.session', string="Session", required=True, ondelete='cascade', index=True, tracking=True)
    session_state = fields.Selection(related='session_id.state', string="Statut de la session", tracking=False)
    program_id = fields.Many2one('exam.program', string="Filière", tracking=True)
    level = fields.Selection(LEVEL_SELECTION, string="Niveau")
    level_code = fields.Char("Niveau d'études", compute='_compute_level_code', store=True)
    semester = fields.Selection(SEMESTER_SELECTION, string="Semestre",
        compute='_compute_semester', store=True, readonly=False)
    group_ids = fields.Many2many('exam.group', string="Groupes")
    student_count = fields.Integer("Effectif", compute='_compute_student_count', store=True, readonly=False,
        tracking=True, help="Calculé à partir des groupes, modifiable si nécessaire.")
    responsible_id = fields.Many2one('exam.invigilator', string="Responsable de l'épreuve", tracking=True)
    exam_type = fields.Selection([
        ('normal', "Examen normal"),
        ('retake', "Rattrapage"),
        ('test', "Contrôle"),
    ], string="Type", required=True, default='normal')
    room_type = fields.Selection(ROOM_TYPE_SELECTION, string="Type de salle requis",
        help="Laisser vide si l'épreuve peut se dérouler dans n'importe quelle salle.")
    slot_id = fields.Many2one(
        'exam.slot', string="Créneau", tracking=True, index=True, ondelete='restrict',
        domain="[('session_id', '=', session_id)]")
    date_start = fields.Datetime("Début", related='slot_id.date_start', store=True)
    date_end = fields.Datetime("Fin", related='slot_id.date_end', store=True)
    duration = fields.Float("Durée (heures)", compute='_compute_duration')
    instructions = fields.Text("Consignes particulières")
    assignment_ids = fields.One2many('exam.assignment', 'exam_id', string="Salles et surveillants")
    room_ids = fields.Many2many('exam.room', string="Salles", compute='_compute_assignment_summary')
    invigilator_ids = fields.Many2many(
        'exam.invigilator', string="Surveillants", compute='_compute_assignment_summary',
        search='_search_invigilator_ids')
    assigned_capacity = fields.Integer("Places affectées", compute='_compute_assignment_summary')
    state = fields.Selection([
        ('unscheduled', "À planifier"),
        ('scheduled', "Créneau fixé"),
        ('assigned', "Affecté"),
    ], string="État", compute='_compute_state', store=True)
    color = fields.Integer(related='program_id.color')

    _student_count_positive = models.Constraint(
        'CHECK(student_count >= 0)', "L'effectif d'un examen ne peut pas être négatif.")

    @api.depends('program_id.code', 'level')
    def _compute_level_code(self):
        for exam in self:
            exam.level_code = f"{exam.program_id.code or ''}{exam.level or ''}" if exam.level else False

    @api.depends('session_id.semester')
    def _compute_semester(self):
        for exam in self:
            if not exam.semester:
                exam.semester = exam.session_id.semester

    @api.depends('group_ids.student_count')
    def _compute_student_count(self):
        for exam in self:
            if exam.group_ids:
                exam.student_count = sum(exam.group_ids.mapped('student_count'))

    @api.depends('date_start', 'date_end')
    def _compute_duration(self):
        for exam in self:
            if exam.date_start and exam.date_end:
                exam.duration = (exam.date_end - exam.date_start).total_seconds() / 3600
            else:
                exam.duration = 0.0

    @api.depends('assignment_ids.room_id', 'assignment_ids.invigilator_ids', 'assignment_ids.student_count')
    def _compute_assignment_summary(self):
        for exam in self:
            exam.room_ids = exam.assignment_ids.room_id
            exam.invigilator_ids = exam.assignment_ids.invigilator_ids
            exam.assigned_capacity = sum(exam.assignment_ids.mapped('student_count'))

    def _search_invigilator_ids(self, operator, value):
        return [('assignment_ids.invigilator_ids', operator, value)]

    @api.depends('slot_id', 'student_count', 'assignment_ids.student_count',
                 'assignment_ids.invigilator_ids', 'session_id.min_invigilators')
    def _compute_state(self):
        for exam in self:
            assignments = exam.assignment_ids
            minimum = max(exam.session_id.min_invigilators, 1)
            if not exam.slot_id:
                exam.state = 'unscheduled'
            elif (assignments
                    and sum(assignments.mapped('student_count')) >= exam.student_count
                    and all(len(a.invigilator_ids) >= minimum for a in assignments)):
                exam.state = 'assigned'
            else:
                exam.state = 'scheduled'

    @api.constrains('slot_id', 'session_id')
    def _check_slot_session(self):
        for exam in self:
            if exam.slot_id and exam.slot_id.session_id != exam.session_id:
                raise ValidationError(self.env._(
                    "Le créneau de l'examen %s doit appartenir à la même session.", exam.display_name))

    @api.constrains('slot_id', 'group_ids')
    def _check_group_conflict(self):
        for exam in self.filtered(lambda e: e.slot_id and e.group_ids):
            clash = self.search([
                ('id', '!=', exam.id),
                ('group_ids', 'in', exam.group_ids.ids),
                ('date_start', '<', exam.date_end),
                ('date_end', '>', exam.date_start),
            ], limit=1)
            if clash:
                groups = (clash.group_ids & exam.group_ids).mapped('name')
                raise ValidationError(self.env._(
                    "Conflit de groupe : %(groups)s passe déjà l'examen %(other)s sur ce créneau.",
                    groups=groups, other=clash.display_name))

    @api.onchange('program_id', 'level')
    def _onchange_program_level(self):
        if self.group_ids and (self.program_id or self.level):
            self.group_ids = self.group_ids.filtered(
                lambda g: (not self.program_id or g.program_id == self.program_id)
                and (not self.level or g.level == self.level))

    def _check_session_open(self):
        if self.filtered(lambda e: e.session_id.state == 'closed'):
            raise UserError(self.env._("Les examens d'une session clôturée ne peuvent plus être modifiés."))

    @api.model_create_multi
    def create(self, vals_list):
        exams = super().create(vals_list)
        exams._check_session_open()
        return exams

    def write(self, vals):
        self._check_session_open()
        moved = self.filtered(lambda e: e.session_id.state == 'validated') if 'slot_id' in vals else self.browse()
        old_slots = {exam: exam.slot_id.display_name for exam in moved}
        res = super().write(vals)
        if 'slot_id' in vals:
            self.assignment_ids._check_room_constraints()
            self.assignment_ids._check_invigilator_constraints()
        for session in moved.session_id:
            session_exams = moved.filtered(lambda e: e.session_id == session)
            for exam in session_exams:
                exam.message_post(body=Markup("%s") % self.env._(
                    "Créneau modifié après validation : %(old)s -> %(new)s.",
                    old=old_slots[exam] or "-", new=exam.slot_id.display_name or "-"))
            session._notify_invigilators(session_exams.assignment_ids.invigilator_ids, 'update')
        return res

    def unlink(self):
        self._check_session_open()
        return super().unlink()

    def action_view_assignments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('exam_management.exam_assignment_action')
        action['domain'] = [('exam_id', '=', self.id)]
        action['context'] = {'default_exam_id': self.id}
        return action
