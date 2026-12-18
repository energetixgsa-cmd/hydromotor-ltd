from lxml import etree, html
from markupsafe import Markup

from odoo import api, fields, models
from odoo.addons.base.models.ir_qweb import QwebContent


class SaleOrder(models.Model):
    _inherit = "sale.order"

    hm_print_invoice_address = fields.Boolean(
        string="Печат: адрес за фактуриране", default=True,
    )
    hm_print_shipping_address = fields.Boolean(
        string="Печат: адрес за доставка", default=True,
    )

    hm_available_partner_bank_ids = fields.Many2many(
        comodel_name="res.partner.bank",
        compute="_compute_hm_available_partner_bank_ids",
        string="Available Company Bank Accounts",
    )
    hm_partner_bank_id = fields.Many2one(
        comodel_name="res.partner.bank",
        string="Банкова сметка за документа",
        default=lambda self: self._default_hm_partner_bank_id(),
        help=(
            "Bank account printed on the quotation/order/pro-forma. "
            "The same account is transferred to invoices created from this sales order."
        ),
    )

    @api.model
    def _default_hm_partner_bank_id(self):
        company = self.env.company
        banks = company.partner_id.bank_ids.filtered(
            lambda bank: not bank.company_id or bank.company_id == company
        )
        return banks[:1]

    @api.depends("company_id")
    def _compute_hm_available_partner_bank_ids(self):
        for order in self:
            company = order.company_id or self.env.company
            order.hm_available_partner_bank_ids = company.partner_id.bank_ids.filtered(
                lambda bank: not bank.company_id or bank.company_id == company
            )

    @api.onchange("company_id")
    def _onchange_company_id_hm_partner_bank_id(self):
        for order in self:
            available = order.hm_available_partner_bank_ids
            if order.hm_partner_bank_id not in available:
                order.hm_partner_bank_id = available[:1]

    def _hm_label_report_address(self, rendered, bulgarian, company=False):
        """Label an existing QWeb address fragment without replacing its source."""
        # Odoo 19 stores body-based t-set fragments as lazy QwebContent.
        if not isinstance(rendered, (Markup, QwebContent)):
            return rendered
        fragment = Markup(rendered)
        if not fragment.strip():
            return rendered
        try:
            root = html.fragment_fromstring(fragment, create_parent=True)
        except (etree.ParserError, ValueError):
            return rendered
        candidates = root.xpath(
            './/address//*[@itemprop="streetAddress" or @itemprop="addressLocality" or @itemprop="addressCountry"][normalize-space()]'
        )
        label = etree.Element('strong', style='display:block;font-weight:700;')
        label.text = 'Адрес:' if bulgarian else 'Address:'
        if candidates:
            target = candidates[0]
            label.tail, target.text = target.text, None
            target.insert(0, label)
        elif company:
            breaks = root.xpath('(.//ul[@name="company_address_list"]/li[1]//p/br)[1]')
            if breaks and (breaks[0].tail or '').strip():
                target = breaks[0]
                label.tail, target.tail = target.tail, None
                target.addnext(label)
        changed = label.getparent() is not None
        vat_rows = root.xpath(
            './/ul[@name="company_address_list"]/li[position() > 1][span]' if company
            else './div[address]/following-sibling::p[1][span]'
        )
        for row in vat_rows:
            prefix = row.text or ''
            name, sep, suffix = prefix.partition(':')
            if not sep or suffix.strip() or name.strip().casefold() not in {
                'ддс', 'ддс №', 'ддс номер', 'vat', 'vat no.', 'vat no', 'vat number', 'tax id',
            }:
                continue
            vat_label = etree.Element('strong', style='font-weight:700;')
            vat_label.text = name.lstrip() + sep
            vat_label.tail = suffix
            row.text = name[:len(name) - len(name.lstrip())]
            row.insert(0, vat_label)
            changed = True
        if not changed:
            return rendered
        # QWeb supplied safe markup; lxml serializes text and labels.
        outer = html.tostring(root, encoding='unicode', method='html')
        return Markup(outer[len('<div>'):-len('</div>')])

    def _hm_report_extra_addresses(self, company_partner):
        def address_key(partner):
            if not partner:
                return None
            postal = tuple(" ".join((value or "").split()).casefold() for value in (
                partner.street, partner.street2, partner.zip, partner.city,
            ))
            if not any(postal):
                return None
            return (*postal, partner.state_id.id, partner.country_id.id)

        main_key = address_key(company_partner)
        invoice = self.partner_invoice_id
        shipping = self.partner_shipping_id
        invoice_key = address_key(invoice) if self.hm_print_invoice_address else None
        shipping_key = address_key(shipping) if self.hm_print_shipping_address else None
        show_invoice = bool(invoice_key and invoice_key != main_key)
        show_shipping = bool(shipping_key and shipping_key != main_key)
        if show_invoice and show_shipping and invoice_key == shipping_key:
            return [('both', invoice)]
        return ([('invoice', invoice)] if show_invoice else []) + (
            [('shipping', shipping)] if show_shipping else []
        )

    def _prepare_invoice(self):
        values = super()._prepare_invoice()
        # Explicit False keeps grouping keys comparable and preserves a cleared choice.
        values["partner_bank_id"] = self.hm_partner_bank_id.id or False
        return values

    def _get_invoice_grouping_keys(self):
        # A combined invoice can carry only one intended method and recipient bank.
        return super()._get_invoice_grouping_keys() + [
            "preferred_payment_method_line_id", "partner_bank_id",
        ]
