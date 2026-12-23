from datetime import UTC, datetime, time, timedelta
from zoneinfo import ZoneInfo

from odoo import api, fields, models
from odoo.exceptions import UserError


class ExamSlotGenerate(models.TransientModel):
    _name = 'exam.slot.generate'
    _description = "Génération des créneaux d'une session"

    session_id = fields.Many2one('exam.session', string="Session", required=True, ondelete='cascade')
    date_from = fields.Date("Du", required=True)
    date_to = fields.Date("Au", required=True)
    include_saturday = fields.Boolean("Inclure le samedi", default=True)
    include_sunday = fields.Boolean("Inclure le dimanche")
    line_ids = fields.One2many('exam.slot.generate.line', 'wizard_id', string="Plages horaires",
        default=lambda self: [
            fields.Command.create({'hour_start': 9.0, 'hour_end': 11.0}),
            fields.Command.create({'hour_start': 14.0, 'hour_end': 16.0}),
        ])

    @api.model
    def default_get(self, fields_list):
        res = super().default_get(fields_list)
        session = self.env['exam.session'].browse(res.get('session_id'))
        if session:
            res.setdefault('date_from', session.date_start)
            res.setdefault('date_to', session.date_end)
        return res

    @api.model_create_multi
    def create(self, vals_list):
        for vals in vals_list:
            session = self.env['exam.session'].browse(vals.get('session_id'))
            vals.setdefault('date_from', session.date_start)
            vals.setdefault('date_to', session.date_end)
        return super().create(vals_list)

    def action_generate(self):
        self.ensure_one()
        if not self.line_ids:
            raise UserError(self.env._("Ajoutez au moins une plage horaire."))
        if self.date_to < self.date_from:
            raise UserError(self.env._("La date de fin doit être postérieure à la date de début."))
        tz = ZoneInfo(self.session_id._get_timezone())
        existing = {(slot.date_start, slot.date_end) for slot in self.session_id.slot_ids}
        vals_list = []
        day = self.date_from
        while day <= self.date_to:
            weekday = day.weekday()
            if (weekday < 5 or (weekday == 5 and self.include_saturday)
                    or (weekday == 6 and self.include_sunday)):
                for line in self.line_ids.sorted('hour_start'):
                    start = self._to_utc(day, line.hour_start, tz)
                    end = self._to_utc(day, line.hour_end, tz)
                    if (start, end) not in existing:
                        vals_list.append({'session_id': self.session_id.id, 'date_start': start, 'date_end': end})
            day += timedelta(days=1)
        slots = self.env['exam.slot'].create(vals_list)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': self.env._("%s créneau(x) créé(s).", len(slots)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    @staticmethod
    def _to_utc(day, hour, tz):
        hours = int(hour)
        minutes = round((hour - hours) * 60)
        local = datetime.combine(day, time(hours, minutes), tzinfo=tz)
        return local.astimezone(UTC).replace(tzinfo=None)
