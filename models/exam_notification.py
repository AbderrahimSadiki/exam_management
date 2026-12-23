from odoo import fields, models


class ExamNotification(models.Model):
    _name = 'exam.notification'
    _description = "Notification envoyée à un intervenant"
    _order = 'create_date desc, id desc'
    _rec_name = 'subject'

    session_id = fields.Many2one('exam.session', string="Session", required=True, ondelete='cascade', index=True)
    invigilator_id = fields.Many2one(
        'exam.invigilator', string="Intervenant", required=True, ondelete='cascade', index=True)
    notification_type = fields.Selection([
        ('convocation', "Convocation"),
        ('update', "Mise à jour"),
    ], string="Type", required=True)
    email_to = fields.Char("Destinataire")
    subject = fields.Char("Objet")
    assignment_count = fields.Integer("Surveillances")
    mail_id = fields.Many2one('mail.mail', string="E-mail", ondelete='set null', readonly=True)
    state = fields.Selection(related='mail_id.state', string="Statut d'envoi", store=True)
    failure_reason = fields.Text(related='mail_id.failure_reason', string="Motif de l'échec")

    def action_resend(self):
        for notification in self:
            notification.session_id._notify_invigilators(
                notification.invigilator_id, notification.notification_type)
        return True

    def action_send_now(self):
        self.mail_id.filtered(lambda m: m.state in ('outgoing', 'exception')).send()
        return True
