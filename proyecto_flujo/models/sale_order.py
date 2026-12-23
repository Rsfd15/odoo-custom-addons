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
    x_nombre_proyecto = fields.Char(
        string="Nombre del proyecto",
        tracking=True,
        help="Cómo se llamará el proyecto que se crea cuando el cliente acepte. "
        "Si se deja vacío, se arma con el número, el cliente y el tipo de servicio.",
    )
    x_visto_cliente = fields.Datetime(
        string="Vista por el cliente",
        readonly=True,
        copy=False,
        help="Primera vez que el cliente abrió la cotización desde el enlace del correo.",
    )
    x_visto_ultima = fields.Datetime(
        string="Última vez vista",
        readonly=True,
        copy=False,
    )
    x_proyecto_principal_id = fields.Many2one(
        "project.project",
        string="Subproyecto de",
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

    @api.depends("company_id")
    def _compute_require_signature(self):
        """El cliente siempre firma en línea para aceptar."""
        super()._compute_require_signature()
        for order in self:
            order.require_signature = True

    # --- Correo y PDF siempre en español ---

    def _flujo_idioma(self):
        """Idioma español instalado (de preferencia México) para el correo y el PDF."""
        self.ensure_one()
        instalados = [codigo for codigo, _nombre in self.env["res.lang"].get_installed()]
        for codigo in ("es_MX", "es_419"):
            if codigo in instalados:
                return codigo
        espanol = [c for c in instalados if c.startswith("es")]
        return espanol[0] if espanol else (self.partner_id.lang or "en_US")

    def _find_mail_template(self):
        self.ensure_one()
        if not self.env.context.get("proforma") and self.state in ("draft", "sent"):
            plantilla = self.env.ref("proyecto_flujo.mail_template_cotizacion", raise_if_not_found=False)
            if plantilla:
                return plantilla
        return super()._find_mail_template()

    def _flujo_marcar_vista(self):
        """El cliente abrió la cotización desde su enlace."""
        ahora = fields.Datetime.now()
        for order in self.sudo():
            valores = {"x_visto_ultima": ahora}
            if not order.x_visto_cliente:
                valores["x_visto_cliente"] = ahora
            order.write(valores)

    @api.onchange("partner_id")
    def _onchange_partner_limpia_principal(self):
        if self.x_proyecto_principal_id and self.x_proyecto_principal_id.x_empresa_id != self.x_empresa_id:
            self.x_proyecto_principal_id = False

    # --- Aviso a Administración cuando el cliente acepta ---

    def _action_confirm(self):
        res = super()._action_confirm()
        self._flujo_crear_proyectos()
        self._avisar_administracion()
        return res

    # --- El proyecto se crea siempre al aceptar, venda lo que venda ---

    def _flujo_valores_proyecto(self):
        """Datos del pedido que pasan al proyecto."""
        self.ensure_one()
        sucursal = self.partner_shipping_id
        return {
            "name": self._flujo_nombre_proyecto(),
            "x_tipo_servicio": self.x_tipo_servicio,
            "x_condicion_pago": self.x_condicion_pago,
            "x_proyecto_principal_id": self.x_proyecto_principal_id.id,
            "x_sucursal_id": sucursal.id if sucursal and sucursal != self.partner_id else False,
        }

    def _flujo_nombre_proyecto(self):
        self.ensure_one()
        if self.x_nombre_proyecto and self.x_nombre_proyecto.strip():
            return self.x_nombre_proyecto.strip()
        partes = [self.name, self.partner_id.commercial_partner_id.name]
        sucursal = self.partner_shipping_id
        if sucursal and sucursal != self.partner_id and sucursal.name:
            partes.append(sucursal.name)
        partes.append(dict(TIPOS_SERVICIO)[self.x_tipo_servicio])
        return " - ".join(p for p in partes if p)

    def _flujo_crear_proyectos(self):
        plantilla = self.env.ref("proyecto_flujo.project_plantilla_servicio", raise_if_not_found=False)
        for order in self:
            if order.sudo().project_ids:
                continue  # Odoo ya lo creó (producto configurado con proyecto)
            order = order.sudo()
            cuenta = order.env["account.analytic.account"].create(order._prepare_analytic_account_data())
            valores = {
                "name": order._flujo_nombre_proyecto(),
                "partner_id": order.partner_id.id,
                "company_id": order.company_id.id,
                "account_id": cuenta.id,
                "allow_billable": True,
                "user_id": False,
                **order._flujo_valores_proyecto(),
            }
            if plantilla:
                proyecto = plantilla.sudo().action_create_from_template(valores)
                proyecto.tasks.write({"partner_id": order.partner_id.id})
            else:
                proyecto = order.env["project.project"].create(valores)
            proyecto.reinvoiced_sale_order_id = order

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

    def _notify_get_recipients_groups(self, message, model_description):
        """El botón del correo que lleva al cliente a ver y firmar, en español."""
        groups = super()._notify_get_recipients_groups(message, model_description)
        if not self or self.env.context.get("proforma") or self.state not in ("draft", "sent"):
            return groups
        for group in groups:
            if group[0] == "portal_customer":
                group[2].setdefault("button_access", {})["title"] = (
                    "Ver y firmar cotización" if self.require_signature else "Ver cotización"
                )
        return groups
