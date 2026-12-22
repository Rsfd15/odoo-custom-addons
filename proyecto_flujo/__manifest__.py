{
    "name": "Flujo de proyectos",
    "summary": "Cotización → pedido → proyecto y subproyectos por sucursal",
    "version": "20.0.1.1.0",
    "category": "Services/Project",
    "license": "LGPL-3",
    "author": "Tu empresa",
    "depends": ["sale_project", "sale_management"],
    "data": [
        "security/res_groups.xml",
        "data/mail_activity_type.xml",
        "data/project_plantilla.xml",
        "views/sale_order_views.xml",
        "views/project_project_views.xml",
        "views/menus.xml",
        "data/textos.xml",
    ],
    "installable": True,
}
