from urllib.error import HTTPError

from odoo import api, models, _
from odoo.exceptions import UserError
from odoo.fields import Domain

from .deed import check_bg_vat, lookup, valid


class ResPartner(models.Model):
    _inherit = 'res.partner'

    @api.model
    def hm_registry_preview(self, uic):
        if not self.env.user.has_group('base.group_user'):
            raise UserError(_('Справката е само за вътрешни потребители.'))
        self.check_access('create')
        if not valid(uic):
            raise UserError(_('Въведи валиден деветцифрен ЕИК.'))
        bg = self.env.ref('base.bg')
        scope = Domain('is_company', '=', True)
        identity = (Domain('company_registry', '=', uic) & (Domain('country_id', '=', bg.id) | Domain('country_id', '=', False))) | Domain('vat', '=ilike', 'BG' + uic)
        partners = self.with_context(active_test=False).search(scope & identity, limit=10)
        if partners:
            return {'matches': partners.read(['name', 'active'])}
        try:
            d = lookup(uic)
        except HTTPError as exc:
            if exc.code == 404:
                raise UserError(_('Няма фирма за този ЕИК в регистъра.')) from None
            raise UserError(_('Регистърът не отговаря. Опитай по-късно.')) from None
        except (OSError, ValueError, TypeError, KeyError, AttributeError):
            raise UserError(_('Справката е недостъпна или не е в очаквания формат.')) from None
        vat_status, vat_number = check_bg_vat(uic)
        return {'matches': [], 'vat_status': vat_status, 'vat_number': vat_number, 'values': {**{k: d[k] for k in ('name', 'city', 'zip', 'street')}, 'country_id': bg.id},
                'country_name': bg.display_name, 'representatives': d['representatives'], 'rule': d['rule']}
