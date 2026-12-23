import math
from collections import defaultdict

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError


class ExamSessionAutoAssign(models.TransientModel):
    """Assisted planning: proposes slots, rooms and invigilators.

    The proposal is written on the session, which stays in planning: the
    manager reviews it, corrects it if needed, then validates the session.
    """
    _name = 'exam.session.auto.assign'
    _description = "Affectation automatique des examens"

    session_id = fields.Many2one('exam.session', string="Session", required=True, ondelete='cascade')
    assign_slots = fields.Boolean("Placer les examens sans créneau", default=True)
    assign_rooms = fields.Boolean("Affecter les salles", default=True)
    assign_invigilators = fields.Boolean("Affecter les surveillants", default=True)
    reset_existing = fields.Boolean("Recalculer les affectations existantes",
        help="Supprime les salles et surveillants déjà affectés avant de relancer le calcul. "
             "Les créneaux saisis manuellement sont conservés.")
    state = fields.Selection([('config', "Paramètres"), ('done', "Résultat")], default='config')
    result_html = fields.Html("Résultat", readonly=True, sanitize=False)

    def action_run(self):
        self.ensure_one()
        session = self.session_id
        if session.state not in ('draft', 'planning'):
            raise UserError(self.env._("L'affectation automatique n'est possible que pendant la planification."))
        if not session.exam_ids:
            raise UserError(self.env._("La session ne contient aucun examen."))
        if session.state == 'draft':
            session.action_start_planning()
        if self.reset_existing:
            session.assignment_ids.unlink()

        planner = _Planner(session)
        stats = defaultdict(int)
        unsatisfied = []
        if self.assign_slots:
            planner.assign_slots(stats, unsatisfied)
        if self.assign_rooms:
            planner.assign_rooms(stats, unsatisfied)
        if self.assign_invigilators:
            planner.assign_invigilators(stats, unsatisfied)

        self.write({'state': 'done', 'result_html': self._render_result(stats, unsatisfied)})
        return {
            'type': 'ir.actions.act_window',
            'res_model': self._name,
            'res_id': self.id,
            'view_mode': 'form',
            'target': 'new',
            'name': self.env._("Proposition de planning"),
        }

    def action_open_session(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'res_model': 'exam.session',
            'res_id': self.session_id.id,
            'view_mode': 'form',
            'target': 'current',
        }

    def _render_result(self, stats, unsatisfied):
        _ = self.env._
        rows = [
            (_("Examens placés sur un créneau"), stats['slots']),
            (_("Salles affectées"), stats['rooms']),
            (_("Surveillances attribuées"), stats['invigilators']),
        ]
        html = Markup('<table class="table table-sm o_exam_management_result"><tbody>%s</tbody></table>') % Markup().join(
            Markup('<tr><td>%s</td><td class="text-end fw-bold">%s</td></tr>') % row for row in rows)
        remaining = self.session_id._get_planning_issues()
        if unsatisfied:
            items = Markup().join(Markup('<li>%s</li>') % message for message in unsatisfied)
            html += Markup('<div class="alert alert-warning"><strong>%s</strong><ul class="mb-0">%s</ul></div>') % (
                _("Contraintes non satisfaites"), items)
        if not remaining:
            html += Markup('<div class="alert alert-success mb-0">%s</div>') % _(
                "La proposition respecte toutes les contraintes. Vérifiez-la puis validez la session.")
        else:
            html += Markup('<p class="mb-0">%s</p>') % _(
                "%s point(s) restent à traiter : consultez l'onglet Contrôle du planning de la session.",
                len(remaining))
        return html


class _Planner:
    """In-memory greedy planner working on a single session."""

    def __init__(self, session):
        self.session = session
        self.env = session.env
        self.rooms = self.env['exam.room'].search([('state', '=', 'available')], order='capacity, code')
        self.invigilators = self.env['exam.invigilator'].search([])
        slots = session.slot_ids
        period_start = min(slots.mapped('date_start'), default=False)
        period_end = max(slots.mapped('date_end'), default=False)

        self.room_busy = defaultdict(list)
        self.invigilator_busy = defaultdict(list)
        self.group_busy = defaultdict(list)
        self.invigilator_session_load = defaultdict(int)
        self.invigilator_day_load = defaultdict(int)
        if not period_start:
            return

        overlap = [('date_start', '<', period_end), ('date_end', '>', period_start)]
        for assignment in self.env['exam.assignment'].search(overlap):
            self.room_busy[assignment.room_id.id].append((assignment.date_start, assignment.date_end))
            for invigilator in assignment.invigilator_ids:
                self._book_invigilator(invigilator, assignment)
        for period in self.env['exam.room.unavailability'].search(overlap):
            self.room_busy[period.room_id.id].append((period.date_start, period.date_end))
        for period in self.env['exam.invigilator.unavailability'].search(overlap):
            self.invigilator_busy[period.invigilator_id.id].append((period.date_start, period.date_end))
        for exam in self.env['exam.exam'].search(overlap):
            for group in exam.group_ids:
                self.group_busy[group.id].append((exam.date_start, exam.date_end))

    # helpers --------------------------------------------------------

    @staticmethod
    def _overlaps(intervals, start, end, margin=0):
        delta = margin * 60
        return any((start - b_end).total_seconds() < delta and (b_start - end).total_seconds() < delta
                   for b_start, b_end in intervals)

    def _book_invigilator(self, invigilator, assignment):
        self.invigilator_busy[invigilator.id].append((assignment.date_start, assignment.date_end))
        if assignment.session_id == self.session:
            self.invigilator_session_load[invigilator.id] += 1
            day = self.session._local_date(assignment.date_start)
            self.invigilator_day_load[invigilator.id, day] += 1

    def _free_rooms(self, start, end, room_type=False):
        rooms = self.rooms.filtered(lambda r: not self._overlaps(self.room_busy[r.id], start, end))
        if room_type:
            rooms = rooms.filtered(lambda r: r.room_type == room_type)
        return rooms

    # steps ------------------------------------------------------------

    def assign_slots(self, stats, unsatisfied):
        _ = self.env._
        exams = self.session.exam_ids.filtered(lambda e: not e.slot_id).sorted(
            lambda e: (-e.student_count, -len(e.group_ids), e.name))
        slots = self.session.slot_ids.sorted('date_start')
        if exams and not slots:
            unsatisfied.append(_("Aucun créneau n'est défini pour la session : générez d'abord les créneaux."))
            return
        # students already placed per slot, split by required room type (False: any room)
        slot_load = defaultdict(int)
        group_day_load = defaultdict(int)
        for exam in self.session.exam_ids.filtered('slot_id'):
            slot_load[exam.slot_id.id, exam.room_type] += exam.student_count
            for group in exam.group_ids:
                group_day_load[group.id, self.session._local_date(exam.date_start)] += 1

        for exam in exams:
            candidates = []
            for slot in slots:
                if any(self._overlaps(self.group_busy[g.id], slot.date_start, slot.date_end) for g in exam.group_ids):
                    continue
                free_rooms = self._free_rooms(slot.date_start, slot.date_end, exam.room_type)
                if exam.room_type:
                    placed = slot_load[slot.id, exam.room_type]
                else:
                    placed = sum(load for (slot_id, _type), load in slot_load.items() if slot_id == slot.id)
                if sum(free_rooms.mapped('capacity')) - placed < exam.student_count:
                    continue
                day = self.session._local_date(slot.date_start)
                same_day = sum(group_day_load[g.id, day] for g in exam.group_ids)
                total_load = sum(load for (slot_id, _type), load in slot_load.items() if slot_id == slot.id)
                candidates.append(((same_day, total_load, slot.date_start), slot))
            if not candidates:
                unsatisfied.append(_("%s : aucun créneau compatible (groupes ou capacité).", exam.display_name))
                continue
            slot = min(candidates, key=lambda candidate: candidate[0])[1]
            exam.slot_id = slot
            stats['slots'] += 1
            slot_load[slot.id, exam.room_type] += exam.student_count
            for group in exam.group_ids:
                self.group_busy[group.id].append((slot.date_start, slot.date_end))
                group_day_load[group.id, self.session._local_date(slot.date_start)] += 1

    def assign_rooms(self, stats, unsatisfied):
        _ = self.env._
        exams = self.session.exam_ids.filtered(
            lambda e: e.slot_id and sum(e.assignment_ids.mapped('student_count')) < e.student_count
        ).sorted(lambda e: (e.date_start, -e.student_count))
        vals_list = []
        for exam in exams:
            remaining = exam.student_count - sum(exam.assignment_ids.mapped('student_count'))
            rooms = self._free_rooms(exam.date_start, exam.date_end, exam.room_type) - exam.assignment_ids.room_id
            while remaining > 0 and rooms:
                fitting = rooms.filtered(lambda r: r.capacity >= remaining)
                room = fitting[:1] if fitting else rooms.sorted('capacity', reverse=True)[:1]
                seats = min(room.capacity, remaining)
                vals_list.append({'exam_id': exam.id, 'room_id': room.id, 'student_count': seats})
                self.room_busy[room.id].append((exam.date_start, exam.date_end))
                rooms -= room
                remaining -= seats
                stats['rooms'] += 1
            if remaining > 0:
                unsatisfied.append(_(
                    "%(exam)s : %(count)s étudiants sans place, aucune salle libre adaptée.",
                    exam=exam.display_name, count=remaining))
        if vals_list:
            self.env['exam.assignment'].create(vals_list)

    def assign_invigilators(self, stats, unsatisfied):
        _ = self.env._
        session = self.session
        assignments = session.assignment_ids.filtered('date_start').sorted(lambda a: (a.date_start, -a.student_count))
        for assignment in assignments:
            missing = assignment._get_required_invigilator_count() - len(assignment.invigilator_ids)
            if missing <= 0:
                continue
            start, end = assignment.date_start, assignment.date_end
            day = session._local_date(start)
            candidates = []
            for invigilator in self.invigilators - assignment.invigilator_ids:
                if self._overlaps(self.invigilator_busy[invigilator.id], start, end, margin=session.rest_minutes):
                    continue
                daily_limit = session._get_daily_limit(invigilator)
                if daily_limit and self.invigilator_day_load[invigilator.id, day] >= daily_limit:
                    continue
                session_limit = invigilator.max_session_invigilations
                if session_limit and self.invigilator_session_load[invigilator.id] >= session_limit:
                    continue
                load = (self.invigilator_session_load[invigilator.id],
                        self.invigilator_day_load[invigilator.id, day], invigilator.id)
                candidates.append((load, invigilator))
            chosen = [invigilator for _load, invigilator in sorted(candidates, key=lambda c: c[0])[:missing]]
            if chosen:
                assignment.invigilator_ids = [fields.Command.link(invigilator.id) for invigilator in chosen]
                for invigilator in chosen:
                    self._book_invigilator(invigilator, assignment)
                stats['invigilators'] += len(chosen)
            if len(chosen) < missing:
                unsatisfied.append(_(
                    "%(exam)s, salle %(room)s : %(count)s surveillant(s) manquant(s), aucun intervenant disponible.",
                    exam=assignment.exam_id.display_name, room=assignment.room_id.code,
                    count=missing - len(chosen)))
