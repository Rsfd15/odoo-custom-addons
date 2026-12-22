import logging

from odoo import api, models

_logger = logging.getLogger(__name__)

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
        """Pone los textos en todos los idiomas español instalados.
        Solo escribe lo que esté distinto; devuelve cuántos cambió."""
        idiomas = self.env["res.lang"].search([("code", "=like", "es%")]).mapped("code")
        cambios = 0
        if not idiomas:
            return cambios
        for _modelo, xmlid, texto in TEXTOS:
            registro = self.env.ref(xmlid, raise_if_not_found=False)
            if not registro:
                continue
            for codigo in idiomas:
                registro_lang = registro.sudo().with_context(lang=codigo)
                if registro_lang.name != texto:
                    registro_lang.write({"name": texto})
                    cambios += 1

        opciones = self.env["ir.model.fields.selection"].sudo().search([
            ("field_id.model", "=", "sale.order"),
            ("field_id.name", "=", "state"),
        ])
        for opcion in opciones:
            if opcion.value not in ESTADOS_PEDIDO:
                continue
            for codigo in idiomas:
                opcion_lang = opcion.with_context(lang=codigo)
                if opcion_lang.name != ESTADOS_PEDIDO[opcion.value]:
                    opcion_lang.write({"name": ESTADOS_PEDIDO[opcion.value]})
                    cambios += 1
        if cambios:
            self.env.transaction.invalidate_ormcache("stable")
        return cambios

    def _register_hook(self):
        """Al arrancar Odoo, revisa que los textos sigan bien (por si un idioma
        se cargó sin pasar por los caminos normales)."""
        super()._register_hook()
        try:
            with self.env.cr.savepoint():
                cambios = self.sudo()._aplicar()
            if cambios:
                _logger.info("proyecto_flujo: %s textos corregidos al arrancar", cambios)
        except Exception:  # noqa: BLE001 - nunca impedir que Odoo arranque por esto
            _logger.warning("proyecto_flujo: no se pudieron revisar los textos al arrancar", exc_info=True)


class IrModuleModule(models.Model):
    _inherit = "ir.module.module"

    def _load_module_terms(self, modules, langs, overwrite=False):
        """Cada vez que Odoo carga traducciones (instalar un idioma, actualizar
        módulos), vuelve a poner nuestros textos encima de los de Odoo."""
        res = super()._load_module_terms(modules, langs, overwrite=overwrite)
        if any(lang.startswith("es") for lang in langs) and "proyecto_flujo.textos" in self.env:
            self.env["proyecto_flujo.textos"].sudo()._aplicar()
        return res
