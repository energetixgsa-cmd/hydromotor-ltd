from odoo import models

from .reference_policy import duplicate_note, reference_text


def _job_references(order, lines, invoice=False):
    # The caller has already checked its source document. Fetch only the
    # reference of jobs matching both the company's and customer's order.
    if not order or not order.company_id or not order.partner_id:
        return []
    if not order.env['x_hm_job'].has_access('read') or not lines.has_access('read'):
        return []
    direct = [('x_sale_order_id', '=', order.id)]
    explicit = lines.mapped('x_hm_job_id').ids if 'x_hm_job_id' in lines._fields else []
    if explicit:
        domain = [('id', 'in', explicit)] if invoice else ['|', ('id', 'in', explicit), *direct]
    elif invoice and 'x_hm_job_id' in lines._fields and order.order_line.mapped('x_hm_job_id'):
        return []
    else:
        domain = direct
    jobs = order.env['x_hm_job'].search(domain + [
        ('x_company_id', '=', order.company_id.id),
        ('x_partner_id.commercial_partner_id', '=', order.partner_id.commercial_partner_id.id),
        ('x_state', '!=', 'cancel'), ('x_reference', '!=', False),
        '|', ('x_sale_order_id', '=', False), ('x_sale_order_id', '=', order.id),
    ])
    return jobs.mapped('x_reference') if not invoice or explicit or len(jobs) == 1 else []


class SaleOrder(models.Model):
    _inherit = 'sale.order'

    def _hm_duplicate_protocol_note(self, text, refs):
        return duplicate_note(text, refs)

    def _hm_print_service_refs(self):
        self.ensure_one()
        self.check_access('read')
        return reference_text(_job_references(self, self.order_line))


class AccountMove(models.Model):
    _inherit = 'account.move'

    def _hm_duplicate_protocol_note(self, text, refs):
        return duplicate_note(text, refs)

    def _hm_print_service_refs(self, report_lines):
        self.ensure_one()
        if self.move_type != 'out_invoice':
            return ''
        self.check_access('read')
        if not self.env['sale.order.line'].has_access('read') or not self.env['sale.order'].has_access('read'):
            return ''
        sale_lines = report_lines.filtered(lambda line: line.move_id == self).mapped('sale_line_ids')
        refs = []
        for order in sale_lines.order_id:
            if order.company_id != self.company_id or order.partner_id.commercial_partner_id != self.commercial_partner_id:
                continue
            refs.extend(_job_references(order, sale_lines.filtered(lambda line: line.order_id == order), invoice=True))
        return reference_text(refs)
