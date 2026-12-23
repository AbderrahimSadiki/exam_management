from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ExamRoomUnavailability(models.Model):
    _name = 'exam.room.unavailability'
    _description = "Indisponibilité d'une salle"
    _order = 'date_start desc'

    room_id = fields.Many2one('exam.room', string="Salle", required=True, ondelete='cascade', index=True)
    date_start = fields.Datetime("Début", required=True)
    date_end = fields.Datetime("Fin", required=True)
    reason = fields.Char("Motif")

    _dates_check = models.Constraint(
        'CHECK(date_end > date_start)', "La fin d'une indisponibilité doit être postérieure à son début.")

    @api.constrains('room_id', 'date_start', 'date_end')
    def _check_planned_exams(self):
        for period in self:
            clash = self.env['exam.assignment'].search([
                ('room_id', '=', period.room_id.id),
                ('date_start', '<', period.date_end),
                ('date_end', '>', period.date_start),
            ], limit=1)
            if clash:
                raise ValidationError(self.env._(
                    "La salle %(room)s accueille déjà l'examen %(exam)s sur cette période.",
                    room=period.room_id.display_name, exam=clash.exam_id.display_name))
