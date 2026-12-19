"""Run only on an isolated Odoo 19 database with the service module."""
from odoo import Command, fields
from odoo.exceptions import AccessError, ValidationError
from odoo.tests import tagged
from odoo.tests.common import TransactionCase


@tagged('post_install', '-at_install')
class TestServiceTeam(TransactionCase):
    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        env = cls.env
        partner = env['res.partner'].create({'name': 'Team test company', 'is_company': True})
        product = env['product.product'].create({
            'name': 'Test pump', 'type': 'consu', 'is_storable': True,
            'tracking': 'serial', 'x_hm_is_machine': True,
        })
        lot = env['stock.lot'].create({'name': 'PUMP-TEAM-001', 'product_id': product.id,
                                        'company_id': env.company.id})
        machine = env['x_hm_machine'].create({'x_name': 'Test dossier', 'x_lot_id': lot.id,
                                              'x_company_id': env.company.id, 'x_partner_id': partner.id})
        cls.job = env['x_hm_job'].create({
            'x_machine_id': machine.id, 'x_partner_id': partner.id, 'x_name': 'Team test',
            'x_state': 'new', 'x_technician_id': env.uid, 'x_labor_hours': 2.0,
        })
        cls.people = env['hr.employee'].create([{'name': n, 'company_id': env.company.id}
                                                for n in ('Demo One', 'Demo Two', 'Other')])
        cls.order = env['sale.order'].create({'partner_id': partner.id})
        cls.job.write({'x_sale_order_id': cls.order.id})
        cls.issue = env['hm.service.issue'].create({
            'job_id': cls.job.id, 'name': 'Pressure', 'symptom': 'Low pressure',
            'system_id': env.ref('hydromotor_service_team.sys_hyd').id,
            'extra_ids': [Command.link(env.ref('hydromotor_service_team.sys_control').id)],
            'team_ids': [Command.set(cls.people.ids[:2])],
        })

    def _line(self, who=0, hours=1.5):
        return self.env['hm.service.labour'].create({
            'issue_id': self.issue.id, 'activity': 'Check', 'day': fields.Date.today(),
            'employee_id': self.people[who].id, 'hours': hours,
        })

    def test_hours_and_sale_isolation(self):
        before = self.order.amount_total, self.order.order_line.ids, self.job.x_labor_hours
        self._line(0, 1)
        self._line(1, 2)
        self.assertEqual(self.issue.total, 3.0)
        self.assertEqual(self.job.x_hmt_hours, 3.0)
        self.assertEqual(before, (self.order.amount_total, self.order.order_line.ids, self.job.x_labor_hours))
        self.assertEqual(self.job.x_hmt_issue_ids, self.issue)

    def test_invalid_entries(self):
        for employee, hours in [(2, 1), (0, 0), (0, -1), (0, 24.5)]:
            with self.assertRaises(ValidationError), self.env.cr.savepoint():
                self._line(employee, hours)
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.issue.write({'state': 'done'})

    def test_history(self):
        line = self._line()
        self.assertEqual(line.person_name, self.people[0].name)
        with self.assertRaises(AccessError), self.env.cr.savepoint():
            line.write({'hours': 3})
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self.issue.write({'team_ids': [Command.clear()]})
        self.job.write({'x_state': 'cancel'})
        with self.assertRaises(ValidationError), self.env.cr.savepoint():
            self._line()

    def test_resolved_views(self):
        for model, xmlid, marker in [
            ('x_hm_job', 'hydromotor_service.job_form', 'x_hmt_issue_ids'),
            ('x_hm_machine', 'hydromotor_service.machine_form', 'machine_history'),
            ('sale.order', 'sale.view_order_form', 'hm_execution_team_ids'),
        ]:
            if marker == 'machine_history':
                marker = str(self.env.ref('hydromotor_service_team.machine_history').id)
            view = self.env[model].get_view(self.env.ref(xmlid).id, 'form')
            self.assertIn(marker, view['arch'])
