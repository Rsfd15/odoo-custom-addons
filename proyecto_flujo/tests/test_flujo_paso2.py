from odoo.exceptions import ValidationError
from odoo.tests import TransactionCase, tagged


@tagged("post_install", "-at_install")
class TestFlujoPaso2(TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls.empresa = cls.env["res.partner"].create({"name": "Alpura (prueba)", "is_company": True})
        cls.sucursal = cls.env["res.partner"].create({
            "name": "Sucursal 12", "type": "delivery", "parent_id": cls.empresa.id,
        })
        cls.otra_empresa = cls.env["res.partner"].create({"name": "Otra empresa", "is_company": True})
        cls.servicio = cls.env["product.product"].create({
            "name": "Instalación CCTV",
            "type": "service",
            "list_price": 30000,
            "service_tracking": "project_only",
        })
        cls.admin_user = cls.env["res.users"].create({
            "name": "Admin flujo",
            "login": "admin_flujo_test",
            "group_ids": [(6, 0, [
                cls.env.ref("proyecto_flujo.group_flujo_administracion").id,
                cls.env.ref("sales_team.group_sale_salesman").id,
            ])],
        })
        cls.t30 = cls.env.ref("account.account_payment_term_30days")
        cls.inmediato = cls.env.ref("account.account_payment_term_immediate")

    def _pedido(self, **vals):
        values = {
            "partner_id": self.empresa.id,
            "order_line": [(0, 0, {"product_id": self.servicio.id, "product_uom_qty": 1})],
        }
        values.update(vals)
        return self.env["sale.order"].create(values)

    def test_condicion_define_anticipo_y_termino(self):
        so = self._pedido()
        self.assertEqual(so.x_condicion_pago, "50_50")
        self.assertEqual(so.prepayment_percent, 0.5)
        self.assertEqual(so.payment_term_id, self.t30)

        so.x_condicion_pago = "contado"
        self.assertEqual(so.prepayment_percent, 1.0)
        self.assertEqual(so.payment_term_id, self.inmediato)

        so.x_condicion_pago = "credito_30"
        self.assertEqual(so.prepayment_percent, 0.0)
        self.assertEqual(so.payment_term_id, self.t30)

        so.x_condicion_pago = "contra_entrega"
        self.assertEqual(so.prepayment_percent, 0.0)
        self.assertEqual(so.payment_term_id, self.inmediato)

    def test_confirmar_crea_proyecto_y_avisa(self):
        so = self._pedido(x_tipo_servicio="instalacion")
        self.assertEqual(so.partner_shipping_id, self.empresa, "La sucursal no se elige sola")
        so.action_confirm()
        proyecto = so.order_line.project_id
        self.assertTrue(proyecto, "Al confirmar se debe crear el proyecto")
        self.assertEqual(proyecto.x_tipo_servicio, "instalacion")
        self.assertEqual(proyecto.x_condicion_pago, "50_50")
        self.assertEqual(proyecto.x_empresa_id, self.empresa)
        self.assertTrue(proyecto.x_es_principal)
        self.assertFalse(proyecto.x_sucursal_id)

        actividad = so.activity_ids.filtered(lambda a: a.user_id == self.admin_user)
        self.assertEqual(len(actividad), 1, "Administración debe recibir un aviso")
        self.assertEqual(actividad.summary, "Cliente aceptó: revisar anticipo")

    def test_aviso_sin_anticipo(self):
        so = self._pedido(x_condicion_pago="credito_30")
        so.action_confirm()
        actividad = so.activity_ids.filtered(lambda a: a.user_id == self.admin_user)
        self.assertEqual(actividad.summary, "Cliente aceptó: asignar compra")

    def test_subproyecto_de_sucursal(self):
        so1 = self._pedido()
        so1.action_confirm()
        principal = so1.order_line.project_id

        so2 = self._pedido(
            x_tipo_servicio="preventivo",
            x_condicion_pago="credito_30",
            x_proyecto_principal_id=principal.id,
            partner_shipping_id=self.sucursal.id,
        )
        so2.action_confirm()
        sub = so2.order_line.project_id

        self.assertEqual(sub.x_proyecto_principal_id, principal)
        self.assertEqual(sub.x_sucursal_id, self.sucursal)
        self.assertEqual(sub.x_tipo_servicio, "preventivo")
        self.assertFalse(sub.x_es_principal)
        self.assertEqual(principal.x_subproyecto_count, 1)

        # Buscar por empresa trae el principal y el subproyecto
        encontrados = self.env["project.project"].search([("x_empresa_id", "child_of", self.empresa.id)])
        self.assertEqual(encontrados, principal | sub)

    def test_reglas_de_jerarquia(self):
        so1 = self._pedido()
        so1.action_confirm()
        principal = so1.order_line.project_id
        sub = self.env["project.project"].create({
            "name": "Mant. sucursal 12",
            "partner_id": self.empresa.id,
            "x_proyecto_principal_id": principal.id,
        })
        with self.assertRaises(ValidationError):
            self.env["project.project"].create({
                "name": "Nieto", "partner_id": self.empresa.id, "x_proyecto_principal_id": sub.id,
            })
        with self.assertRaises(ValidationError):
            self.env["project.project"].create({
                "name": "Otra empresa", "partner_id": self.otra_empresa.id,
                "x_proyecto_principal_id": principal.id,
            })
        with self.assertRaises(ValidationError):
            principal.x_proyecto_principal_id = principal

    def test_proyecto_sin_configurar_producto(self):
        camara = self.env["product.product"].create({"name": "Cámara IP", "type": "consu", "list_price": 2500})
        so = self._pedido(order_line=[(0, 0, {"product_id": camara.id, "product_uom_qty": 8})],
                          partner_shipping_id=self.sucursal.id, x_tipo_servicio="correctivo")
        so.action_confirm()
        self.assertEqual(len(so.project_ids), 1, "Se crea el proyecto aunque el producto no lo pida")
        proyecto = so.project_ids
        self.assertEqual(proyecto.x_tipo_servicio, "correctivo")
        self.assertEqual(proyecto.x_sucursal_id, self.sucursal)
        self.assertIn("Sucursal 12", proyecto.name)
        self.assertEqual(set(proyecto.tasks.mapped("name")), {"Comprar material", "Servicio"})
        self.assertFalse(proyecto.is_template)

    def test_no_duplica_proyecto(self):
        so = self._pedido()  # el producto de servicio ya crea su proyecto
        so.action_confirm()
        self.assertEqual(len(so.project_ids), 1)

    def test_textos_en_espanol(self):
        self.env["res.lang"]._activate_lang("es_419")
        self.env["proyecto_flujo.textos"]._aplicar()
        menu = self.env.ref("sale.menu_sale_quotations").with_context(lang="es_419")
        self.assertEqual(menu.name, "Cotizaciones")
        etiquetas = dict(self.env["sale.order"].with_context(lang="es_419")._fields["state"]._description_selection(
            self.env["sale.order"].with_context(lang="es_419").env))
        self.assertEqual(etiquetas["draft"], "Cotización")
        termino = self.t30.with_context(lang="es_419")
        self.assertEqual(termino.name, "30 días")

    def test_textos_sobreviven_a_cargar_idioma(self):
        """Si Odoo carga el español después de instalar el módulo, los textos se reaplican."""
        self.env["res.lang"]._activate_lang("es_419")
        menu = self.env.ref("sale.menu_sale_quotations")
        menu.with_context(lang="es_419").write({"name": "Citas"})  # como lo deja la traducción
        self.env["ir.module.module"]._load_module_terms(["sale"], ["es_419"], overwrite=True)
        self.assertEqual(menu.with_context(lang="es_419").name, "Cotizaciones")
