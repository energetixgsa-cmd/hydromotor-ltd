from odoo import Command, _, api, fields, models
from odoo.exceptions import AccessError, UserError

from .packing_math import calculate, validate_selection


class PackingWizard(models.TransientModel):
    _name = 'hydromotor.packing.wizard'
    _description = 'Shipment Packing List'

    invoice_ids = fields.Many2many('account.move', readonly=True, required=True)
    consignee_id = fields.Many2one('res.partner', required=True, string='Consignee')
    shipment_date = fields.Date(required=True, default=fields.Date.context_today)
    tare_kg = fields.Float(string='Total pallet tare (kg)', digits=(12, 3))
    pallet_ids = fields.One2many('hydromotor.packing.pallet', 'wizard_id', string='Pallets')

    @api.model
    def _checked_invoices(self, invoices):
        if not self.env.user.has_group('account.group_account_invoice'):
            raise AccessError(_('Packing List requires invoicing access.'))
        existing = invoices.exists()
        if existing != invoices:
            raise UserError(_('One or more selected invoices no longer exist.'))
        invoices.check_access('read')
        try:
            validate_selection(invoices)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        if invoices.company_id not in self.env.companies:
            raise AccessError(_('The invoice company is not enabled for this session.'))
        return invoices

    @api.model
    def default_get(self, field_list):
        vals = super().default_get(field_list)
        if self.env.context.get('active_model') != 'account.move':
            return vals
        ids = self.env.context.get('active_ids') or [self.env.context.get('active_id')]
        if not isinstance(ids, (list, tuple)) or not all(type(i) is int and i > 0 for i in ids):
            raise UserError(_('Select the customer invoices first.'))
        invoices = self._checked_invoices(self.env['account.move'].browse(list(dict.fromkeys(ids))))
        if 'invoice_ids' in field_list:
            vals['invoice_ids'] = [Command.set(invoices.ids)]
        if 'consignee_id' in field_list:
            addresses = [(inv.partner_shipping_id or inv.partner_id) for inv in invoices]
            consignee = addresses[0] if all(p == addresses[0] for p in addresses) else self.env['res.partner']
            if consignee:
                consignee.check_access('read')
            vals['consignee_id'] = consignee.id
        return vals

    def _packing_values(self):
        self.ensure_one()
        self.check_access('read')
        invoices = self._checked_invoices(self.invoice_ids)
        consignee = self.consignee_id
        if not consignee or not self.shipment_date:
            raise UserError(_('Enter the consignee and shipment date.'))
        consignee.check_access('read')
        company = invoices.company_id
        if consignee.company_id and consignee.company_id != company:
            raise UserError(_('The consignee belongs to another company.'))
        self.pallet_ids.check_access('read')
        try:
            rows, totals = calculate([
                (p.length_cm, p.width_cm, p.height_cm, p.net_kg) for p in self.pallet_ids
            ], self.tare_kg)
        except ValueError as exc:
            raise UserError(str(exc)) from exc
        d = self.shipment_date
        months = ('January', 'February', 'March', 'April', 'May', 'June', 'July', 'August',
                  'September', 'October', 'November', 'December')
        return {
            'shipper': self._party(company.partner_id, company.name),
            'consignee': self._party(consignee),
            'date_label': f'{d.day} {months[d.month - 1]} {d.year}',
            'invoices': sorted(invoices.mapped('name')),
            'rows': rows,
            'totals': totals,
        }

    @api.model
    def _party(self, partner, name=None):
        partner = partner.with_context(lang='en_US')
        partner.check_access('read')
        commercial = partner.commercial_partner_id
        commercial.check_access('read')
        return {
            'name': name or commercial.name,
            'address': [line for line in (
                partner.street, partner.street2,
                ' '.join(filter(None, (partner.zip, partner.city))),
                partner.state_id.name, partner.country_id.name,
            ) if line],
            'vat': partner.vat or commercial.vat,
        }

    def action_print(self):
        self._packing_values()
        return self.env.ref('hydromotor_packing_list.action_report_packing').report_action(self, config=False)


class PackingPallet(models.TransientModel):
    _name = 'hydromotor.packing.pallet'
    _description = 'Packing List Pallet'
    _order = 'id'

    wizard_id = fields.Many2one('hydromotor.packing.wizard', required=True, ondelete='cascade')
    length_cm = fields.Float(string='Length (cm)', required=True, digits=(12, 3))
    width_cm = fields.Float(string='Width (cm)', required=True, digits=(12, 3))
    height_cm = fields.Float(string='Height (cm)', required=True, digits=(12, 3))
    net_kg = fields.Float(string='Net weight (kg)', required=True, digits=(12, 3))

    @api.constrains('wizard_id')
    def _check_wizard_owner(self):
        self.wizard_id.check_access('write')


class PackingReport(models.AbstractModel):
    _name = 'report.hydromotor_packing_list.report_packing'
    _description = 'Packing List PDF'

    @api.model
    def _get_report_values(self, docids, data=None):
        wizard = self.env['hydromotor.packing.wizard'].browse(docids)
        if len(wizard) != 1:
            raise UserError(_('Open a Packing List from the selected invoices first.'))
        return {'o': wizard, 'packing': wizard._packing_values()}
