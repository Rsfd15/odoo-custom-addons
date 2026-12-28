import logging

from markupsafe import Markup

from odoo import api, fields, models
from odoo.exceptions import UserError, ValidationError

from .selecciones import CONDICIONES_PAGO, ETAPAS_COMPRA, NOMBRE_POR_ROL, ROLES_TAREA, TIPOS_SERVICIO

_logger = logging.getLogger(__name__)


def _usuarios_grupo(env, xmlid):
    grupo = env.ref(xmlid, raise_if_not_found=False)
    if not grupo:
        return env["res.users"]
    return grupo.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)


class ProjectTask(models.Model):
    _inherit = "project.task"

    x_rol = fields.Selection(ROLES_TAREA, string="Papel en el flujo", index="btree_not_null")


class ProjectProject(models.Model):
    _inherit = "project.project"

    x_tipo_servicio = fields.Selection(TIPOS_SERVICIO, string="Tipo de servicio", tracking=True)
    x_condicion_pago = fields.Selection(CONDICIONES_PAGO, string="Condición de pago")
    x_empresa_id = fields.Many2one(
        "res.partner",
        string="Empresa",
        related="partner_id.commercial_partner_id",
        store=True,
        index="btree_not_null",
    )
    x_sucursal_id = fields.Many2one(
        "res.partner",
        string="Sucursal",
        tracking=True,
        domain="[('commercial_partner_id', '=', x_empresa_id)]",
    )
    x_proyecto_principal_id = fields.Many2one(
        "project.project",
        string="Proyecto principal",
        index="btree_not_null",
        ondelete="restrict",
        tracking=True,
        domain="[('is_template', '=', False), ('x_proyecto_principal_id', '=', False),"
        " ('x_empresa_id', '=', x_empresa_id), ('id', '!=', id)]",
    )
    x_solicitud_id = fields.Many2one("servicio.cotizacion", string="Solicitud de cotización", index="btree_not_null")
    x_inspeccion_id = fields.Many2one("servicio.inspeccion", string="Mantto prev", index="btree_not_null")
    # --- Fase 2: pago → compra → material listo ---
    x_etapa_compra = fields.Selection(
        ETAPAS_COMPRA,
        string="Etapa de la compra",
        copy=False,
        tracking=True,
        index="btree_not_null",
    )
    x_moneda_id = fields.Many2one(related="company_id.currency_id", string="Moneda")
    x_anticipo_requerido = fields.Monetary(
        compute="_compute_x_pagos", string="Anticipo requerido", currency_field="x_moneda_id")
    x_pagado = fields.Monetary(compute="_compute_x_pagos", string="Pagado", currency_field="x_moneda_id")
    x_total_venta = fields.Monetary(compute="_compute_x_pagos", string="Total vendido", currency_field="x_moneda_id")
    x_subproyecto_ids = fields.One2many("project.project", "x_proyecto_principal_id", string="Subproyectos")
    x_subproyecto_count = fields.Integer(compute="_compute_x_subproyecto_count", string="N.º de subproyectos")
    x_es_principal = fields.Boolean(
        compute="_compute_x_es_principal",
        store=True,
        string="Es proyecto principal",
    )

    @api.depends("x_subproyecto_ids")
    def _compute_x_subproyecto_count(self):
        datos = self.env["project.project"].with_context(active_test=False)._read_group(
            [("x_proyecto_principal_id", "in", self.ids)],
            ["x_proyecto_principal_id"],
            ["__count"],
        )
        conteo = {principal.id: n for principal, n in datos}
        for project in self:
            project.x_subproyecto_count = conteo.get(project.id, 0)

    @api.depends("x_proyecto_principal_id")
    def _compute_x_es_principal(self):
        for project in self:
            project.x_es_principal = not project.x_proyecto_principal_id

    @api.constrains("x_proyecto_principal_id", "partner_id")
    def _check_x_proyecto_principal(self):
        for project in self:
            principal = project.x_proyecto_principal_id
            if not principal:
                continue
            if principal == project:
                raise ValidationError("Un proyecto no puede ser su propio proyecto principal.")
            if principal.x_proyecto_principal_id:
                raise ValidationError(
                    "«%s» ya es un subproyecto: elige su proyecto principal." % principal.display_name
                )
            if project.x_subproyecto_ids:
                raise ValidationError(
                    "«%s» tiene subproyectos, así que no puede ser subproyecto de otro." % project.display_name
                )
            if principal.x_empresa_id and project.x_empresa_id and principal.x_empresa_id != project.x_empresa_id:
                raise ValidationError("El subproyecto debe ser de la misma empresa que su proyecto principal.")

    def action_ver_subproyectos(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Subproyectos de %s" % self.display_name,
            "res_model": "project.project",
            "view_mode": "list,kanban,form",
            "domain": [("x_proyecto_principal_id", "=", self.id)],
            "context": {
                "default_x_proyecto_principal_id": self.id,
                "default_partner_id": self.partner_id.id,
            },
        }


    # =================== Fase 2: pago → compra → material listo ===================

    def _flujo_pedido(self):
        self.ensure_one()
        return self.sudo().reinvoiced_sale_order_id

    @staticmethod
    def _flujo_pagado_de(pedido):
        """Lo cobrado: pagos en línea del portal o facturas pagadas (lo mayor,
        para no contar dos veces el mismo dinero)."""
        if not pedido:
            return 0.0
        en_linea = pedido.amount_paid
        facturas = 0.0
        for factura in pedido.invoice_ids.filtered(lambda m: m.state == "posted"):
            cobrado = factura.amount_total - factura.amount_residual
            facturas += -cobrado if factura.move_type == "out_refund" else cobrado
        return max(en_linea, facturas)

    @staticmethod
    def _flujo_anticipo_de(pedido):
        if not pedido or not pedido.prepayment_percent:
            return 0.0
        return pedido._get_prepayment_required_amount()

    def _compute_x_pagos(self):
        for project in self:
            pedido = project._flujo_pedido() if project.id else False
            project.x_anticipo_requerido = self._flujo_anticipo_de(pedido)
            project.x_pagado = self._flujo_pagado_de(pedido)
            project.x_total_venta = pedido.amount_total if pedido else 0.0

    def _flujo_anticipo_cubierto(self):
        self.ensure_one()
        pedido = self._flujo_pedido()
        requerido = self._flujo_anticipo_de(pedido)
        if not requerido:
            return True
        moneda = pedido.currency_id
        return moneda.compare_amounts(self._flujo_pagado_de(pedido), requerido) >= 0

    def _flujo_tarea(self, rol):
        self.ensure_one()
        tareas = self.sudo().with_context(active_test=False).task_ids
        tarea = tareas.filtered(lambda t: t.x_rol == rol)[:1] or tareas.filtered(
            lambda t: t.name == NOMBRE_POR_ROL[rol])[:1]
        # Sin active_test=False, para no tomar avisos ya terminados
        return tarea.with_context(active_test=True)

    def _flujo_iniciar_compra(self):
        """Se llama cuando el cliente acepta y se crea el proyecto."""
        for project in self.sudo():
            if project.x_etapa_compra or project.is_template:
                continue
            if project._flujo_anticipo_cubierto():
                pedido = project._flujo_pedido()
                motivo = "sin anticipo" if not project._flujo_anticipo_de(pedido) else "anticipo pagado"
                project._flujo_liberar_compra(motivo)
            else:
                project.x_etapa_compra = "espera_pago"
                project.message_post(body="Esperando el anticipo para liberar la compra de material.")

    def _flujo_liberar_compra(self, motivo):
        tipo = self.env.ref("mail.mail_activity_data_todo")
        logistica = _usuarios_grupo(self.env, "proyecto_flujo.group_flujo_logistica")
        for project in self.sudo():
            project.x_etapa_compra = "por_comprar"
            tarea = project._flujo_tarea("compra") or project
            for usuario in logistica:
                tarea.activity_schedule(
                    activity_type_id=tipo.id,
                    summary="Comprar material (%s)" % motivo,
                    note=Markup("Ya se puede comprar el material del proyecto <b>%s</b>. "
                                "Sube la foto del ticket en la tarea y, cuando el técnico tenga el material, "
                                "da clic en <b>Material listo</b> en el proyecto.") % project.name,
                    user_id=usuario.id,
                )
            project.message_post(body=Markup("🛒 Compra liberada: %s. Se avisó a Logística.") % motivo)

    def action_liberar_compra(self):
        """Administración libera la compra a mano (por ejemplo, pago en efectivo)."""
        for project in self:
            if project.x_etapa_compra != "espera_pago":
                raise UserError("El proyecto %s no está esperando el anticipo." % project.name)
        self._flujo_liberar_compra("liberada por %s" % self.env.user.name)
        return True

    @api.model
    def _cron_flujo_revisar_anticipos(self):
        for project in self.sudo().search([("x_etapa_compra", "=", "espera_pago")]):
            try:
                with self.env.cr.savepoint():
                    if project._flujo_anticipo_cubierto():
                        project._flujo_liberar_compra("anticipo pagado")
            except Exception:  # noqa: BLE001 - un proyecto con problemas no detiene a los demás
                _logger.exception("proyecto_flujo: no se pudo revisar el anticipo de %s", project.display_name)

    def action_material_listo(self):
        """Logística ya compró y el técnico tiene el material: se le avisa."""
        tipo = self.env.ref("mail.mail_activity_data_todo")
        for project in self.sudo():
            if project.x_etapa_compra != "por_comprar":
                raise UserError("El proyecto %s no está en \"Por comprar\"." % project.name)
            servicio = project._flujo_tarea("servicio")
            if not servicio:
                raise UserError("El proyecto %s no tiene la tarea \"Servicio\"." % project.name)
            if not servicio.user_ids and project.x_solicitud_id.technician_id:
                servicio.user_ids = project.x_solicitud_id.technician_id
            if not servicio.user_ids:
                raise UserError(
                    "Asigna el técnico en la tarea \"Servicio\" del proyecto %s antes de marcar el material listo."
                    % project.name
                )
            compra = project._flujo_tarea("compra")
            if compra:
                compra.activity_ids.filtered(
                    lambda a: a.activity_type_id == tipo and (a.summary or "").startswith("Comprar material")
                ).action_feedback(feedback="Material listo")
                compra.state = "1_done"
            project.x_etapa_compra = "material_listo"
            que = "la entrega" if project.x_tipo_servicio == "entrega" else "el servicio"
            documento = "Entrega de equipo" if project.x_tipo_servicio == "entrega" else "Mantto correctivo"
            for tecnico in servicio.user_ids:
                servicio.activity_schedule(
                    activity_type_id=tipo.id,
                    summary="Material listo: hacer %s" % que,
                    note=Markup("El material del proyecto <b>%s</b> ya está listo. "
                                "Cuando termines, haz el reporte en Gestión de servicio (%s).") % (
                        project.name, documento),
                    user_id=tecnico.id,
                )
            project.message_post(body=Markup("📦 Material listo. Se avisó a %s.") % ", ".join(servicio.user_ids.mapped("name")))
        return True
