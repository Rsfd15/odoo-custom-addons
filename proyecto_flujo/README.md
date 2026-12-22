# Flujo de proyectos

Versión 20.0.1.1.0. Probado en Odoo 20.0 Community: instalación nueva, actualización desde la 1.0 y 8 pruebas automáticas. También se probó junto a gestion_servicios y prueba_bombas.

## Qué hace

**En la cotización (Ventas):**

- **Condición de pago**: 50/50, contado, crédito 30 días, por avances o contra entrega. Llena sola el anticipo que se cobra en el portal y el término de pago.
- **Tipo de servicio**: instalación, mantenimiento preventivo, correctivo o solo entrega.
- **Sucursal / entrega**: a qué sucursal del cliente va el trabajo. Si el cliente es la empresa, la sucursal se elige a mano.
- **Proyecto principal**: si se llena, el proyecto nuevo queda como subproyecto de ese (por ejemplo, el mantenimiento de una sucursal).

**Al aceptar la cotización** (el cliente firma o paga en el portal, o alguien da clic en Confirmar):

- **Siempre se crea el proyecto**, venda lo que venda. No hay que configurar nada en los productos.
- El proyecto se llama "S00045 - Empresa - Sucursal - Tipo" y trae dos tareas: **Comprar material** y **Servicio**.
- **Administración recibe una actividad**: "Cliente aceptó: revisar anticipo", o "Cliente aceptó: asignar compra" si no hay anticipo.

**En Proyecto:**

- Campos de tipo, condición, proyecto principal y sucursal, y el botón **Subproyectos**.
- Al buscar por **Empresa** salen el principal y los subproyectos de todas sus sucursales. Hay filtros por tipo y se puede agrupar por empresa, sucursal o tipo.

**Limpieza de Ventas:**

- Textos en español corregidos: "Citas" pasa a **Cotizaciones**, "Cita enviada" a **Cotización enviada**, "30 Days" a **30 días**.
- Se ocultan los menús que no se usan: Atributos, Listas de precios, Plantillas de cotización y el reporte de Vendedores. Siguen disponibles en modo desarrollador.

## Instalar en odoo.sh

1. Reemplaza la carpeta `proyecto_flujo` en tu rama de prueba.
2. Development: revisa que el build salga en verde.
3. Staging: Apps → Actualizar lista → instala (o actualiza) **Flujo de proyectos**.
4. Si en Staging funciona, haz merge a `main` y en Producción instálalo o actualízalo desde Apps.

## Configuración (una sola vez)

1. **Ventas → Configuración → Ajustes**: activa *Firma en línea* y *Pago en línea*.
2. **Sucursales**: en cada empresa cliente, da de alta cada sucursal como contacto hijo de tipo *Dirección de entrega*.
3. **Usuarios** (Ajustes → Usuarios):
    - Quien cotiza: en Ventas, *Usuario: todos los documentos*.
    - Administración: agrégalo al grupo **Flujo de proyectos: Administración**. Ya incluye administrador de Ventas y de Proyecto.
4. Opcional: **Proyecto → Configuración → Plantillas** permite cambiar las tareas de la *Plantilla: proyecto de servicio*.

## Notas

- En Odoo 20, "es empresa" depende de tener RFC, por eso el módulo usa la entidad comercial del contacto para saber de qué empresa es cada proyecto.
- Si un cliente tiene un término de pago especial en su ficha, la condición de pago del pedido manda sobre él.
- Si algún texto vuelve a salir en inglés o mal traducido después de actualizar idiomas, actualiza este módulo desde Apps y se corrige.
