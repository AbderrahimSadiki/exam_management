from odoo import api, fields, models


class ExamDepartment(models.Model):
    _name = 'exam.department'
    _description = "Département"
    _order = 'name'

    name = fields.Char("Nom", required=True, translate=True)
    code = fields.Char("Code")
    active = fields.Boolean("Actif", default=True)
    invigilator_ids = fields.One2many('exam.invigilator', 'department_id', string="Intervenants")
    invigilator_count = fields.Integer("Nombre d'intervenants", compute='_compute_invigilator_count')

    _code_unique = models.Constraint('UNIQUE(code)', "Le code du département doit être unique.")

    @api.depends('invigilator_ids')
    def _compute_invigilator_count(self):
        for department in self:
            department.invigilator_count = len(department.invigilator_ids)
