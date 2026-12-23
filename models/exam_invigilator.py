from odoo import api, fields, models
from odoo.fields import Domain
from odoo.tools import format_date

INVIGILATOR_TYPE_SELECTION = [
    ('permanent', "Enseignant permanent"),
    ('temporary', "Enseignant vacataire"),
    ('administrative', "Personnel administratif"),
    ('other', "Autre"),
]


class ExamInvigilator(models.Model):
    _name = 'exam.invigilator'
    _description = "Intervenant"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'name'

    name = fields.Char("Nom et prénom", required=True, tracking=True)
    employee_number = fields.Char("Matricule", required=True, tracking=True)
    email = fields.Char("E-mail professionnel", required=True, tracking=True)
    phone = fields.Char("Téléphone")
    department_id = fields.Many2one('exam.department', string="Département", tracking=True)
    invigilator_type = fields.Selection(
        INVIGILATOR_TYPE_SELECTION, string="Type d'intervenant", required=True, default='permanent', tracking=True)
    user_id = fields.Many2one('res.users', string="Utilisateur lié",
        help="Utilisateur Odoo de l'intervenant, utilisé pour le filtre 'Mes surveillances'.")
    max_daily_invigilations = fields.Integer("Surveillances maximum par jour", default=2,
        help="0 signifie que seule la règle de la session s'applique.")
    max_session_invigilations = fields.Integer("Surveillances maximum par session", default=0,
        help="0 signifie aucune limite.")
    color = fields.Integer("Couleur")
    active = fields.Boolean("Actif", default=True, tracking=True)
    unavailability_ids = fields.One2many('exam.invigilator.unavailability', 'invigilator_id', string="Indisponibilités")
    assignment_ids = fields.Many2many(
        'exam.assignment', 'exam_assignment_invigilator_rel', 'invigilator_id', 'assignment_id',
        string="Surveillances")
    assignment_count = fields.Integer("Nombre de surveillances", compute='_compute_assignment_count')
    notification_ids = fields.One2many('exam.notification', 'invigilator_id', string="Notifications")

    _employee_number_unique = models.Constraint(
        'UNIQUE(employee_number)', "Le matricule d'un intervenant doit être unique.")

    @api.depends('assignment_ids')
    def _compute_assignment_count(self):
        for invigilator in self:
            invigilator.assignment_count = len(invigilator.assignment_ids)

    @api.model
    def _search_display_name(self, operator, value):
        if operator in ('ilike', 'not ilike', '=', '!=') and isinstance(value, str):
            domain = Domain('name', operator, value) | Domain('employee_number', operator, value)
            return ~domain if operator in ('not ilike', '!=') else domain
        return super()._search_display_name(operator, value)

    def _get_busy_invigilators(self, date_start, date_end, exclude_assignment_ids=()):
        """Return the invigilators of ``self`` who cannot supervise between the two datetimes."""
        overlap = Domain('date_start', '<', date_end) & Domain('date_end', '>', date_start)
        assignments = self.env['exam.assignment'].search(
            overlap & Domain('invigilator_ids', 'in', self.ids) & Domain('id', 'not in', list(exclude_assignment_ids)))
        unavailabilities = self.env['exam.invigilator.unavailability'].search(
            overlap & Domain('invigilator_id', 'in', self.ids))
        return (assignments.invigilator_ids & self) | unavailabilities.invigilator_id

    def _prepare_schedule_lines(self, session):
        """Values used by the notification e-mails: one line per invigilation of the session."""
        self.ensure_one()
        tz_env = self.with_context(tz=session._get_timezone())
        lines = []
        assignments = self.assignment_ids.filtered(lambda a: a.session_id == session).sorted('date_start')
        for assignment in assignments:
            start = fields.Datetime.context_timestamp(tz_env, assignment.date_start)
            end = fields.Datetime.context_timestamp(tz_env, assignment.date_end)
            lines.append({
                'date': format_date(self.env, start.date(), date_format='EEEE d MMMM y'),
                'hours': f"{start:%H:%M} - {end:%H:%M}",
                'exam': assignment.exam_id.name,
                'level': assignment.exam_id.level_code or '',
                'room': assignment.room_id.display_name,
                'instructions': assignment.exam_id.instructions or '',
            })
        return lines

    def action_view_assignments(self):
        self.ensure_one()
        action = self.env['ir.actions.act_window']._for_xml_id('exam_management.exam_assignment_action')
        action['domain'] = [('invigilator_ids', 'in', self.ids)]
        action['context'] = {}
        action['display_name'] = self.env._("Surveillances de %s", self.name)
        return action

    def action_print_schedule(self):
        return self.env.ref('exam_management.action_report_invigilator_schedule').report_action(self)
