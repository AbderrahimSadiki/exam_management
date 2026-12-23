from odoo import api, fields, models

LEVEL_SELECTION = [
    ('1', "1re année"),
    ('2', "2e année"),
    ('3', "3e année"),
    ('4', "4e année"),
    ('5', "5e année"),
]


class ExamGroup(models.Model):
    _name = 'exam.group'
    _description = "Groupe d'étudiants"
    _order = 'program_id, level, name'

    name = fields.Char("Nom", required=True)
    program_id = fields.Many2one('exam.program', string="Filière", required=True, index=True)
    level = fields.Selection(LEVEL_SELECTION, string="Niveau", required=True)
    level_code = fields.Char("Code niveau", compute='_compute_level_code', store=True)
    student_count = fields.Integer("Effectif", default=0)
    active = fields.Boolean("Actif", default=True)

    _student_count_positive = models.Constraint(
        'CHECK(student_count >= 0)', "L'effectif d'un groupe ne peut pas être négatif.")

    @api.depends('program_id.code', 'level')
    def _compute_level_code(self):
        for group in self:
            group.level_code = f"{group.program_id.code or ''}{group.level or ''}"
