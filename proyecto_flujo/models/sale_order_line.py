from odoo import models


class SaleOrderLine(models.Model):
    _inherit = "sale.order.line"

    def _timesheet_create_project_prepare_values(self):
        """Si un producto está configurado para crear proyecto, también le pasa
        los datos del pedido (tipo, condición, principal y sucursal)."""
        values = super()._timesheet_create_project_prepare_values()
        values.update(self.order_id._flujo_valores_proyecto())
        return values
