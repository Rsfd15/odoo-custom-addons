from odoo import models


class AccountMove(models.Model):
    _inherit = "account.move"

    def _invoice_paid_hook(self):
        """Al pagarse una factura (por ejemplo, la del anticipo) se revisa al momento
        si ya se puede liberar la compra, sin esperar a la revisión automática."""
        res = super()._invoice_paid_hook()
        pedidos = self.sudo().line_ids.sale_line_ids.order_id
        proyectos = pedidos.project_ids.filtered(lambda p: p.x_etapa_compra == "espera_pago")
        for proyecto in proyectos:
            if proyecto._flujo_anticipo_cubierto():
                proyecto._flujo_liberar_compra("anticipo pagado")
        return res
