from odoo.exceptions import AccessError, UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestFase1(TransactionCase):
    """Inspección → Solicitud → Cotización → revisión con el técnico → cliente → proyecto."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cliente = cls.env["res.partner"].create({
            "name": "Planta Norte (prueba)", "email": "planta@example.com",
        })
        # Técnico: solo usuario interno, sin permisos de Ventas
        cls.tecnico = cls.env["res.users"].create({
            "name": "Técnico Juan", "login": "tecnico_juan_test", "email": "juan@example.com",
            "group_ids": [(6, 0, [cls.env.ref("base.group_user").id])],
        })
        cls.admin = cls.env["res.users"].create({
            "name": "Admin flujo", "login": "admin_flujo_fase1",
            "group_ids": [(6, 0, [cls.env.ref("proyecto_flujo.group_flujo_administracion").id])],
        })
        cls.producto = cls.env["product.product"].create({
            "name": "Detector de humo", "type": "consu", "list_price": 900,
        })

    def _inspeccion(self):
        return self.env["servicio.inspeccion"].with_user(self.tecnico).create({
            "report_type": "Preventivo",
            "customer_id": self.cliente.id,
            "location": "Toluca",
            "technician_id": self.tecnico.id,
            "state": "done",
        })

    def _solicitud_con_material(self, inspeccion):
        accion = inspeccion.action_crear_solicitud()
        solicitud = self.env["servicio.cotizacion"].with_user(self.tecnico).browse(accion["res_id"])
        solicitud.write({
            "diagnostic_ids": [(0, 0, {"fault_description": "Detector dañado en pasillo 3"})],
            "material_ids": [(0, 0, {"description": "Detector de humo", "brand": "System Sensor",
                                     "product_model": "2151", "quantity": 2})],
        })
        return solicitud

    def _venta(self, solicitud):
        return self.env["sale.order"].search([("x_solicitud_id", "=", solicitud.id)])

    def test_recorrido_completo(self):
        inspeccion = self._inspeccion()
        solicitud = self._solicitud_con_material(inspeccion)
        # La solicitud queda ligada a su inspección
        self.assertEqual(solicitud.x_inspeccion_id, inspeccion)
        self.assertEqual(solicitud.customer_id, self.cliente)
        self.assertEqual(inspeccion.x_solicitud_count, 1)

        # 1. El técnico la envía a Administración: se crea la cotización ligada
        solicitud.action_enviar_administracion()
        venta = self._venta(solicitud)
        self.assertEqual(len(venta), 1)
        self.assertEqual(venta.x_inspeccion_id, inspeccion)
        self.assertTrue(venta.x_requiere_tecnico)
        self.assertEqual(venta.x_revision, "admin")
        self.assertEqual(venta.x_tecnico_id, self.tecnico)
        self.assertIn("Detector de humo - System Sensor - 2151", venta.order_line.mapped("name"))
        self.assertTrue(any(l.display_type == "line_note" and "pasillo 3" in l.name for l in venta.order_line))
        self.assertTrue(venta.activity_ids.filtered(lambda a: a.user_id == self.admin))
        inspeccion.invalidate_recordset()
        self.assertEqual(inspeccion.x_venta_count, 1)
        # No se puede enviar dos veces
        with self.assertRaises(UserError):
            solicitud.action_enviar_administracion()

        # 2. Administración corrige: aún no se puede mandar al cliente
        linea = venta.order_line.filtered(lambda l: not l.display_type)
        linea.write({"product_id": self.producto.id, "price_unit": 950})
        with self.assertRaises(UserError):
            venta.action_quotation_send()

        # 3. Se la regresa al técnico
        venta.with_user(self.admin).action_enviar_tecnico()
        self.assertEqual(venta.x_revision, "tecnico")
        actividad = solicitud.activity_ids.filtered(lambda a: a.user_id == self.tecnico)
        self.assertTrue(actividad)
        with self.assertRaises(UserError):
            venta.action_quotation_send()

        # 4. El técnico la ve (sin permisos de Ventas) y pide corregir
        solicitud.invalidate_recordset()
        self.assertEqual(solicitud.x_venta_revision, "tecnico")
        self.assertIn("Total", solicitud.x_venta_resumen)
        self.assertIn("950", solicitud.x_venta_resumen)
        with self.assertRaises(UserError):
            solicitud.action_tecnico_corregir()  # sin comentario
        solicitud.x_comentario_tecnico = "Faltan 2 bases para detector"
        solicitud.action_tecnico_corregir()
        self.assertEqual(venta.x_revision, "admin")
        self.assertEqual(venta.x_comentario_tecnico, "Faltan 2 bases para detector")
        self.assertFalse(solicitud.activity_ids.filtered(lambda a: a.user_id == self.tecnico))

        # 5. Administración corrige otra vez y se la regresa; el técnico confirma
        venta.with_user(self.admin).action_enviar_tecnico()
        solicitud.invalidate_recordset()
        solicitud.action_tecnico_confirma()
        self.assertEqual(venta.x_revision, "lista")
        self.assertFalse(solicitud.x_comentario_tecnico)

        # 6. Ya se puede enviar al cliente
        accion = venta.with_context(discard_logo_check=True).action_quotation_send()
        self.assertEqual(accion["res_model"], "mail.compose.message")

        # 7. El cliente acepta: el proyecto queda ligado a todo
        venta.action_confirm()
        proyecto = venta.project_ids
        self.assertEqual(proyecto.x_solicitud_id, solicitud)
        self.assertEqual(proyecto.x_inspeccion_id, inspeccion)

    def test_otro_tecnico_no_puede_confirmar(self):
        solicitud = self._solicitud_con_material(self._inspeccion())
        solicitud.action_enviar_administracion()
        self._venta(solicitud).action_enviar_tecnico()
        otro = self.env["res.users"].create({
            "name": "Otro", "login": "otro_tecnico_test",
            "group_ids": [(6, 0, [self.env.ref("base.group_user").id])],
        })
        with self.assertRaises((UserError, AccessError)):
            solicitud.with_user(otro).action_tecnico_confirma()

    def test_cotizacion_sin_tecnico_se_envia_directo(self):
        venta = self.env["sale.order"].create({
            "partner_id": self.cliente.id,
            "order_line": [(0, 0, {"product_id": self.producto.id})],
        })
        self.assertFalse(venta.x_requiere_tecnico)
        self.assertEqual(venta.x_revision, "lista")
        accion = venta.with_context(discard_logo_check=True).action_quotation_send()
        self.assertEqual(accion["res_model"], "mail.compose.message")

    def test_elegir_solicitud_llena_la_inspeccion(self):
        inspeccion = self._inspeccion()
        solicitud = self._solicitud_con_material(inspeccion)
        venta = self.env["sale.order"].create({
            "partner_id": self.cliente.id,
            "x_solicitud_id": solicitud.id,
            "order_line": [(0, 0, {"product_id": self.producto.id})],
        })
        self.assertEqual(venta.x_inspeccion_id, inspeccion)
        # Elegida por Administración: no hace falta que el técnico confirme
        self.assertFalse(venta.x_requiere_tecnico)

    def test_ventas_puede_leer_solicitudes_e_inspecciones(self):
        inspeccion = self._inspeccion()
        solicitud = self._solicitud_con_material(inspeccion)
        vendedor = self.env["res.users"].create({
            "name": "Cotizador", "login": "cotizador_fase1",
            "group_ids": [(6, 0, [self.env.ref("sales_team.group_sale_salesman").id])],
        })
        self.assertEqual(solicitud.with_user(vendedor).x_inspeccion_id.display_name, inspeccion.display_name)
