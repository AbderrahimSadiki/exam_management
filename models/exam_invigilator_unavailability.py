from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ExamInvigilatorUnavailability(models.Model):
    _name = 'exam.invigilator.unavailability'
    _description = "Indisponibilité d'un intervenant"
    _order = 'date_start desc'

    invigilator_id = fields.Many2one(
        'exam.invigilator', string="Intervenant", required=True, ondelete='cascade', index=True)
    date_start = fields.Datetime("Début", required=True)
    date_end = fields.Datetime("Fin", required=True)
    reason = fields.Char("Motif")

    _dates_check = models.Constraint(
        'CHECK(date_end > date_start)', "La fin d'une indisponibilité doit être postérieure à son début.")

    @api.constrains('invigilator_id', 'date_start', 'date_end')
    def _check_planned_invigilations(self):
        for period in self:
            clash = self.env['exam.assignment'].search([
                ('invigilator_ids', 'in', period.invigilator_id.ids),
                ('date_start', '<', period.date_end),
                ('date_end', '>', period.date_start),
            ], limit=1)
            if clash:
                raise ValidationError(self.env._(
                    "%(name)s surveille déjà l'examen %(exam)s sur cette période.",
                    name=period.invigilator_id.name, exam=clash.exam_id.display_name))
