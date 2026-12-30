from odoo.exceptions import UserError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestFase2(TransactionCase):
    """Anticipo (confirmado a mano) → Logística compra → Material listo → aviso al técnico."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.cliente = cls.env["res.partner"].create({"name": "Cliente Fase 2", "email": "c2@example.com"})
        cls.admin = cls.env["res.users"].create({
            "name": "Admin Fase 2", "login": "admin_fase2_test",
            "group_ids": [(6, 0, [cls.env.ref("proyecto_flujo.group_flujo_administracion").id])],
        })
        cls.logistica = cls.env["res.users"].create({
            "name": "Logística Ana", "login": "logistica_ana_test",
            "group_ids": [(6, 0, [cls.env.ref("proyecto_flujo.group_flujo_logistica").id])],
        })
        cls.tecnico = cls.env["res.users"].create({
            "name": "Técnico Luis", "login": "tecnico_luis_test",
            "group_ids": [(6, 0, [cls.env.ref("proyecto_flujo.group_flujo_tecnico").id])],
        })
        cls.producto = cls.env["product.product"].create({
            "name": "Detector Fase 2", "type": "consu", "list_price": 1000, "taxes_id": [(5, 0, 0)],
        })

    def _pedido(self, condicion, **vals):
        return self.env["sale.order"].create({
            "partner_id": self.cliente.id,
            "x_condicion_pago": condicion,
            "order_line": [(0, 0, {"product_id": self.producto.id, "product_uom_qty": 2})],
            **vals,
        })

    def _pedido_confirmado(self, condicion, **vals):
        pedido = self._pedido(condicion, **vals)
        pedido.action_confirm()
        return pedido, pedido.project_ids

    def _avisos_logistica(self, proyecto):
        return proyecto._flujo_tarea("compra").activity_ids.filtered(lambda a: a.user_id == self.logistica)

    def test_portal_no_pide_pago_al_firmar(self):
        """Con anticipo, firmar en el portal debe confirmar (no esperar un pago en línea)."""
        for condicion in ("50_50", "contado"):
            pedido = self._pedido(condicion)
            self.assertEqual(pedido.prepayment_percent, 0.0)
            self.assertFalse(pedido._has_to_be_paid(), condicion)

    def test_anticipo_en_la_cotizacion(self):
        pedido = self._pedido("50_50")
        self.assertEqual(pedido.x_anticipo_monto, 1000)
        pedido.x_condicion_pago = "contado"
        self.assertEqual(pedido.x_anticipo_monto, 2000)
        pedido.x_condicion_pago = "credito_30"
        self.assertEqual(pedido.x_anticipo_monto, 0)

    def test_50_50_espera_y_administracion_confirma(self):
        pedido, proyecto = self._pedido_confirmado("50_50")
        self.assertEqual(proyecto.x_etapa_compra, "espera_pago")
        self.assertEqual(proyecto.x_anticipo_requerido, 1000)
        self.assertFalse(self._avisos_logistica(proyecto))
        self.assertTrue(pedido.x_espera_anticipo)
        # Administración confirma que llegó el anticipo
        proyecto.with_user(self.admin).action_anticipo_recibido()
        self.assertEqual(proyecto.x_etapa_compra, "por_comprar")
        self.assertEqual(proyecto.x_anticipo_confirmado_por, self.admin)
        self.assertTrue(proyecto.x_anticipo_confirmado_el)
        self.assertTrue(self._avisos_logistica(proyecto))
        pedido.invalidate_recordset(["x_espera_anticipo"])
        self.assertFalse(pedido.x_espera_anticipo)
        # No se confirma dos veces
        with self.assertRaises(UserError):
            proyecto.action_anticipo_recibido()

    def test_confirmar_desde_la_cotizacion(self):
        pedido, proyecto = self._pedido_confirmado("contado")
        self.assertEqual(proyecto.x_etapa_compra, "espera_pago")
        pedido.with_user(self.admin).action_anticipo_recibido()
        self.assertEqual(proyecto.x_etapa_compra, "por_comprar")
        with self.assertRaises(UserError):
            pedido.action_anticipo_recibido()

    def test_sin_anticipo_libera_al_aceptar(self):
        for condicion in ("credito_30", "contra_entrega", "avances"):
            _pedido, proyecto = self._pedido_confirmado(condicion)
            self.assertEqual(proyecto.x_etapa_compra, "por_comprar", condicion)
            self.assertTrue(self._avisos_logistica(proyecto), condicion)
            self.assertFalse(proyecto.x_anticipo_confirmado_el)

    def test_material_listo_avisa_al_tecnico(self):
        _pedido, proyecto = self._pedido_confirmado("credito_30")
        with self.assertRaises(UserError):
            proyecto.with_user(self.logistica).action_material_listo()  # sin técnico
        servicio = proyecto._flujo_tarea("servicio")
        servicio.user_ids = self.tecnico
        proyecto.with_user(self.logistica).action_material_listo()
        self.assertEqual(proyecto.x_etapa_compra, "material_listo")
        self.assertEqual(proyecto._flujo_tarea("compra").state, "1_done")
        self.assertFalse(self._avisos_logistica(proyecto))
        aviso = servicio.activity_ids.filtered(lambda a: a.user_id == self.tecnico)
        self.assertEqual(aviso.summary, "Material listo: hacer el servicio")
        self.assertEqual(servicio.with_user(self.tecnico).name, "Servicio")
        with self.assertRaises(UserError):
            proyecto.action_material_listo()

    def test_solo_entrega(self):
        _pedido, proyecto = self._pedido_confirmado("credito_30", x_tipo_servicio="entrega")
        proyecto._flujo_tarea("servicio").user_ids = self.tecnico
        proyecto.action_material_listo()
        aviso = proyecto._flujo_tarea("servicio").activity_ids.filtered(lambda a: a.user_id == self.tecnico)
        self.assertEqual(aviso.summary, "Material listo: hacer la entrega")

    def test_tecnico_de_la_solicitud_queda_asignado(self):
        solicitud = self.env["servicio.cotizacion"].create({
            "customer_id": self.cliente.id, "technician_id": self.tecnico.id,
            "material_ids": [(0, 0, {"description": "Detector", "quantity": 1})],
        })
        solicitud.action_enviar_administracion()
        pedido = self.env["sale.order"].search([("x_solicitud_id", "=", solicitud.id)])
        pedido.order_line.filtered(lambda l: not l.display_type).write({"product_id": self.producto.id, "price_unit": 500})
        pedido.write({"x_condicion_pago": "credito_30", "x_revision": "lista"})
        pedido.action_confirm()
        self.assertEqual(pedido.project_ids._flujo_tarea("servicio").user_ids, self.tecnico)
