from odoo import api, fields, models
from odoo.fields import Domain

ROOM_TYPE_SELECTION = [
    ('classroom', "Salle classique"),
    ('amphitheater', "Amphithéâtre"),
    ('computer_lab', "Laboratoire informatique"),
    ('lab', "Laboratoire"),
    ('other', "Autre"),
]


class ExamRoom(models.Model):
    _name = 'exam.room'
    _description = "Salle d'examen"
    _inherit = ['mail.thread']
    _order = 'code'

    name = fields.Char("Nom de la salle", required=True, tracking=True)
    code = fields.Char("Code", required=True, tracking=True)
    capacity = fields.Integer("Capacité", required=True, tracking=True,
        help="Nombre maximal de places utilisables pour un examen.")
    room_type = fields.Selection(ROOM_TYPE_SELECTION, string="Type", required=True, default='classroom', tracking=True)
    building = fields.Char("Bâtiment")
    state = fields.Selection([
        ('available', "Disponible"),
        ('unavailable', "Indisponible"),
    ], string="État", required=True, default='available', tracking=True)
    equipment = fields.Text("Équipements et remarques")
    color = fields.Integer("Couleur")
    active = fields.Boolean("Active", default=True)
    unavailability_ids = fields.One2many('exam.room.unavailability', 'room_id', string="Indisponibilités")
    assignment_ids = fields.One2many('exam.assignment', 'room_id', string="Affectations")
    assignment_count = fields.Integer("Nombre d'examens", compute='_compute_assignment_count')

    _code_unique = models.Constraint('UNIQUE(code)', "Le code de la salle doit être unique.")
    _capacity_positive = models.Constraint('CHECK(capacity > 0)', "La capacité d'une salle doit être positive.")

    @api.depends('assignment_ids')
    def _compute_assignment_count(self):
        counts = dict(self.env['exam.assignment']._read_group(
            [('room_id', 'in', self.ids)], ['room_id'], ['__count']))
        for room in self:
            room.assignment_count = counts.get(room, 0)

    def _compute_display_name(self):
        for room in self:
            if room.code and room.name and room.code != room.name:
                room.display_name = f"{room.code} - {room.name}"
            else:
                room.display_name = room.name or room.code

    @api.model
    def _search_display_name(self, operator, value):
        if operator in ('ilike', 'not ilike', '=', '!=') and isinstance(value, str):
            domain = Domain('name', operator, value) | Domain('code', operator, value)
            return ~domain if operator in ('not ilike', '!=') else domain
        return super()._search_display_name(operator, value)

    def _get_busy_rooms(self, date_start, date_end, exclude_assignment_ids=()):
        """Return the rooms of ``self`` that cannot host an exam between the two datetimes."""
        overlap = Domain('date_start', '<', date_end) & Domain('date_end', '>', date_start)
        assignments = self.env['exam.assignment'].search(
            overlap & Domain('room_id', 'in', self.ids) & Domain('id', 'not in', list(exclude_assignment_ids)))
        unavailabilities = self.env['exam.room.unavailability'].search(
            overlap & Domain('room_id', 'in', self.ids))
        closed = self.filtered(lambda room: room.state == 'unavailable')
        return assignments.room_id | unavailabilities.room_id | closed

    def action_view_assignments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('exam_management.exam_assignment_action')
        action['domain'] = [('room_id', '=', self.id)]
        action['context'] = {'default_room_id': self.id}
        action['display_name'] = self.env._("Examens de la salle %s", self.display_name)
        return action
