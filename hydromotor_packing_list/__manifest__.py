{
    'name': 'Hydromotor Packing List',
    'version': '19.0.1.0.0',
    'summary': 'Print a shipment packing list from customer invoices',
    'category': 'Accounting/Accounting',
    'author': 'Hydromotor',
    'license': 'LGPL-3',
    'depends': ['account', 'web'],
    'data': [
        'security/ir.model.access.csv',
        'views/packing_wizard.xml',
        'report/packing_report.xml',
    ],
    'installable': True,
    'application': False,
    'auto_install': False,
}
