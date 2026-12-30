from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError
from odoo.tools.misc import format_amount

from .selecciones import (
    CONDICIONES_PAGO,
    PREPAGO_POR_CONDICION,
    REVISION,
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
    x_anticipo_pct = fields.Float(
        string="% de anticipo",
        compute="_compute_x_anticipo_pct",
        store=True,
        help="Lo pone la forma de pago: 50% en 50/50, 100% en contado y 0% en las demás.",
    )
    x_anticipo_monto = fields.Monetary(string="Anticipo", compute="_compute_x_anticipo_monto")
    x_espera_anticipo = fields.Boolean(compute="_compute_x_espera_anticipo", string="Esperando anticipo")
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
    # --- Ligas con Gestión de servicio ---
    x_solicitud_id = fields.Many2one(
        "servicio.cotizacion",
        string="Solicitud de cotización",
        tracking=True,
        copy=False,
        index="btree_not_null",
        domain="[('customer_id', 'child_of', x_empresa_id)]",
        help="La solicitud del técnico de la que sale esta cotización.",
    )
    x_inspeccion_id = fields.Many2one(
        "servicio.inspeccion",
        string="Mantto prev",
        compute="_compute_x_inspeccion_id",
        store=True,
        readonly=False,
        tracking=True,
        copy=False,
        index="btree_not_null",
        domain="[('customer_id', 'child_of', x_empresa_id)]",
        help="El mantto prev en el que se encontraron las fallas.",
    )
    x_tecnico_id = fields.Many2one(related="x_solicitud_id.technician_id", string="Técnico")
    x_comentario_tecnico = fields.Text(related="x_solicitud_id.x_comentario_tecnico", string="Comentario del técnico")
    x_requiere_tecnico = fields.Boolean(
        string="La elaboró un técnico",
        readonly=True,
        copy=False,
        help="Si la cotización salió de una solicitud enviada por un técnico, "
        "él confirma que está bien antes de mandarla al cliente.",
    )
    x_revision = fields.Selection(
        REVISION,
        string="Revisión",
        default="lista",
        required=True,
        copy=False,
        tracking=True,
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
        """El anticipo no se cobra en el portal: el cliente solo firma y la
        cotización se confirma. Administración confirma el anticipo a mano."""
        super()._compute_prepayment_percent()
        for order in self:
            order.prepayment_percent = 0.0

    @api.depends("x_condicion_pago")
    def _compute_x_anticipo_pct(self):
        for order in self:
            order.x_anticipo_pct = PREPAGO_POR_CONDICION.get(order.x_condicion_pago, 0.0)

    @api.depends("x_anticipo_pct", "amount_total")
    def _compute_x_anticipo_monto(self):
        for order in self:
            order.x_anticipo_monto = order.currency_id.round(order.amount_total * order.x_anticipo_pct) \
                if order.currency_id else order.amount_total * order.x_anticipo_pct

    def _compute_x_espera_anticipo(self):
        Proyecto = self.env["project.project"].sudo()
        for order in self:
            order.x_espera_anticipo = bool(order.id) and bool(Proyecto.search_count([
                ("reinvoiced_sale_order_id", "=", order.id), ("x_etapa_compra", "=", "espera_pago"),
            ]))

    def action_anticipo_recibido(self):
        """Mismo botón que en el proyecto, para hacerlo desde la cotización."""
        proyectos = self.env["project.project"].search([
            ("reinvoiced_sale_order_id", "in", self.ids), ("x_etapa_compra", "=", "espera_pago"),
        ])
        if not proyectos:
            raise UserError("Esta cotización no tiene proyectos esperando el anticipo.")
        return proyectos.action_anticipo_recibido()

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

    @api.depends("x_solicitud_id")
    def _compute_x_inspeccion_id(self):
        for order in self:
            if order.x_solicitud_id.x_inspeccion_id:
                order.x_inspeccion_id = order.x_solicitud_id.x_inspeccion_id

    # --- Ida y vuelta con el técnico ---

    def action_enviar_tecnico(self):
        """Administración ya revisó y puso precios: el técnico confirma."""
        tipo = self.env.ref("proyecto_flujo.mail_act_confirmar_tecnico")
        for order in self:
            if not (order.x_requiere_tecnico and order.x_revision == "admin" and order.x_solicitud_id):
                raise UserError("Esta cotización no está esperando la revisión de Administración.")
            order.x_revision = "tecnico"
            order.activity_feedback(["proyecto_flujo.mail_act_revisar_cotizacion"])
            solicitud = order.x_solicitud_id.sudo()
            solicitud.activity_schedule(
                activity_type_id=tipo.id,
                summary="Confirmar cotización %s" % order.name,
                note=Markup("Administración revisó la cotización %s (total %s). "
                            "Revisa que esté bien y da clic en \"Todo bien\" o \"Hay que corregir\".") % (
                    order.name, format_amount(order.env, order.amount_total, order.currency_id)),
                user_id=solicitud.technician_id.id,
            )
            solicitud.message_post(body=Markup("Administración te envió la cotización <b>%s</b> para que la confirmes.") % order.name)
        return True

    def _flujo_puede_enviarse(self):
        self.ensure_one()
        return not self.x_requiere_tecnico or self.x_revision == "lista"

    def action_quotation_send(self):
        for order in self:
            if order.state in ("draft", "sent") and not order._flujo_puede_enviarse():
                raise UserError(
                    "La cotización %s la elaboró un técnico: primero envíasela para que confirme "
                    "y espera su respuesta." % order.name
                )
        return super().action_quotation_send()

    def action_quotation_sent(self):
        res = super().action_quotation_sent()
        self.activity_feedback(["proyecto_flujo.mail_act_revisar_cotizacion"])
        return res

    def _flujo_resumen_html(self):
        """La cotización en una tabla sencilla, para que el técnico la vea."""
        self.ensure_one()
        filas = []
        for line in self.order_line.filtered(lambda l: not l.is_downpayment):
            texto = line.label or line.name or ""
            if line.display_type in ("line_section", "line_subsection"):
                filas.append(Markup('<tr><td colspan="4" style="background:#fbe5d6;font-weight:bold;padding:4px">%s</td></tr>') % texto)
            elif line.display_type == "line_note":
                filas.append(Markup('<tr><td colspan="4" style="font-style:italic;padding:4px;white-space:pre-wrap">%s</td></tr>') % texto)
            else:
                filas.append(Markup(
                    '<tr><td style="padding:4px;white-space:pre-wrap">%s</td><td style="text-align:right;padding:4px">%s</td>'
                    '<td style="text-align:right;padding:4px">%s</td><td style="text-align:right;padding:4px">%s</td></tr>'
                ) % (
                    texto,
                    "%g" % line.product_uom_qty,
                    format_amount(self.env, line.price_unit, self.currency_id),
                    format_amount(self.env, line.price_subtotal, self.currency_id),
                ))
        encabezado = Markup(
            '<table style="width:100%;border-collapse:collapse" border="1">'
            '<tr style="background:#e36c0a;color:#fff"><th style="padding:4px">Descripción</th>'
            '<th style="padding:4px;text-align:right">Cantidad</th><th style="padding:4px;text-align:right">Precio</th>'
            '<th style="padding:4px;text-align:right">Importe</th></tr>'
        )
        total = Markup('<tr><td colspan="3" style="text-align:right;padding:4px"><b>Total</b></td>'
                       '<td style="text-align:right;padding:4px"><b>%s</b></td></tr></table>') % format_amount(
            self.env, self.amount_total, self.currency_id)
        return encabezado + Markup("").join(filas) + total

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
        self._flujo_preparar_proyectos()
        self._avisar_administracion()
        return res

    def _flujo_preparar_proyectos(self):
        """Asigna el técnico de la solicitud a la tarea Servicio y arranca la compra."""
        Proyecto = self.env["project.project"].sudo()
        for order in self.sudo():
            proyectos = order.project_ids | Proyecto.search([("reinvoiced_sale_order_id", "=", order.id)])
            for proyecto in proyectos:
                tecnico = order.x_solicitud_id.technician_id
                servicio = proyecto._flujo_tarea("servicio")
                if tecnico and servicio and not servicio.user_ids:
                    servicio.user_ids = tecnico
                proyecto._flujo_iniciar_compra()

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
            "x_solicitud_id": self.x_solicitud_id.id,
            "x_inspeccion_id": self.x_inspeccion_id.id,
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
        # project_ids se calcula y pudo quedar guardado vacío antes de crear el proyecto
        self.invalidate_recordset(["project_ids", "project_count"])

    def _avisar_administracion(self):
        grupo = self.env.ref("proyecto_flujo.group_flujo_administracion", raise_if_not_found=False)
        if not grupo:
            return
        usuarios = grupo.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)
        tipo = self.env.ref("proyecto_flujo.mail_act_cliente_acepto")
        for order in self:
            if order.x_anticipo_pct > 0:
                resumen = "Cliente aceptó: confirmar anticipo"
                nota = Markup("%s aceptó la cotización. Anticipo del %s%%: %s. "
                              "Cuando les avisen que ya llegó, da clic en <b>Anticipo recibido</b>.") % (
                    order.partner_id.display_name,
                    round(order.x_anticipo_pct * 100),
                    format_amount(order.env, order.x_anticipo_monto, order.currency_id),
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
