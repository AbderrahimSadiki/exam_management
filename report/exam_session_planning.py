from odoo import api, models


class ReportExamSessionPlanning(models.AbstractModel):
    _name = 'report.exam_management.report_session_planning'
    _description = "Planning général d'une session"

    @api.model
    def _get_report_values(self, docids, data=None):
        sessions = self.env['exam.session'].browse(docids)
        return {
            'doc_ids': sessions.ids,
            'doc_model': 'exam.session',
            'docs': sessions,
            'planning_days': {session.id: session._get_planning_days() for session in sessions},
        }
