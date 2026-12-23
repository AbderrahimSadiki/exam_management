from odoo import api, models


class ReportExamInvigilatorSchedule(models.AbstractModel):
    _name = 'report.exam_management.report_invigilator_schedule'
    _description = "Planning individuel de surveillance"

    @api.model
    def _get_report_values(self, docids, data=None):
        data = data or {}
        invigilators = self.env['exam.invigilator'].browse(docids or data.get('invigilator_ids') or [])
        session = self.env['exam.session'].browse(data.get('session_id'))
        assignments = {}
        for invigilator in invigilators:
            if session:
                lines = invigilator.assignment_ids.filtered(lambda a: a.session_id == session)
            else:
                lines = invigilator.assignment_ids.filtered(lambda a: a.session_id.state in ('validated', 'closed'))
            assignments[invigilator.id] = lines.sorted('date_start')
        return {
            'doc_ids': invigilators.ids,
            'doc_model': 'exam.invigilator',
            'docs': invigilators,
            'session': session,
            'assignments': assignments,
        }
