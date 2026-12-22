from odoo import api, models

# Textos de Odoo que en español salen mal traducidos (p. ej. "Citas").
TEXTOS = [
    ("ir.ui.menu", "sale.menu_sale_quotations", "Cotizaciones"),
    ("ir.ui.menu", "sale.menu_sale_order", "Pedidos de venta"),
    ("ir.actions.act_window", "sale.action_quotations_with_onboarding", "Cotizaciones"),
    ("ir.actions.act_window", "sale.action_quotations", "Cotizaciones"),
    ("ir.actions.act_window", "sale.action_orders", "Pedidos de venta"),
    ("account.payment.term", "account.account_payment_term_30days", "30 días"),
    ("account.payment.term", "account.account_payment_term_immediate", "Pago inmediato"),
]

ESTADOS_PEDIDO = {
    "draft": "Cotización",
    "sent": "Cotización enviada",
    "sale": "Pedido de venta",
    "cancel": "Cancelado",
}


class ProyectoFlujoTextos(models.AbstractModel):
    _name = "proyecto_flujo.textos"
    _description = "Corrige textos de Odoo en español"

    @api.model
    def _aplicar(self):
        idiomas = self.env["res.lang"].search([("code", "=like", "es%")]).mapped("code")
        if not idiomas:
            return
        for modelo, xmlid, texto in TEXTOS:
            registro = self.env.ref(xmlid, raise_if_not_found=False)
            if not registro:
                continue
            for codigo in idiomas:
                registro.sudo().with_context(lang=codigo).write({"name": texto})

        opciones = self.env["ir.model.fields.selection"].sudo().search([
            ("field_id.model", "=", "sale.order"),
            ("field_id.name", "=", "state"),
        ])
        for opcion in opciones:
            if opcion.value in ESTADOS_PEDIDO:
                for codigo in idiomas:
                    opcion.with_context(lang=codigo).write({"name": ESTADOS_PEDIDO[opcion.value]})
        self.env.transaction.invalidate_ormcache("stable")
