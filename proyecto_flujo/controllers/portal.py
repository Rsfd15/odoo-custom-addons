from odoo import http
from odoo.http import request
from odoo.tools import consteq

from odoo.addons.sale.controllers.portal import CustomerPortal


class CustomerPortalFlujo(CustomerPortal):

    @http.route()
    def portal_order_page(self, order_id, report_type=None, access_token=None, **kw):
        respuesta = super().portal_order_page(order_id, report_type=report_type, access_token=access_token, **kw)
        # Igual que Odoo: solo cuenta si la abre el cliente con su enlace,
        # no un usuario interno ni la vista previa de enlaces.
        if (
            access_token
            and request.env.user.share
            and report_type not in ("html", "pdf", "text")
            and request.httprequest.headers.get("Odoo-Link-Preview") != "True"
        ):
            order = request.env["sale.order"].sudo().browse(int(order_id)).exists()
            if order and order.state in ("draft", "sent") and order.access_token and consteq(order.access_token, access_token):
                order._flujo_marcar_vista()
        return respuesta
