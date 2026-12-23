from odoo import fields, models


class ExamProgram(models.Model):
    _name = 'exam.program'
    _description = "Filière"
    _order = 'code, name'

    name = fields.Char("Intitulé", required=True, translate=True)
    code = fields.Char("Code", required=True, help="Code court utilisé pour les niveaux, par exemple GI.")
    department_id = fields.Many2one('exam.department', string="Département")
    group_ids = fields.One2many('exam.group', 'program_id', string="Groupes")
    color = fields.Integer("Couleur")
    active = fields.Boolean("Actif", default=True)

    _code_unique = models.Constraint('UNIQUE(code)', "Le code de la filière doit être unique.")

    def _compute_display_name(self):
        for program in self:
            program.display_name = f"{program.code} - {program.name}" if program.code else program.name
