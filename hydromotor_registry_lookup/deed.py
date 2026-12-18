import json
import re
from html.parser import HTMLParser
from urllib.request import build_opener, HTTPRedirectHandler, Request

ENDPOINT = 'https://portal.registryagency.bg/CR/api/Deeds/'
LIMIT = 4 * 1024 * 1024
FORMS = {'Акционерно дружество':'АД','Еднолично акционерно дружество':'ЕАД','Дружество с ограничена отговорност':'ООД','Еднолично дружество с ограничена отговорност':'ЕООД','Едноличен търговец':'ЕТ'}


def valid(uic):
    if not isinstance(uic, str) or not re.fullmatch(r'[0-9]{9}', uic) or uic == '000000000':
        return False
    digits = list(map(int, uic))
    value = sum(n*i for i,n in enumerate(digits[:8],1)) % 11
    if value == 10:
        value = (sum(n*i for i,n in enumerate(digits[:8],3)) % 11) % 10
    return value == digits[-1]


class Text(HTMLParser):
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.parts = []

    def handle_starttag(self, tag, attrs):
        if tag in ('br', 'p', 'div', 'hr'):
            self.parts.append('\n')

    def handle_data(self, data):
        self.parts.append(data)


def extract(uic, obj):
    status = obj.get('deedStatus')
    if not valid(uic) or obj.get('uic') != uic or type(status) is not int or status not in (1, 2):
        raise ValueError('Unverified identity or status')
    fields = {}
    for section in obj['sections']:
        if section.get('nameCode') != 'CR_GL_GENERAL_STATUS_L':
            continue
        for deed in section['subDeeds']:
            if deed.get('subDeedIsClosed') is not False or deed.get('subDeedStatus') != 2:
                continue
            for group in deed['groups']:
                if group.get('nameCode') != 'CR_GL_MAIN_CIRCUMSTANCES_L':
                    continue
                for field in group['fields']:
                    code = field.get('nameCode')
                    if code not in {f'CR_F_{n}_L' for n in (2,3,4,5,7,10,11)} or field.get('fieldOperation') == 2:
                        continue
                    if code in fields:
                        raise ValueError('Ambiguous field')
                    t = Text(); t.feed(field['htmlData']); t.close()
                    fields[code] = [' '.join(x.split()) for x in ''.join(t.parts).splitlines() if x.strip()]
    def values(n):
        return fields.get(f'CR_F_{n}_L', [])
    def value(n):
        return ' '.join(values(n))
    form = FORMS.get(value(3))
    address = values(5)
    city = next((re.fullmatch(r'Населено място:\s*(.+?)(?:,\s*п\.к\.\s*([0-9]{4}))?', x) for x in address if x.startswith('Населено място:')), None)
    if not form or not value(2) or not city or 'Държава: БЪЛГАРИЯ' not in address:
        raise ValueError('Unsupported or incomplete registry record')
    trailing = ' '.join(address[address.index(city.group(0))+1:])
    street = re.split(r'Адрес на електронна поща:|Телефон:|Факс:|Интернет страница:', trailing, maxsplit=1, flags=re.I)[0].strip()
    street = re.sub(r'^бул\./ул\.\s*', '', street)
    name = value(2)
    return dict(name=name if name.endswith(' '+form) else f'{name} {form}', city=city[1], zip=city[2] or '', street=street, foreign=value(4), representatives=[x.split(', Държава:')[0] for x in values(10) or values(7)], rule=value(11))


class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, *args, **kwargs):
        return None


def lookup(uic):
    if not valid(uic):
        raise ValueError('Invalid UIC')
    req = Request(ENDPOINT + uic, headers={'Accept':'application/json'})
    with build_opener(NoRedirect()).open(req, timeout=8) as response:
        if response.headers.get_content_type() != 'application/json':
            raise ValueError('Unexpected content type')
        body = response.read(LIMIT+1)
    if len(body) > LIMIT:
        raise ValueError('Registry response too large')
    return extract(uic, json.loads(body))


VIES_BG = 'https://ec.europa.eu/taxation_customs/vies/rest-api/ms/BG/vat/'


def vat_result(uic, result):
    if not valid(uic) or not isinstance(result, dict) or result.get('vatNumber') != uic:
        return 'unavailable', False
    if result.get('isValid') is True and result.get('userError') == 'VALID':
        return 'valid', 'BG' + uic
    if result.get('isValid') is False and result.get('userError') == 'INVALID':
        return 'invalid', False
    return 'unavailable', False


def check_bg_vat(uic):
    if not valid(uic):
        return 'unavailable', False
    req = Request(VIES_BG + uic, headers={'Accept': 'application/json'})
    try:
        with build_opener(NoRedirect()).open(req, timeout=4) as response:
            if response.headers.get_content_type() != 'application/json':
                return 'unavailable', False
            body = response.read(65537)
        if len(body) <= 65536:
            return vat_result(uic, json.loads(body))
    except (OSError, ValueError):
        pass
    return 'unavailable', False

