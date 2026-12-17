from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _hm_report_narration_duplicates_reference(self):
        """Hide a plain duplicate only in the PDF, not on the invoice record."""
        import html
        import re

        self.ensure_one()
        ref = (self.ref or '').strip()
        if self.move_type != 'out_invoice' or not ref or ref == (self.invoice_origin or '').strip():
            return False
        text = (self.narration or '').strip()
        wrapper = re.fullmatch(r'<(p|div)(?:\s+data-oe-version="[0-9.]+")?>([^<>]*)</\1>', text)
        if wrapper:
            text = wrapper.group(2)
        elif '<' in text or '>' in text:
            return False
        return html.unescape(text).strip() == ref

    def _get_name_invoice_report(self):
        self.ensure_one()
        fiscal_country = self.company_id.account_fiscal_country_id or self.company_id.country_id
        if self.move_type == "out_invoice" and fiscal_country.code == "BG":
            return "hydromotor_report_signatures.report_customer_invoice_document"
        return super()._get_name_invoice_report()
