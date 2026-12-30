"""Desde la 1.6.0 el anticipo se cobra fuera de Odoo: las cotizaciones abiertas
ya no deben pedir pago en línea al firmar en el portal."""


def migrate(cr, version):
    cr.execute(
        """
        UPDATE sale_order
           SET prepayment_percent = 0
         WHERE state IN ('draft', 'sent')
           AND prepayment_percent > 0
        """
    )
