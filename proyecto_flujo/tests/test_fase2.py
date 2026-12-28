from unittest.mock import patch

from odoo.exceptions import UserError
from odoo.tests import tagged

from odoo.addons.account.tests.common import AccountTestInvoicingCommon
from odoo.addons.proyecto_flujo.models.project_project import ProjectProject


@tagged("post_install", "-at_install")
class TestFase2(AccountTestInvoicingCommon):
    """Pago → Logística compra → Material listo → aviso al técnico."""

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        # El usuario de la base contable de pruebas solo trae Contabilidad
        cls.env.user.group_ids |= cls.env.ref("proyecto_flujo.group_flujo_administracion")
        cls.cliente = cls.env["res.partner"].create({"name": "Cliente Fase 2", "email": "c2@example.com"})
        cls.logistica = cls.env["res.users"].create({
            "name": "Logística Ana", "login": "logistica_ana_test",
            "company_id": cls.env.company.id, "company_ids": [(6, 0, cls.env.company.ids)],
            "group_ids": [(6, 0, [cls.env.ref("proyecto_flujo.group_flujo_logistica").id])],
        })
        cls.tecnico = cls.env["res.users"].create({
            "name": "Técnico Luis", "login": "tecnico_luis_test",
            "company_id": cls.env.company.id, "company_ids": [(6, 0, cls.env.company.ids)],
            "group_ids": [(6, 0, [cls.env.ref("proyecto_flujo.group_flujo_tecnico").id])],
        })
        cls.producto = cls.env["product.product"].create({
            "name": "Detector Fase 2", "type": "consu", "list_price": 1000, "taxes_id": [(5, 0, 0)],
        })

    def _pedido_confirmado(self, condicion):
        pedido = self.env["sale.order"].create({
            "partner_id": self.cliente.id,
            "x_condicion_pago": condicion,
            "order_line": [(0, 0, {"product_id": self.producto.id, "product_uom_qty": 2})],
        })
        pedido.action_confirm()
        return pedido, pedido.project_ids

    def _avisos_logistica(self, proyecto):
        return proyecto._flujo_tarea("compra").activity_ids.filtered(lambda a: a.user_id == self.logistica)

    def _pagar_anticipo(self, pedido, porcentaje=50):
        self.env["sale.advance.payment.inv"].with_context(
            active_model="sale.order", active_ids=pedido.ids, active_id=pedido.id,
            default_journal_id=self.company_data["default_journal_sale"].id,
        ).create({"advance_payment_method": "percentage", "amount": porcentaje}).create_invoices()
        factura = pedido.invoice_ids
        factura.action_post()
        self.env["account.payment.register"].with_context(
            active_model="account.move", active_ids=factura.ids,
        ).create({"journal_id": self.company_data["default_journal_bank"].id})._create_payments()
        return factura

    def test_50_50_espera_anticipo_y_se_libera_al_pagar(self):
        pedido, proyecto = self._pedido_confirmado("50_50")
        self.assertEqual(proyecto.x_etapa_compra, "espera_pago")
        self.assertEqual(proyecto.x_anticipo_requerido, 1000)
        self.assertEqual(proyecto.x_pagado, 0)
        self.assertFalse(self._avisos_logistica(proyecto))

        self._pagar_anticipo(pedido)
        self.assertEqual(proyecto.x_etapa_compra, "por_comprar")
        proyecto.invalidate_recordset(["x_pagado"])
        self.assertEqual(proyecto.x_pagado, 1000)
        self.assertTrue(self._avisos_logistica(proyecto))

    def test_anticipo_incompleto_no_libera(self):
        pedido, proyecto = self._pedido_confirmado("50_50")
        self._pagar_anticipo(pedido, porcentaje=20)
        self.assertEqual(proyecto.x_etapa_compra, "espera_pago")
        self.assertFalse(self._avisos_logistica(proyecto))

    def test_credito_libera_al_aceptar(self):
        for condicion in ("credito_30", "contra_entrega", "avances"):
            _pedido, proyecto = self._pedido_confirmado(condicion)
            self.assertEqual(proyecto.x_etapa_compra, "por_comprar", condicion)
            self.assertTrue(self._avisos_logistica(proyecto), condicion)

    def test_contado_pide_el_total(self):
        _pedido, proyecto = self._pedido_confirmado("contado")
        self.assertEqual(proyecto.x_etapa_compra, "espera_pago")
        self.assertEqual(proyecto.x_anticipo_requerido, 2000)

    def test_revision_automatica_y_liberacion_manual(self):
        _p1, proyecto1 = self._pedido_confirmado("50_50")
        _p2, proyecto2 = self._pedido_confirmado("50_50")
        # Pago en línea (portal) que la revisión automática detecta
        with patch.object(ProjectProject, "_flujo_pagado_de", staticmethod(lambda pedido: pedido.amount_total)):
            proyecto1._cron_flujo_revisar_anticipos()
        self.assertEqual(proyecto1.x_etapa_compra, "por_comprar")
        self.assertEqual(proyecto2.x_etapa_compra, "por_comprar")
        # Liberar a mano solo si está esperando
        with self.assertRaises(UserError):
            proyecto1.action_liberar_compra()
        _p3, proyecto3 = self._pedido_confirmado("50_50")
        proyecto3.action_liberar_compra()
        self.assertEqual(proyecto3.x_etapa_compra, "por_comprar")
        self.assertTrue(self._avisos_logistica(proyecto3))

    def test_material_listo_avisa_al_tecnico(self):
        _pedido, proyecto = self._pedido_confirmado("credito_30")
        # Sin técnico asignado no se puede
        with self.assertRaises(UserError):
            proyecto.with_user(self.logistica).action_material_listo()
        servicio = proyecto._flujo_tarea("servicio")
        servicio.user_ids = self.tecnico
        proyecto.with_user(self.logistica).action_material_listo()
        self.assertEqual(proyecto.x_etapa_compra, "material_listo")
        compra = proyecto._flujo_tarea("compra")
        self.assertEqual(compra.state, "1_done")
        self.assertFalse(self._avisos_logistica(proyecto))
        aviso = servicio.activity_ids.filtered(lambda a: a.user_id == self.tecnico)
        self.assertEqual(aviso.summary, "Material listo: hacer el servicio")
        # El técnico puede abrir su tarea
        self.assertEqual(servicio.with_user(self.tecnico).name, "Servicio")
        # No se puede marcar dos veces
        with self.assertRaises(UserError):
            proyecto.action_material_listo()

    def test_solo_entrega(self):
        pedido = self.env["sale.order"].create({
            "partner_id": self.cliente.id, "x_condicion_pago": "credito_30", "x_tipo_servicio": "entrega",
            "order_line": [(0, 0, {"product_id": self.producto.id})],
        })
        pedido.action_confirm()
        proyecto = pedido.project_ids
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
        pedido.x_condicion_pago = "credito_30"
        pedido.x_revision = "lista"
        pedido.action_confirm()
        self.assertEqual(pedido.project_ids._flujo_tarea("servicio").user_ids, self.tecnico)
