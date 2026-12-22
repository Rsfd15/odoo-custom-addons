from markupsafe import Markup

from odoo import api, fields, models

from .selecciones import (
    CONDICIONES_PAGO,
    PREPAGO_POR_CONDICION,
    TERMINO_POR_CONDICION,
    TIPOS_SERVICIO,
)


class SaleOrder(models.Model):
    _inherit = "sale.order"

    x_condicion_pago = fields.Selection(
        CONDICIONES_PAGO,
        string="Condición de pago",
        default="50_50",
        required=True,
        tracking=True,
        help="Define el anticipo que se cobra en el portal y el término de pago de las facturas.",
    )
    x_tipo_servicio = fields.Selection(
        TIPOS_SERVICIO,
        string="Tipo de servicio",
        default="instalacion",
        required=True,
        tracking=True,
    )
    x_empresa_id = fields.Many2one(
        related="partner_id.commercial_partner_id",
        string="Empresa",
    )
    x_proyecto_principal_id = fields.Many2one(
        "project.project",
        string="Proyecto principal",
        tracking=True,
        domain="[('is_template', '=', False), ('x_proyecto_principal_id', '=', False),"
        " ('x_empresa_id', '=', x_empresa_id)]",
        help="Si se llena, el proyecto que se cree al aceptar será un subproyecto de este "
        "(por ejemplo, un mantenimiento a una sucursal).",
    )

    # --- La condición de pago manda sobre el anticipo y el término ---

    @api.depends("company_id", "x_condicion_pago")
    def _compute_prepayment_percent(self):
        super()._compute_prepayment_percent()
        for order in self:
            if order.x_condicion_pago in PREPAGO_POR_CONDICION:
                order.prepayment_percent = PREPAGO_POR_CONDICION[order.x_condicion_pago]

    @api.depends("partner_id", "x_condicion_pago")
    def _compute_payment_term_id(self):
        super()._compute_payment_term_id()
        for order in self:
            xmlid = TERMINO_POR_CONDICION.get(order.x_condicion_pago)
            termino = xmlid and order.env.ref(xmlid, raise_if_not_found=False)
            if termino and termino.active:
                order.payment_term_id = termino

    @api.depends("partner_id")
    def _compute_partner_shipping_id(self):
        """Odoo elige solo la primera dirección de entrega de la empresa, que aquí
        sería una sucursal cualquiera. Si el cliente es la empresa, la sucursal
        se elige a mano."""
        super()._compute_partner_shipping_id()
        for order in self:
            if order.partner_id and order.partner_id == order.partner_id.commercial_partner_id:
                order.partner_shipping_id = order.partner_id

    @api.onchange("partner_id")
    def _onchange_partner_limpia_principal(self):
        if self.x_proyecto_principal_id and self.x_proyecto_principal_id.x_empresa_id != self.x_empresa_id:
            self.x_proyecto_principal_id = False

    # --- Aviso a Administración cuando el cliente acepta ---

    def _action_confirm(self):
        res = super()._action_confirm()
        self._avisar_administracion()
        return res

    def _avisar_administracion(self):
        grupo = self.env.ref("proyecto_flujo.group_flujo_administracion", raise_if_not_found=False)
        if not grupo:
            return
        usuarios = grupo.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)
        tipo = self.env.ref("proyecto_flujo.mail_act_cliente_acepto")
        for order in self:
            if order.prepayment_percent > 0:
                resumen = "Cliente aceptó: revisar anticipo"
                nota = Markup("%s aceptó la cotización. Revisa el anticipo del %s%%.") % (
                    order.partner_id.display_name,
                    round(order.prepayment_percent * 100),
                )
            else:
                resumen = "Cliente aceptó: asignar compra"
                nota = Markup("%s aceptó la cotización (%s, sin anticipo). Ya se puede asignar la compra.") % (
                    order.partner_id.display_name,
                    dict(CONDICIONES_PAGO)[order.x_condicion_pago],
                )
            for usuario in usuarios:
                order.sudo().activity_schedule(
                    activity_type_id=tipo.id,
                    summary=resumen,
                    note=nota,
                    user_id=usuario.id,
                )
