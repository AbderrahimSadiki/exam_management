from odoo import api, fields, models
from odoo.exceptions import ValidationError


class ExamSlotGenerateLine(models.TransientModel):
    _name = 'exam.slot.generate.line'
    _description = "Plage horaire à générer"
    _order = 'hour_start'

    wizard_id = fields.Many2one('exam.slot.generate', required=True, ondelete='cascade')
    hour_start = fields.Float("Début", required=True)
    hour_end = fields.Float("Fin", required=True)

    @api.constrains('hour_start', 'hour_end')
    def _check_hours(self):
        for line in self:
            if not 0 <= line.hour_start < line.hour_end <= 24:
                raise ValidationError(self.env._("Chaque plage horaire doit commencer avant de se terminer."))
