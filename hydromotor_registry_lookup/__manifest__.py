{
    'name': 'Hydromotor – Company Registry Lookup',
    'version': '19.0.1.0.3',
    'author': 'Hydromotor',
    'depends': ['web', 'hydromotor_report_signatures'],
    'license': 'LGPL-3',
    'data': ['views/partner.xml'],
    'assets': {'web.assets_backend': ['hydromotor_registry_lookup/static/src/js/lookup.js', 'hydromotor_registry_lookup/static/src/xml/lookup.xml']},
    'installable': True,
}
