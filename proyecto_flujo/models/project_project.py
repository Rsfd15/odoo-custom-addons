from odoo import api, fields, models
from odoo.exceptions import ValidationError

from .selecciones import CONDICIONES_PAGO, TIPOS_SERVICIO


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
