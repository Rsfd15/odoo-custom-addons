"""Ligas entre Gestión de servicio y Ventas.

Inspección → Solicitud de cotización → Cotización (Ventas) → Proyecto.
El técnico no necesita permisos de Ventas: todo lo que ve de la cotización
se calcula aquí con sudo y como texto.
"""
from markupsafe import Markup

from odoo import fields, models
from odoo.exceptions import UserError

from .selecciones import REVISION


def _usuarios_administracion(env):
    grupo = env.ref("proyecto_flujo.group_flujo_administracion", raise_if_not_found=False)
    if not grupo:
        return env["res.users"]
    return grupo.sudo().all_user_ids.filtered(lambda u: u.active and not u.share)


class ServicioInspeccion(models.Model):
    _inherit = "servicio.inspeccion"

    x_solicitud_ids = fields.One2many("servicio.cotizacion", "x_inspeccion_id", string="Solicitudes de cotización")
    x_solicitud_count = fields.Integer(compute="_compute_x_ligas", string="Solicitudes")
    x_venta_count = fields.Integer(compute="_compute_x_ligas", string="Cotizaciones")

    def _compute_x_ligas(self):
        for rec in self:
            rec.x_solicitud_count = len(rec.x_solicitud_ids)
            rec.x_venta_count = self.env["sale.order"].sudo().search_count([("x_inspeccion_id", "=", rec.id)]) if rec.id else 0

    def action_crear_solicitud(self):
        """El técnico genera la solicitud de cotización desde su inspección."""
        self.ensure_one()
        solicitud = self.env["servicio.cotizacion"].create({
            "x_inspeccion_id": self.id,
            "customer_id": self.customer_id.id,
            "location": self.location,
            "customer_contact": self.customer_representative,
            "reference_type": "preventive",
            "technician_id": self.env.user.id,
        })
        return {
            "type": "ir.actions.act_window",
            "res_model": "servicio.cotizacion",
            "res_id": solicitud.id,
            "view_mode": "form",
            "views": [(False, "form")],
        }

    def action_ver_solicitudes(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Solicitudes de cotización",
            "res_model": "servicio.cotizacion",
            "view_mode": "list,form",
            "domain": [("x_inspeccion_id", "=", self.id)],
            "context": {"default_x_inspeccion_id": self.id, "default_customer_id": self.customer_id.id},
        }

    def action_ver_ventas(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Cotizaciones",
            "res_model": "sale.order",
            "view_mode": "list,form",
            "domain": [("x_inspeccion_id", "=", self.id)],
        }


class ServicioCotizacion(models.Model):
    _inherit = "servicio.cotizacion"

    x_inspeccion_id = fields.Many2one(
        "servicio.inspeccion",
        string="Inspección de origen",
        tracking=True,
        index="btree_not_null",
        domain="[('customer_id', '=', customer_id)]",
        help="La inspección en la que se encontraron las fallas de esta solicitud.",
    )
    x_comentario_tecnico = fields.Text(
        string="¿Qué hay que corregir?",
        help="Escribe aquí lo que Administración debe corregir y da clic en \"Hay que corregir\".",
    )
    # Lo que el técnico ve de la cotización (sin permisos de Ventas)
    x_venta_nombre = fields.Char(compute="_compute_x_venta", string="Cotización")
    x_venta_revision = fields.Selection(REVISION, compute="_compute_x_venta", string="Etapa de la cotización")
    x_venta_estado = fields.Char(compute="_compute_x_venta", string="Estado de la cotización")
    x_venta_resumen = fields.Html(compute="_compute_x_venta", string="Cotización de Administración", sanitize=False)
    x_venta_count = fields.Integer(compute="_compute_x_venta", string="Cotizaciones")

    def _x_ventas(self):
        self.ensure_one()
        if not self.id:
            return self.env["sale.order"].sudo()
        return self.env["sale.order"].sudo().search(
            [("x_solicitud_id", "=", self.id), ("state", "!=", "cancel")], order="id desc"
        )

    def _compute_x_venta(self):
        for rec in self:
            ventas = rec._x_ventas()
            venta = ventas[:1]
            rec.x_venta_count = len(ventas)
            rec.x_venta_nombre = venta.name or False
            rec.x_venta_revision = venta.x_revision if venta else False
            rec.x_venta_estado = (
                dict(venta._fields["state"]._description_selection(venta.env)).get(venta.state) if venta else False
            )
            rec.x_venta_resumen = venta._flujo_resumen_html() if venta else False

    # --- Técnico: enviar la solicitud a Administración ---

    def action_enviar_administracion(self):
        self.ensure_one()
        if self._x_ventas():
            raise UserError("Esta solicitud ya se envió a Administración (%s)." % self._x_ventas()[:1].name)
        if not self.diagnostic_ids and not self.material_ids:
            raise UserError("Agrega al menos un diagnóstico o un material antes de enviarla.")
        producto = self.env.ref("proyecto_flujo.producto_material_por_definir").sudo().product_variant_id
        lineas = []
        if self.diagnostic_ids:
            lineas.append((0, 0, {"display_type": "line_section", "name": "Trabajos a realizar"}))
            for diag in self.diagnostic_ids:
                texto = diag.fault_description or ""
                if diag.fault_note:
                    texto += "\nNota: %s" % diag.fault_note
                lineas.append((0, 0, {"display_type": "line_note", "name": texto}))
        if self.material_ids:
            lineas.append((0, 0, {"display_type": "line_section", "name": "Material"}))
            for mat in self.material_ids:
                partes = [mat.description, mat.brand, mat.product_model]
                nombre = " - ".join(p for p in partes if p)
                if mat.serial_number:
                    nombre += " (serie %s)" % mat.serial_number
                lineas.append((0, 0, {
                    "product_id": producto.id,
                    "name": nombre,
                    "product_uom_qty": mat.quantity or 1.0,
                    "price_unit": 0.0,
                }))
        venta = self.env["sale.order"].sudo().create({
            "partner_id": self.customer_id.id,
            "user_id": False,
            "x_solicitud_id": self.id,
            "x_tipo_servicio": "correctivo",
            "x_requiere_tecnico": True,
            "x_revision": "admin",
            "order_line": lineas,
        })
        venta.message_post(body=Markup("Cotización creada desde la solicitud <b>%s</b> del técnico %s.") % (
            self.name, self.technician_id.name or ""))
        tipo = self.env.ref("proyecto_flujo.mail_act_revisar_cotizacion")
        for usuario in _usuarios_administracion(self.env):
            venta.activity_schedule(
                activity_type_id=tipo.id,
                summary="Revisar cotización del técnico",
                note=Markup("%s envió la solicitud %s. Revisa, corrige y pon precios.") % (
                    self.technician_id.name or "", self.name),
                user_id=usuario.id,
            )
        self.message_post(body=Markup("Enviada a Administración: se creó la cotización <b>%s</b>.") % venta.name)
        return True

    # --- Técnico: responder a la revisión de Administración ---

    def _x_venta_para_tecnico(self):
        self.ensure_one()
        venta = self._x_ventas()[:1]
        if not venta or venta.x_revision != "tecnico":
            raise UserError("No hay ninguna cotización esperando tu confirmación.")
        es_admin = self.env.user in _usuarios_administracion(self.env) or self.env.user._is_admin()
        if self.env.user != self.technician_id and not es_admin:
            raise UserError("Solo %s puede confirmar esta cotización." % self.technician_id.name)
        return venta

    def action_tecnico_confirma(self):
        venta = self._x_venta_para_tecnico()
        venta.x_revision = "lista"
        self.sudo().activity_feedback(["proyecto_flujo.mail_act_confirmar_tecnico"])
        self.x_comentario_tecnico = False
        venta.message_post(body=Markup("✅ %s confirmó que la cotización está bien.") % self.env.user.name)
        tipo = self.env.ref("proyecto_flujo.mail_act_revisar_cotizacion")
        for usuario in _usuarios_administracion(self.env):
            venta.activity_schedule(
                activity_type_id=tipo.id,
                summary="El técnico confirmó: enviar al cliente",
                user_id=usuario.id,
            )
        return True

    def action_tecnico_corregir(self):
        venta = self._x_venta_para_tecnico()
        comentario = (self.x_comentario_tecnico or "").strip()
        if not comentario:
            raise UserError("Escribe en \"¿Qué hay que corregir?\" lo que falta o está mal.")
        venta.x_revision = "admin"
        self.sudo().activity_feedback(["proyecto_flujo.mail_act_confirmar_tecnico"])
        venta.message_post(body=Markup("✏️ %s pide corregir:<br/>%s") % (self.env.user.name, comentario))
        tipo = self.env.ref("proyecto_flujo.mail_act_revisar_cotizacion")
        for usuario in _usuarios_administracion(self.env):
            venta.activity_schedule(
                activity_type_id=tipo.id,
                summary="El técnico pide corregir",
                note=comentario,
                user_id=usuario.id,
            )
        return True

    def action_ver_ventas(self):
        self.ensure_one()
        return {
            "type": "ir.actions.act_window",
            "name": "Cotizaciones",
            "res_model": "sale.order",
            "view_mode": "list,form",
            "domain": [("x_solicitud_id", "=", self.id)],
        }
