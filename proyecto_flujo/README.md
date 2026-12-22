# Flujo de proyectos (paso 2: pedido → proyecto → subproyectos)

Probado en Odoo 20.0 Community (instalación + 5 pruebas automáticas). En Enterprise se instala igual.

## Qué hace
- **Condición de pago** en la cotización (50/50, contado, crédito 30, avances, contra entrega).
  Llena sola el anticipo que se cobra en el portal y el término de pago.
- **Tipo de servicio**: instalación, mantenimiento preventivo, correctivo, solo entrega.
- **Proyecto principal** en la cotización: si lo llenas, el proyecto que se cree al aceptar
  queda como **subproyecto** de ese.
- **Sucursal**: es la "dirección de entrega" del pedido (ahora siempre visible, como
  "Sucursal / entrega"). Si el cliente es la empresa, Odoo ya no elige una sucursal sola.
- Al confirmar (el cliente firma o paga en el portal), el proyecto se crea con tipo,
  condición, principal y sucursal, y **Administración recibe una actividad**:
  "Cliente aceptó: revisar anticipo" o "Cliente aceptó: asignar compra" si no hay anticipo.
- En Proyectos: botón **Subproyectos**, búsqueda por **Empresa** (trae principal y
  subproyectos de todas sus sucursales), filtros por tipo y agrupar por empresa / sucursal /
  tipo / proyecto principal.
- Reglas: un solo nivel (un subproyecto no puede tener subproyectos), misma empresa,
  y un proyecto no puede ser su propio principal.

## Instalar en odoo.sh
1. Copia la carpeta `proyecto_flujo` a la raíz de tu repositorio (junto a tus otros módulos).
2. Haz push a una rama de **staging** y espera el build.
3. Apps → Actualizar lista → instala **Flujo de proyectos**.

## Configuración (una sola vez)
1. **Ventas → Ajustes**: activa *Firma en línea* y *Pago en línea*.
2. **Producto de servicio** (ej. "Instalación CCTV"): tipo Servicio, *Crear en pedido* =
   **Proyecto**, y elige la **plantilla de proyecto** con las tareas "Comprar material" y "Servicio".
3. **Sucursales**: en cada empresa cliente, agrega cada sucursal como contacto hijo de tipo
   **Dirección de entrega**.
4. **Ajustes → Usuarios**: agrega a la gente de Administración al grupo
   **"Flujo de proyectos: Administración"**.
5. Revisa que existan y estén activos los términos de pago **"30 días"** e **"Inmediato"**.

## Notas
- En Odoo 20, "es empresa" depende de tener RFC; por eso el módulo usa la *entidad comercial*
  del contacto para saber de qué empresa es cada proyecto.
- Si un cliente tiene un término de pago especial en su ficha, la condición de pago del
  pedido manda sobre él.
