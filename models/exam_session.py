from collections import Counter, defaultdict

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools import format_date

SEMESTER_SELECTION = [(f's{index}', f"S{index}") for index in range(1, 11)]

DEFAULT_TIMEZONE = 'Africa/Casablanca'


class ExamSession(models.Model):
    _name = 'exam.session'
    _description = "Session d'examens"
    _inherit = ['mail.thread', 'mail.activity.mixin']
    _order = 'date_start desc, id desc'

    def _default_academic_year(self):
        today = fields.Date.context_today(self)
        first_year = today.year if today.month >= 9 else today.year - 1
        return f"{first_year}/{first_year + 1}"

    name = fields.Char("Intitulé", required=True, tracking=True)
    academic_year = fields.Char("Année universitaire", required=True, default=_default_academic_year)
    semester = fields.Selection(SEMESTER_SELECTION, string="Semestre")
    session_type = fields.Selection([
        ('normal', "Session normale"),
        ('retake', "Session de rattrapage"),
    ], string="Type de session", required=True, default='normal')
    date_start = fields.Date("Début", required=True, tracking=True)
    date_end = fields.Date("Fin", required=True, tracking=True)
    state = fields.Selection([
        ('draft', "Préparation"),
        ('planning', "Planification"),
        ('validated', "Validée"),
        ('closed', "Clôturée"),
    ], string="Statut", required=True, default='draft', tracking=True, copy=False)
    manager_id = fields.Many2one(
        'res.users', string="Responsable", default=lambda self: self.env.user, tracking=True)
    validated_by_id = fields.Many2one('res.users', string="Validée par", readonly=True, copy=False)
    validation_date = fields.Datetime("Date de validation", readonly=True, copy=False)
    note = fields.Html("Consignes générales",
        help="Consignes reprises dans les convocations envoyées aux surveillants.")

    min_invigilators = fields.Integer("Surveillants minimum par salle", default=2)
    max_invigilators = fields.Integer("Surveillants maximum par salle", default=3,
        help="0 signifie aucune limite.")
    students_per_invigilator = fields.Integer("Étudiants par surveillant", default=40,
        help="Un surveillant supplémentaire est demandé par tranche d'étudiants. 0 désactive la règle.")
    max_daily_invigilations = fields.Integer("Surveillances maximum par jour", default=2,
        help="Limite appliquée à chaque intervenant. 0 signifie aucune limite.")
    rest_minutes = fields.Integer("Repos minimum entre deux surveillances (min)", default=30)

    slot_ids = fields.One2many('exam.slot', 'session_id', string="Créneaux")
    exam_ids = fields.One2many('exam.exam', 'session_id', string="Examens")
    assignment_ids = fields.One2many('exam.assignment', 'session_id', string="Affectations")
    notification_ids = fields.One2many('exam.notification', 'session_id', string="Notifications")

    slot_count = fields.Integer("Nombre de créneaux", compute='_compute_counts')
    exam_count = fields.Integer("Nombre d'examens", compute='_compute_counts')
    planned_exam_count = fields.Integer("Examens planifiés", compute='_compute_counts')
    invigilator_count = fields.Integer("Nombre de surveillants", compute='_compute_counts')
    notification_count = fields.Integer("Nombre de notifications", compute='_compute_counts')
    planning_progress = fields.Float("Avancement", compute='_compute_counts')
    issue_count = fields.Integer("Points à corriger", compute='_compute_planning_issues')
    blocking_issue_count = fields.Integer("Conflits bloquants", compute='_compute_planning_issues')
    planning_issues_html = fields.Html("Contrôle du planning", compute='_compute_planning_issues', sanitize=False)

    _dates_check = models.Constraint(
        'CHECK(date_end >= date_start)', "La date de fin de la session doit être postérieure à sa date de début.")
    _rules_check = models.Constraint(
        'CHECK(min_invigilators >= 0 AND max_invigilators >= 0 AND students_per_invigilator >= 0 '
        'AND max_daily_invigilations >= 0 AND rest_minutes >= 0)',
        "Les règles de planification ne peuvent pas être négatives.")

    @api.depends('slot_ids', 'exam_ids.state', 'assignment_ids.invigilator_ids', 'notification_ids')
    def _compute_counts(self):
        for session in self:
            session.slot_count = len(session.slot_ids)
            session.exam_count = len(session.exam_ids)
            session.planned_exam_count = len(session.exam_ids.filtered(lambda e: e.state == 'assigned'))
            session.invigilator_count = len(session.assignment_ids.invigilator_ids)
            session.notification_count = len(session.notification_ids)
            session.planning_progress = (
                100.0 * session.planned_exam_count / session.exam_count if session.exam_count else 0.0)

    @api.depends(
        'exam_ids.slot_id', 'exam_ids.student_count', 'assignment_ids.room_id', 'assignment_ids.student_count',
        'assignment_ids.invigilator_ids', 'min_invigilators', 'max_invigilators', 'students_per_invigilator',
        'max_daily_invigilations', 'rest_minutes')
    def _compute_planning_issues(self):
        for session in self:
            issues = session._get_planning_issues() if session.id else []
            session.issue_count = len(issues)
            session.blocking_issue_count = len([issue for issue in issues if issue['level'] == 'error'])
            session.planning_issues_html = session._render_planning_issues(issues)

    @api.constrains('max_invigilators', 'min_invigilators')
    def _check_invigilator_rules(self):
        for session in self:
            if session.max_invigilators and session.max_invigilators < session.min_invigilators:
                raise UserError(self.env._(
                    "Le nombre maximum de surveillants par salle doit être supérieur ou égal au minimum."))

    def write(self, vals):
        if 'date_start' in vals or 'date_end' in vals or 'name' in vals:
            if self.filtered(lambda s: s.state == 'closed'):
                raise UserError(self.env._("Une session clôturée ne peut plus être modifiée."))
        return super().write(vals)

    # ------------------------------------------------------------
    # Helpers
    # ------------------------------------------------------------

    def _get_timezone(self):
        self.ensure_one()
        return self.manager_id.tz or self.env.user.tz or DEFAULT_TIMEZONE

    def _local_date(self, value):
        """Calendar day of a UTC datetime in the session timezone."""
        return fields.Datetime.context_timestamp(self.with_context(tz=self._get_timezone()), value).date()

    def _get_daily_limit(self, invigilator):
        limits = [limit for limit in (self.max_daily_invigilations, invigilator.max_daily_invigilations) if limit > 0]
        return min(limits) if limits else 0

    def _get_planning_issues(self):
        """Check the whole planning of the session.

        :return: list of dicts with a ``level`` (``error`` blocks the validation,
                 ``warning`` is informative) and a ``message``.
        """
        self.ensure_one()
        _ = self.env._
        issues = []

        def add(level, message):
            issues.append({'level': level, 'message': message})

        for exam in self.exam_ids.sorted(lambda e: (e.date_start or fields.Datetime.now(), e.name)):
            if not exam.slot_id:
                add('error', _("%s : aucun créneau n'est défini.", exam.display_name))
                continue
            exam_day = self._local_date(exam.date_start)
            if not self.date_start <= exam_day <= self.date_end:
                add('error', _("%s : le créneau est en dehors des dates de la session.", exam.display_name))
            if not exam.assignment_ids:
                add('error', _("%s : aucune salle n'est affectée.", exam.display_name))
                continue
            if exam.assigned_capacity < exam.student_count:
                add('error', _(
                    "%(exam)s : %(seats)s places affectées pour un effectif de %(students)s étudiants.",
                    exam=exam.display_name, seats=exam.assigned_capacity, students=exam.student_count))
            for assignment in exam.assignment_ids:
                count = len(assignment.invigilator_ids)
                required = assignment._get_required_invigilator_count()
                if count < self.min_invigilators:
                    add('error', _(
                        "%(exam)s, salle %(room)s : %(count)s surveillant(s) pour un minimum de %(min)s.",
                        exam=exam.display_name, room=assignment.room_id.code, count=count, min=self.min_invigilators))
                elif count < required:
                    add('warning', _(
                        "%(exam)s, salle %(room)s : %(required)s surveillants recommandés pour %(students)s étudiants.",
                        exam=exam.display_name, room=assignment.room_id.code, required=required,
                        students=assignment.student_count))
                if self.max_invigilators and count > self.max_invigilators:
                    add('warning', _(
                        "%(exam)s, salle %(room)s : %(count)s surveillants dépassent le maximum de %(max)s.",
                        exam=exam.display_name, room=assignment.room_id.code, count=count, max=self.max_invigilators))

        assignments_by_invigilator = defaultdict(list)
        for assignment in self.assignment_ids:
            for invigilator in assignment.invigilator_ids:
                assignments_by_invigilator[invigilator].append(assignment)

        for invigilator, assignments in assignments_by_invigilator.items():
            assignments.sort(key=lambda a: a.date_start)
            daily_limit = self._get_daily_limit(invigilator)
            per_day = Counter(self._local_date(a.date_start) for a in assignments)
            for day, count in sorted(per_day.items()):
                if daily_limit and count > daily_limit:
                    add('error', _(
                        "%(name)s : %(count)s surveillances le %(day)s pour une limite de %(limit)s par jour.",
                        name=invigilator.name, count=count, day=format_date(self.env, day), limit=daily_limit))
            if invigilator.max_session_invigilations and len(assignments) > invigilator.max_session_invigilations:
                add('error', _(
                    "%(name)s : %(count)s surveillances pour une limite de %(limit)s sur la session.",
                    name=invigilator.name, count=len(assignments), limit=invigilator.max_session_invigilations))
            for previous, following in zip(assignments, assignments[1:]):
                gap = (following.date_start - previous.date_end).total_seconds() / 60
                if gap < 0:
                    add('error', _(
                        "%(name)s est affecté simultanément à %(first)s et %(second)s.",
                        name=invigilator.name, first=previous.exam_id.display_name,
                        second=following.exam_id.display_name))
                elif gap < self.rest_minutes and self._local_date(previous.date_end) == self._local_date(
                        following.date_start):
                    add('warning', _(
                        "%(name)s : %(gap)s minutes de repos seulement entre %(first)s et %(second)s.",
                        name=invigilator.name, gap=int(gap), first=previous.exam_id.display_name,
                        second=following.exam_id.display_name))
        return issues

    def _render_planning_issues(self, issues):
        if not self.exam_ids:
            return Markup('<p class="text-muted mb-0">%s</p>') % self.env._("Aucun examen dans cette session.")
        if not issues:
            return Markup('<div class="alert alert-success mb-0" role="status">%s</div>') % self.env._(
                "Le planning respecte toutes les contraintes : il peut être validé.")
        errors = [issue['message'] for issue in issues if issue['level'] == 'error']
        warnings = [issue['message'] for issue in issues if issue['level'] == 'warning']
        html = Markup()
        if errors:
            items = Markup().join(Markup('<li>%s</li>') % message for message in errors)
            html += Markup('<div class="alert alert-danger" role="alert"><strong>%s</strong><ul class="mb-0">%s</ul></div>') % (
                self.env._("Conflits bloquants (%s)", len(errors)), items)
        if warnings:
            items = Markup().join(Markup('<li>%s</li>') % message for message in warnings)
            html += Markup('<div class="alert alert-warning mb-0" role="alert"><strong>%s</strong><ul class="mb-0">%s</ul></div>') % (
                self.env._("Points d'attention (%s)", len(warnings)), items)
        return html

    def _get_planning_days(self):
        """Assignments of the session grouped by local day, for the general planning report."""
        self.ensure_one()
        days = defaultdict(lambda: self.env['exam.assignment'])
        for assignment in self.assignment_ids.sorted(lambda a: (a.date_start, a.exam_id.name, a.room_id.code)):
            days[self._local_date(assignment.date_start)] |= assignment
        return [
            (format_date(self.env, day, date_format='EEEE d MMMM y').capitalize(), assignments)
            for day, assignments in sorted(days.items())
        ]

    def _notify_invigilators(self, invigilators, notification_type=None):
        """Send each invigilator an e-mail with his own schedule for the session.

        :param notification_type: ``convocation`` or ``update``; when not given,
            an update is sent to the invigilators already convened for the session.
        """
        self.ensure_one()
        invigilators = invigilators.filtered('email')
        if not invigilators:
            return self.env['exam.notification']
        templates = {
            'convocation': self.env.ref('exam_management.mail_template_exam_convocation'),
            'update': self.env.ref('exam_management.mail_template_exam_update'),
        }
        already_notified = self.notification_ids.invigilator_id
        report = self.env.ref('exam_management.action_report_invigilator_schedule')
        notification_vals = []
        for invigilator in invigilators:
            kind = notification_type or ('update' if invigilator in already_notified else 'convocation')
            template = templates[kind]
            pdf_content, _report_format = self.env['ir.actions.report']._render_qweb_pdf(
                report, invigilator.ids, data={'session_id': self.id, 'invigilator_ids': invigilator.ids})
            attachment = self.env['ir.attachment'].create({
                'name': f"Planning_surveillances_{invigilator.employee_number}.pdf",
                'raw': pdf_content,
                'mimetype': 'application/pdf',
                'res_model': 'exam.invigilator',
                'res_id': invigilator.id,
            })
            lines = invigilator._prepare_schedule_lines(self)
            mail_id = template.with_context(
                exam_session_name=self.name,
                exam_session_note=self.note,
                exam_lines=lines,
            ).send_mail(invigilator.id, email_values={'attachment_ids': [attachment.id]})
            mail = self.env['mail.mail'].browse(mail_id)
            notification_vals.append({
                'session_id': self.id,
                'invigilator_id': invigilator.id,
                'notification_type': kind,
                'mail_id': mail.id,
                'email_to': invigilator.email,
                'subject': mail.subject,
                'assignment_count': len(lines),
            })
            invigilator.message_post(
                body=self.env._("%(type)s envoyée pour la session %(session)s.",
                    type=dict(self.env['exam.notification']._fields['notification_type'].selection)[kind],
                    session=self.name),
                attachment_ids=[attachment.copy().id],
                subtype_xmlid='mail.mt_note',
            )
            if invigilator.user_id:
                # Internal Odoo notification for invigilators who have a user account
                invigilator.message_notify(
                    partner_ids=invigilator.user_id.partner_id.ids,
                    subject=mail.subject,
                    body=self.env._(
                        "Vos surveillances pour la session %(session)s sont disponibles : "
                        "%(count)s épreuve(s). Le planning individuel est joint à la fiche.",
                        session=self.name, count=len(lines)),
                )
        return self.env['exam.notification'].create(notification_vals)

    # ------------------------------------------------------------
    # Actions
    # ------------------------------------------------------------

    def action_start_planning(self):
        self.filtered(lambda s: s.state == 'draft').write({'state': 'planning'})

    def action_reset_to_draft(self):
        self.filtered(lambda s: s.state == 'planning').write({'state': 'draft'})

    def action_validate(self):
        for session in self:
            if session.state != 'planning':
                raise UserError(self.env._("Seule une session en planification peut être validée."))
            if not session.exam_ids:
                raise UserError(self.env._("La session %s ne contient aucun examen.", session.name))
            errors = [issue['message'] for issue in session._get_planning_issues() if issue['level'] == 'error']
            if errors:
                raise UserError(self.env._(
                    "Le planning de la session %(session)s ne peut pas être validé :\n\n%(errors)s",
                    session=session.name, errors="\n".join(f"- {error}" for error in errors)))
        self.write({
            'state': 'validated',
            'validated_by_id': self.env.uid,
            'validation_date': fields.Datetime.now(),
        })
        for session in self:
            session._notify_invigilators(session.assignment_ids.invigilator_ids)
        return True

    def action_reopen(self):
        self.filtered(lambda s: s.state == 'validated').write({'state': 'planning'})

    def action_close(self):
        self.filtered(lambda s: s.state == 'validated').write({'state': 'closed'})

    def action_send_notifications(self):
        self.ensure_one()
        notifications = self._notify_invigilators(self.assignment_ids.invigilator_ids)
        return {
            'type': 'ir.actions.client',
            'tag': 'display_notification',
            'params': {
                'type': 'success',
                'message': self.env._("%s notification(s) préparée(s) pour envoi.", len(notifications)),
                'next': {'type': 'ir.actions.act_window_close'},
            },
        }

    def action_open_auto_assign(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Affectation automatique"),
            'res_model': 'exam.session.auto.assign',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_session_id': self.id},
        }

    def action_open_slot_generate(self):
        self.ensure_one()
        return {
            'type': 'ir.actions.act_window',
            'name': self.env._("Générer les créneaux"),
            'res_model': 'exam.slot.generate',
            'view_mode': 'form',
            'target': 'new',
            'context': {'default_session_id': self.id},
        }

    def _action_open(self, xml_id, domain, context=None):
        action = self.env['ir.actions.act_window']._for_xml_id(xml_id)
        action['domain'] = domain
        action['context'] = dict(context or {})
        first_slot = self.slot_ids.sorted('date_start')[:1]
        if first_slot:
            # open calendar views on the session period rather than on today
            action['context']['initial_date'] = fields.Datetime.to_string(first_slot.date_start)
        return action

    def action_view_exams(self):
        self.ensure_one()
        return self._action_open('exam_management.exam_exam_action', [('session_id', '=', self.id)],
            {'default_session_id': self.id, 'search_default_groupby_date': 1})

    def action_view_slots(self):
        self.ensure_one()
        return self._action_open('exam_management.exam_slot_action', [('session_id', '=', self.id)],
            {'default_session_id': self.id})

    def action_view_planning(self):
        self.ensure_one()
        return self._action_open('exam_management.exam_assignment_action', [('session_id', '=', self.id)])

    def action_view_notifications(self):
        self.ensure_one()
        return self._action_open('exam_management.exam_notification_action', [('session_id', '=', self.id)])

    def action_print_planning(self):
        return self.env.ref('exam_management.action_report_session_planning').report_action(self)

    def action_print_invigilator_schedules(self):
        self.ensure_one()
        invigilators = self.assignment_ids.invigilator_ids
        if not invigilators:
            raise UserError(self.env._("Aucun surveillant n'est encore affecté dans cette session."))
        return self.env.ref('exam_management.action_report_invigilator_schedule').report_action(
            invigilators, data={'session_id': self.id, 'invigilator_ids': invigilators.ids})
