from odoo import api, fields, models
from odoo.exceptions import AccessError, ValidationError

from .policy import issue_error, locked, minutes, totals

SERVICE = 'hydromotor_service.group_service_user'
MANAGER = 'hydromotor_service.group_service_manager'
FAMILIES = [('pump', 'Бетонпомпа'), ('mixer', 'Бетоновоз'), ('pumi', 'PUMI'),
            ('plant', 'Бетонов възел'), ('mortar', 'Разтвори / торкрет'), ('other', 'Друга')]


def _guard(jobs):
    jobs.check_access('write')
    jobs.sorted('id').lock_for_update()
    for job in jobs:
        if job.x_company_id not in jobs.env.companies:
            raise AccessError('Заявката е извън активните фирми.')
        if locked(job.x_state, job.x_technician_signature, job.x_customer_signature):
            raise ValidationError('Заявката е подписана, приключена или отказана.')


def _employees(people, company):
    if not people:
        return
    people.check_access('read')
    if any(not p.active or p.company_id != company for p in people):
        raise ValidationError('Изберете активни служители от фирмата на документа.')


def _check_inputs(values, permitted):
    if set(values) - permitted:
        raise ValidationError('Непозволени данни или изчисляеми полета в записа.')


def _clean_defaults(records):
    # Do not let a caller provide default_counted, default_create_uid or a
    # default for any other protected/related field through the RPC context.
    return records.with_context({k: v for k, v in records.env.context.items()
                                 if not k.startswith('default_')})


class System(models.Model):
    _name = 'hm.service.system'
    _description = 'Система на машина'
    _order = 'name, id'

    name = fields.Char('Система', required=True)
    family = fields.Selection(FAMILIES, string='Само за тип машина', help='Празно = всички типове')
    active = fields.Boolean(default=True)


class Issue(models.Model):
    _name = 'hm.service.issue'
    _description = 'Проблем или профилактика'
    _order = 'id desc'

    job_id = fields.Many2one('x_hm_job', 'Заявка', required=True, index=True, ondelete='restrict')
    machine_id = fields.Many2one(related='job_id.x_machine_id', string='Машина', store=True, index=True)
    company_id = fields.Many2one(related='job_id.x_company_id', store=True, index=True)
    name = fields.Char('Кратко заглавие', required=True)
    family = fields.Selection(FAMILIES, string='Тип машина')
    kind = fields.Selection([('fault', 'Неизправност'), ('maintenance', 'Профилактика')],
                            string='Вид', default='fault', required=True)
    system_id = fields.Many2one('hm.service.system', 'Основна система', required=True,
                                ondelete='restrict', index=True,
                                default=lambda self: self.env.ref('hydromotor_service_team.sys_unknown'))
    extra_ids = fields.Many2many('hm.service.system', string='Засегнати и')
    component = fields.Char('Възел / компонент')
    symptom = fields.Text('Симптом и условия / планирана работа', required=True)
    diagnosis = fields.Text('Диагностика, измервания и кодове')
    cause = fields.Text('Установена причина')
    work = fields.Text('Извършена работа')
    result = fields.Text('Проба, резултат и следващи действия')
    photo = fields.Image('Снимка', max_width=1920, max_height=1920, attachment=True)
    state = fields.Selection([('new', 'Заявен'), ('progress', 'В работа'), ('parts', 'Чака части'),
                              ('visit', 'Следващо посещение'), ('done', 'Изпълнено')],
                             string='Резултат', required=True, default='new')
    leader_id = fields.Many2one('hr.employee.public', 'Отговорник за дейността', ondelete='restrict')
    team_ids = fields.Many2many('hr.employee.public', string='Назначени механици')
    line_ids = fields.One2many('hm.service.labour', 'issue_id', string='Труд', copy=False)
    total = fields.Float('Човекочасове', compute='_hours')

    @api.depends('line_ids.hours', 'line_ids.void_reason')
    def _hours(self):
        for issue in self:
            entries = ((ln.employee_id.id, ln.hours) for ln in issue.line_ids
                       if not ln.void_reason and ln.hours)
            try:
                issue.total = sum(totals(entries).values())
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc

    @api.model_create_multi
    def create(self, vals_list):
        vals_list = [dict(vals) for vals in vals_list]
        for vals in vals_list:
            vals.setdefault('job_id', self.env.context.get('default_job_id'))
            self._check_issue_inputs(vals)
        issues = super(Issue, _clean_defaults(self)).create(vals_list)
        issues._validate_issue()
        return issues

    def write(self, vals):
        self._check_issue_inputs(vals)
        if 'job_id' in vals and any(i.job_id.id != vals['job_id'] for i in self):
            raise ValidationError('Не премествайте проблем между заявки.')
        _guard(self.mapped('job_id'))
        ok = super().write(vals)
        self._validate_issue()
        return ok

    def _check_issue_inputs(self, vals):
        _check_inputs(vals, {'job_id', 'name', 'family', 'kind', 'system_id', 'extra_ids',
                             'component', 'symptom', 'diagnosis', 'cause', 'work', 'result',
                             'photo', 'state', 'leader_id', 'team_ids', 'line_ids'})

    def _validate_issue(self):
        _guard(self.mapped('job_id'))
        for issue in self:
            error = issue_error(issue.kind, issue.symptom, issue.system_id.id,
                                issue.extra_ids.ids, issue.state, issue.cause, issue.result)
            if error:
                raise ValidationError(error)
            if issue.state == 'done' and not (issue.work or '').strip():
                raise ValidationError('Опишете извършената работа.')
            if any(s.family and issue.family and s.family != issue.family
                   for s in issue.system_id | issue.extra_ids):
                raise ValidationError('Системата е за друг тип машина.')
            _employees(issue.team_ids | issue.leader_id, issue.job_id.x_company_id)
            if any(not ln.void_reason and ln.employee_id not in issue.team_ids for ln in issue.line_ids):
                raise ValidationError('Механик с отчетен труд не може да отпадне от екипа.')


class Labour(models.Model):
    _name = 'hm.service.labour'
    _description = 'Труд по проблем'
    _order = 'day desc, id desc'
    _rec_name = 'activity'

    issue_id = fields.Many2one('hm.service.issue', 'Проблем', index=True, required=True, ondelete='restrict')
    job_id = fields.Many2one(related='issue_id.job_id', string='Заявка', store=True, index=True)
    machine_id = fields.Many2one(related='issue_id.machine_id', string='Машина', store=True, index=True)
    system_id = fields.Many2one(related='issue_id.system_id', string='Основна система', store=True)
    company_id = fields.Many2one(related='issue_id.company_id', store=True, index=True)
    employee_id = fields.Many2one('hr.employee.public', 'Механик', required=True, index=True, ondelete='restrict')
    person_name = fields.Char('Име при отчитане', readonly=True, copy=False)
    day = fields.Date('Дата', required=True, default=fields.Date.context_today, index=True)
    activity = fields.Char('Дейност', required=True)
    hours = fields.Float('Време', required=True, aggregator=False)
    void_reason = fields.Char('Причина за анулиране', groups=SERVICE)
    counted = fields.Float('Човекочасове', compute='_count', store=True, aggregator='sum')

    @api.depends('hours', 'void_reason')
    def _count(self):
        for line in self:
            line.counted = 0.0 if line.void_reason else line.hours

    @api.model_create_multi
    def create(self, vals_list):
        prepared = []
        for vals in vals_list:
            vals = dict(vals)
            _check_inputs(vals, {'issue_id', 'employee_id', 'day', 'activity', 'hours'})
            person = self.env['hr.employee.public'].browse(vals.get('employee_id')).exists()
            if not person:
                raise ValidationError('Изберете механик.')
            person.check_access('read')
            vals['person_name'] = person.name
            prepared.append(vals)
        lines = super(Labour, _clean_defaults(self)).create(prepared)
        _guard(lines.mapped('issue_id.job_id'))
        for line in lines:
            issue = line.issue_id
            if line.void_reason or not (line.activity or '').strip():
                raise ValidationError('Необходим е ред с описана дейност без анулиране.')
            if line.employee_id not in issue.team_ids:
                raise ValidationError('Първо назначете механика към проблема.')
            _employees(line.employee_id, issue.job_id.x_company_id)
            if line.day > fields.Date.context_today(line):
                raise ValidationError('Не отчитайте бъдеща работа.')
            try:
                normalized = minutes(line.hours) / 60
                if abs(normalized - line.hours) > 1e-8:
                    raise ValidationError('Времето трябва да е до минута.')
            except ValueError as exc:
                raise ValidationError(str(exc)) from exc
        return lines

    def write(self, vals):
        if not vals:
            return super().write(vals)
        if set(vals) != {'void_reason'} or not self.env.user.has_group(MANAGER):
            raise AccessError('Стар ред не се редактира. Ръководител може да го анулира с причина.')
        if not (vals['void_reason'] or '').strip() or any(line.void_reason for line in self):
            raise ValidationError('Посочете причина само за действащ ред.')
        _guard(self.mapped('issue_id.job_id'))
        return super().write(vals)


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    hm_execution_lead_id = fields.Many2one('hr.employee.public', 'Отговорник за изпълнението',
                                            groups='sales_team.group_sale_salesman', copy=False,
                                            ondelete='restrict')
    hm_execution_team_ids = fields.Many2many('hr.employee.public', 'hm_sale_mechanic_rel', 'order_id',
                                             'employee_id', string='Планирани механици',
                                             groups='sales_team.group_sale_salesman', copy=False)

    @api.constrains('hm_execution_lead_id', 'hm_execution_team_ids', 'company_id')
    def _check_execution_team(self):
        if not self.env.user.has_group('sales_team.group_sale_salesman'):
            return
        for order in self:
            _employees(order.hm_execution_team_ids | order.hm_execution_lead_id, order.company_id)

    def action_hm_labour(self):
        self.ensure_one()
        self.check_access('read')
        if not self.env.user.has_group(SERVICE):
            raise AccessError('Справката изисква сервизни права.')
        return {'type': 'ir.actions.act_window', 'name': 'Отчетен труд',
                'res_model': 'hm.service.labour', 'views': [(False, 'list'), (False, 'pivot')],
                'domain': [('job_id.x_sale_order_id', '=', self.id),
                           ('company_id', '=', self.company_id.id)],
                'context': {'search_default_by_person': 1, 'create': False}}
