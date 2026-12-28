CONDICIONES_PAGO = [
    ("50_50", "50% anticipo / 50% a 30 días"),
    ("contado", "Contado (100% al aceptar)"),
    ("credito_30", "Crédito 30 días"),
    ("avances", "Por avances (hitos)"),
    ("contra_entrega", "Contra entrega"),
]

TIPOS_SERVICIO = [
    ("instalacion", "Instalación"),
    ("preventivo", "Mantenimiento preventivo"),
    ("correctivo", "Mantenimiento correctivo"),
    ("entrega", "Solo entrega"),
]

# Porcentaje del total que el cliente paga en el portal para aceptar.
PREPAGO_POR_CONDICION = {
    "50_50": 0.5,
    "contado": 1.0,
    "credito_30": 0.0,
    "avances": 0.0,
    "contra_entrega": 0.0,
}

# Término de pago de las facturas (el saldo, en 50/50).
TERMINO_POR_CONDICION = {
    "50_50": "account.account_payment_term_30days",
    "contado": "account.account_payment_term_immediate",
    "credito_30": "account.account_payment_term_30days",
    "avances": "account.account_payment_term_30days",
    "contra_entrega": "account.account_payment_term_immediate",
}

# Revisión de la cotización cuando la elaboró un técnico
REVISION = [
    ("admin", "En revisión (Administración)"),
    ("tecnico", "Esperando al técnico"),
    ("lista", "Lista para el cliente"),
]

# Etapa de la compra en el proyecto
ETAPAS_COMPRA = [
    ("espera_pago", "Esperando anticipo"),
    ("por_comprar", "Por comprar"),
    ("material_listo", "Material listo"),
]

# Papel de cada tarea de la plantilla
ROLES_TAREA = [
    ("compra", "Compra de material"),
    ("servicio", "Servicio"),
]
NOMBRE_POR_ROL = {"compra": "Comprar material", "servicio": "Servicio"}
