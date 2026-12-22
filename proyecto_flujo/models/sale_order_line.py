from odoo import models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _timesheet_create_project_prepare_values(self):
        """Pasa al proyecto nuevo los datos del pedido: tipo, condición,
        proyecto principal y sucursal."""
        values = super()._timesheet_create_project_prepare_values()
        order = self.order_id
        sucursal = order.partner_shipping_id
        values.update({
            "x_tipo_servicio": order.x_tipo_servicio,
            "x_condicion_pago": order.x_condicion_pago,
            "x_proyecto_principal_id": order.x_proyecto_principal_id.id,
            "x_sucursal_id": sucursal.id if sucursal and sucursal != order.partner_id else False,
        })
        return values
