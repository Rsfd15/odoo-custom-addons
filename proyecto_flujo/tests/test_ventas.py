from unittest.mock import patch

from odoo.tests import HttpCase, TransactionCase, tagged
from odoo.tools import is_html_empty
from odoo.tools.image import image_data_uri

from odoo.http.requestlib import Request


class _Base:
    @classmethod
    def _datos(cls):
        cls.cliente = cls.env["res.partner"].create({
            "name": "Cliente Ventas (prueba)", "email": "cliente@example.com", "lang": "en_US",
        })
        cls.producto = cls.env["product.product"].create({
            "name": "Cámara domo", "type": "consu", "list_price": 1500,
        })

    def _cotizacion(self, **vals):
        values = {
            "partner_id": self.cliente.id,
            "order_line": [(0, 0, {"product_id": self.producto.id, "product_uom_qty": 2})],
        }
        values.update(vals)
        return self.env["sale.order"].create(values)


@tagged("post_install", "-at_install")
class TestVentas(_Base, TransactionCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._datos()

    def test_nombre_del_proyecto_escrito_a_mano(self):
        so = self._cotizacion(x_nombre_proyecto="  Cámaras planta norte ")
        so.action_confirm()
        self.assertEqual(so.project_ids.name, "Cámaras planta norte")

    def test_firma_siempre_requerida(self):
        self.assertTrue(self._cotizacion().require_signature)

    def test_correo_en_espanol_con_pdf(self):
        so = self._cotizacion(x_nombre_proyecto="Cámaras")
        plantilla = so._find_mail_template()
        self.assertEqual(plantilla, self.env.ref("proyecto_flujo.mail_template_cotizacion"))
        self.assertIn(self.env.ref("sale.action_report_saleorder"), plantilla.report_template_ids)
        cuerpo = plantilla._render_field("body_html", so.ids)[so.id]
        self.assertIn("Ver y firmar cotización", cuerpo)
        self.assertIn("Cámaras", cuerpo)
        self.assertIn(so.name, plantilla._render_field("subject", so.ids)[so.id])
        # El cliente queda como destinatario, sin escribirlo a mano
        valores = plantilla._generate_template(so.ids, ["partner_to"])[so.id]
        self.assertIn(self.cliente.id, valores["partner_ids"])

    def test_enviar_abre_correo_con_nuestra_plantilla(self):
        so = self._cotizacion()
        accion = so.with_context(discard_logo_check=True).action_quotation_send()
        self.assertEqual(accion["res_model"], "mail.compose.message")
        self.assertEqual(
            accion["context"]["default_template_id"],
            self.env.ref("proyecto_flujo.mail_template_cotizacion").id,
        )

    def test_pdf_en_espanol(self):
        sucursal = self.env["res.partner"].create({
            "name": "Sucursal 12", "type": "delivery", "parent_id": self.cliente.id,
            "street": "Av. Central 120", "city": "Toluca",
        })
        so = self._cotizacion(x_nombre_proyecto="Cámaras planta norte", partner_shipping_id=sucursal.id)
        # El contenido de la hoja (el marco con CSS de Odoo se prueba en odoo.sh)
        html = str(self.env["ir.qweb"].with_context(lang=so._flujo_idioma())._render(
            "proyecto_flujo.report_cotizacion_document",
            {"doc": so, "image_data_uri": image_data_uri, "is_html_empty": is_html_empty},
        ))
        for texto in ("COTIZACIÓN", "CONCEPTOS", "FORMA DE PAGO", "Cámaras planta norte",
                      "Cámara domo", "Firma de aceptación del cliente",
                      "SUCURSAL / ENTREGA", "Av. Central 120, Toluca"):
            self.assertIn(texto, html)
        self.assertNotIn("Quotation", html)


@tagged("post_install", "-at_install")
class TestVistaPorCliente(_Base, HttpCase):

    @classmethod
    def setUpClass(cls):
        super().setUpClass()
        cls._datos()

    def test_cliente_abre_el_enlace(self):
        so = self._cotizacion()
        so.action_quotation_sent()
        self.assertFalse(so.x_visto_cliente)
        # El cliente (sin sesión) abre el enlace del correo
        respuesta = self.url_open(so.get_portal_url())
        self.assertEqual(respuesta.status_code, 200)
        so.invalidate_recordset()
        self.assertTrue(so.x_visto_cliente)
        primera = so.x_visto_cliente
        # Abrirla otra vez no cambia la primera fecha
        self.url_open(so.get_portal_url())
        so.invalidate_recordset()
        self.assertEqual(so.x_visto_cliente, primera)

    def test_token_equivocado_no_cuenta(self):
        so = self._cotizacion()
        so.action_quotation_sent()
        so._portal_ensure_token()
        respuesta = self.url_open("/my/orders/%s?access_token=equivocado" % so.id, allow_redirects=False)
        self.assertEqual(respuesta.status_code, 303)
        so.invalidate_recordset()
        self.assertFalse(so.x_visto_cliente)

    def url_open(self, url, *args, **kwargs):
        # La página del portal necesita el CSS/JS de Odoo; aquí solo se prueba
        # nuestra parte (la ruta, el enlace con su clave y el registro de "vista").
        with patch.object(Request, "render", lambda *a, **k: "ok"):
            return super().url_open(url, *args, **kwargs)
