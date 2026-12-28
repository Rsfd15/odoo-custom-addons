"""Las tareas creadas antes de la 1.5.0 no tenían su papel (compra / servicio)."""


def migrate(cr, version):
    for rol, nombre in (("compra", "Comprar material"), ("servicio", "Servicio")):
        cr.execute(
            """
            UPDATE project_task t
               SET x_rol = %s
              FROM project_project p
             WHERE t.project_id = p.id
               AND t.x_rol IS NULL
               AND (p.x_tipo_servicio IS NOT NULL OR p.is_template)
               AND t.name = %s
            """,
            (rol, nombre),
        )
