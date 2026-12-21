"""Proyecciones deterministas de solo lectura. La rama no consume hechos posteriores al corte."""

from .operacion import CLIENTES, TOPES


SENALES = {"silencio", "enviada", "vencimiento", "tramo", "orden_vencida", "recepcion_parcial",
           "perdida", "costo_en_venta"}


def pesos(valor):
    return f"${valor:,}".replace(",", ".")


def opcion(clave, titulo, motivo):
    return {"id": clave, "titulo": titulo, "motivo": motivo}


def etapa(momento, rol, pregunta, evidencia, regla, *opciones):
    return {"momento": momento, "rol": rol, "pregunta": pregunta, "evidencia": evidencia,
            "regla": regla, "opciones": opciones}


METAS = {
    "guia": "Entregar las 20 unidades en la fecha original",
    "mora": "Verificar el abono en las primeras 8 horas",
    "stock": "Cubrir todo el faltante antes de 24 horas",
    "descuentos": "Obtener una aceptación dentro de los topes",
    "fuga": "Confirmar una necesidad en siete días",
    "margen": "Lograr al menos 20 % de margen en una venta futura",
    "bajo-costo": "Dar acuse durante las dos primeras horas",
}


def desenlace(titulo, cumplida, explicacion, hitos, *medidas):
    return {"titulo": titulo, "cumplida": cumplida, "explicacion": explicacion, "hitos": hitos, "indicadores": [
        {"nombre": nombre, "valor": valor, "unidad": unidad} for nombre, valor, unidad in medidas
    ]}


def retencion(tension):
    """Versión pedagógica del guion de retención integrada, sin escribir en su API."""
    inicio = etapa("26 ago · 09:00", "Comercial", "¿Contactarías a Ferretería Norte?",
        "Compraba cada semana. Han pasado 22 días desde su último pedido. Cartera aún no responde.",
        "Diez compras y una pausa superior a tres intervalos justifican investigar. El motivo sigue abierto.",
        opcion("observar", "Observar siete días", "Evitas insistir. Podrías conocer tarde una necesidad urgente."),
        opcion("contactar", "Preguntar qué necesita", "Puedes aclarar el plazo sin ofrecer crédito ni prometer existencias."))
    compra = etapa("27 ago · 13:00", "Gerencia", "¿Pagarías por una reposición urgente?",
        "El cliente necesita 20 unidades el 29 por la mañana. Hay 12 en A y 8 en B. El traslado llegaría tarde. Compras consiguió otra oferta hasta las 15:00.",
        "Solo Gerencia puede aprobar el sobrecosto de $30.000. Recibir mercancía todavía exige verificar qué unidades se pueden asignar.",
        opcion("traslado", "Trasladar desde B", "Conservas el margen, pero debes negociar otra fecha."),
        opcion("urgente", "Aprobar $30.000", "Puedes llegar a tiempo. El costo se asume incluso si la venta se cae."))
    rutas = {}
    for via in ("traslado", "urgente"):
        urgente = via == "urgente"
        disponible = ("Llegaron 10 unidades y Bodega habilitó 8. Hay 20 en A y la ruta está disponible."
                      if urgente else "El traslado permite entregar el 30. El cliente acepta revisar una fecha nueva.")
        oferta = etapa("28 ago · 10:15", "Comercial", "¿Qué oferta enviarías al cliente?",
            disponible + " Cartera acredita $240.000 vencidos hace 44 días. Lista de $200.000 y costo de $140.000.",
            "Entre 31 y 60 días se exige contado. El 11 % supera el tope ordinario de 10 % y requiere una revisión antes de emitir.",
            opcion("ordinaria", "Ofrecer 5 % de contado", "Puedes emitir antes de las 11:00. El cliente todavía debe aceptar."),
            opcion("especial", "Solicitar el 11 %", "Requiere a Supervisión. Una respuesta tardía obliga a volver a negociar la entrega."))
        rutas[via] = oferta

    def resolver(pasos):
        if not pasos:
            return inicio
        if pasos == ("observar",):
            return desenlace("La pausa sigue abierta", False,
                "La revisión ocurre después de la ventana de entrega. No se conoce la necesidad a tiempo.",
                [("26 ago", "Comercial deja una revisión programada sin contactar al cliente."),
                 ("2 sep", "Sin pedido en esta variante. Se retoma el diagnóstico sin atribuir la causa.")],
                ("Contribución", 0, "COP"), ("Sobrecosto", 0, "COP"), ("Entregadas", 0, "uds."))
        if len(pasos) == 1:
            return compra
        if len(pasos) == 2:
            return rutas[pasos[1]]
        urgente, especial = pasos[1] == "urgente", pasos[2] == "especial"
        extra = 30_000 if urgente else 0
        neto = 200_000 * (89 if especial else 95) // 100
        puntual = urgente and not especial
        venta = puntual or not tension
        hitos = [("28 ago", "Supervisión responde a las 11:10. Venció la primera ventana de emisión."
                  if especial else "Comercial emite la primera versión a las 10:30.")]
        if venta:
            dia = "28 ago" if puntual else "29 ago"
            hitos += [(dia, f"El cliente acepta la {'nueva ' if not puntual else ''}oferta de contado. Cartera verifica {pesos(neto * 119 // 100)} con IVA."),
                      (dia, "Bodega asigna 20 unidades por prioridad y Logística confirma la ruta."),
                      ("29 ago" if puntual else "30 ago", "Entrega registrada. La recompra cierra la pausa, sin atribuirla al contacto.")]
        else:
            hitos.append(("29 ago", "El cliente rechaza una fecha posterior. No se reserva inventario ni se factura."))
        causa = ("La reposición urgente cubre las 8 unidades faltantes y el 5 % permite emitir a tiempo."
                 if puntual else "El traslado llega después del cierre de la primera ruta."
                 if not urgente else "La revisión del 11 % superó el plazo de emisión, aun con stock disponible.")
        return desenlace("Entrega a tiempo" if puntual else "Entrega reprogramada" if venta else "Sin acuerdo de entrega",
            puntual, causa,
            hitos, ("Contribución", (neto - 140_000 if venta else 0) - extra, "COP"),
            ("Sobrecosto", extra, "COP"), ("Entregadas", 20 if venta else 0, "uds."))

    supuesto = ("El cliente solo acepta la fecha original." if tension else "El cliente admite un día de retraso.")
    return resolver, (supuesto + " Supervisión responde después del límite. Si se concreta la venta, hay prioridad y pago verificado. "
                      "Contribución = venta sin IVA menos costo de las unidades vendidas y sobrecosto comprometido.")


def cartera(datos, tension):
    saldo = datos["saldo_cop"]
    dias = datos.get("dias_mora", 0)
    pregunta = etapa("Al corte", "Cartera", "¿Cómo verificarías el cobro?",
        f"{datos['cliente']} tiene un saldo de {pesos(saldo)} y {dias} días de mora.",
        "Un aviso bancario no reduce el saldo hasta que Cartera lo verifica. Dirección Financiera conserva la autoridad sobre bloqueos.",
        opcion("normal", "Conciliar al cierre", "Evitas la revisión urgente. Un pago reciente podría tardar en reflejarse."),
        opcion("prioridad", "Priorizar la conciliación", "Destinas tiempo del equipo para verificar antes el abono."))
    def resolver(pasos):
        if not pasos:
            return pregunta
        horas = 4 if pasos[0] == "prioridad" else 24
        abono = saldo // 2 if tension else saldo
        return desenlace("Saldo pendiente" if abono < saldo else "Factura saneada", horas <= 8,
            f"El dinero llega a la misma hora en ambas rutas. La conciliación tarda {horas - 2} horas desde el aviso.",
            [("+2 h", "El banco avisa de un abono. La factura sigue abierta."),
             (f"+{horas} h", f"Cartera verifica {pesos(abono)}. Los bloqueos requieren revisión independiente.")],
            ("Saldo a las 8 h", saldo - (abono if horas <= 8 else 0), "COP"),
            ("Saldo a las 24 h", saldo - abono, "COP"), ("Verificación", horas, "h"))
    return resolver, ("En ambas rutas el banco informa a las 2 h un pago " + ("del 50 % redondeado hacia abajo." if tension else "total.")
                      + " Verificación prioritaria a las 4 h y ordinaria a las 24 h. Se mide visibilidad, no recaudo adicional.")


def reposicion(datos, tension):
    faltan = datos["pendientes"]
    pregunta = etapa("Al corte", "Compras y Gerencia", "¿Cómo cubrirías el faltante?",
        f"Quedan {faltan} unidades de {datos['sku']} por recibir en la bodega {datos['bodega']}.",
        "Compras puede pedir un adelanto del saldo. Gerencia autoriza el flete y Bodega acredita las unidades. No se duplica la orden.",
        opcion("esperar", "Esperar al proveedor", "Sin flete adicional. La demanda puede quedar sin cubrir."),
        opcion("acelerar", "Autorizar envío urgente", "Cuesta $600 por unidad adelantada. El proveedor podría entregar solo una parte."))
    def resolver(pasos):
        if not pasos:
            return pregunta
        antes = (faltan // 2 if tension else faltan) if pasos[0] == "acelerar" else 0
        resto = faltan - antes
        return desenlace("Cobertura parcial" if resto and antes else "Fuera de plazo" if resto else "Reposición a tiempo",
            resto == 0, f"El proveedor adelanta {antes} de {faltan} unidades. El flete solo se paga por lo que llega antes del cierre.",
            [("+12 h", f"Bodega habilita {antes} unidades anticipadas."),
             ("+24 h", f"Al cierre faltan {resto} unidades para cubrir la necesidad."),
             ("+48 h", f"Llegan las {resto} restantes y se cierra la orden." if resto else "La orden ya estaba completa.")],
            ("A tiempo", antes, "uds."), ("Flete", antes * 600, "COP"), ("Cierre", 48 if resto else 12, "h"))
    return resolver, ("La necesidad a 24 h equivale al saldo. El envío urgente adelanta " +
                      ("la mitad entera" if tension else "todo el saldo") + " a las 12 h. El resto llega a las 48 h.")


def descuento(datos, tension):
    segmento = CLIENTES[datos["cliente"]][1]
    tope, especial = TOPES[segmento]
    aplicado = datos["descuento_pct"]
    precio = datos["precio_unitario_cop"]
    pregunta = etapa("Al corte", "Supervisión Comercial", "¿Qué harías con la oferta enviada?",
        f"El canal externo ofreció {aplicado} % a un {segmento}. Precio antes del descuento por unidad de {pesos(precio)}.",
        f"Tope ordinario de {tope} % y especial de {especial} %. Una versión nueva requiere aceptación. La incidencia original permanece.",
        opcion("retirar", "Retirar y esperar", "Conservas el registro y evitas comprometer otra oferta."),
        opcion("corregir", f"Reemitir al {tope} %", "Ofreces el máximo ordinario. El cliente puede rechazar el cambio."),
        opcion("revisar", f"Revisar el {especial} %", "Supervisión debe autorizar la nueva versión antes de enviarla."))
    def resolver(pasos):
        if not pasos:
            return pregunta
        accion = pasos[0]
        pct = especial if accion == "revisar" else tope
        emite = accion != "retirar"
        aceptada = emite and (not tension or pct == especial)
        hitos = [("+1 h", "Se registra el envío irregular y se retira la versión inicial sin autorizarla retroactivamente.")]
        if emite:
            hitos.append(("+2 h", f"Supervisión autoriza el {pct} % y Comercial emite la versión 2." if accion == "revisar"
                          else f"Comercial emite la versión 2 dentro del tope del {pct} %."))
        hitos.append(("+4 h", "El cliente acepta. Falta confirmar el pedido." if aceptada else
                      "El cliente rechaza el ajuste." if emite else "No hay oferta vigente."))
        causa = ("El cliente acepta la versión corregida dentro de la política. Aceptar no equivale a facturar."
                 if aceptada else "El máximo ordinario no alcanza el descuento que solicita el cliente."
                 if emite else "Retirar la versión irregular elimina la oferta vigente y deja la negociación pendiente.")
        return desenlace("Nueva oferta aceptada" if aceptada else "Sin aceptación", aceptada, causa, hitos,
            ("Neto aceptado por unidad", precio * (100 - pct) // 100 if aceptada else 0, "COP"),
            ("Nuevas ofertas", int(emite), "ofertas"), ("Revisiones especiales", int(accion == "revisar"), "rev."))
    return resolver, ("Se supone que se retira la primera oferta antes de la aceptación, Supervisión responde a tiempo y el cliente acepta "
                      + ("solo el tope especial." if tension else "cualquiera de los dos topes.") + " El importe aceptado no es ingreso facturado.")


def pausa(investigacion, tension):
    m = investigacion["metricas"]
    pregunta = etapa("Al corte", "Comercial", "¿Cómo investigarías la pausa?",
        f"Han pasado {m['dias_sin_pedido']:.1f} días sin pedidos. Su intervalo habitual es de {m['intervalo_habitual_dias']:.1f} días.",
        "Las señales financieras o de inventario son indicios. Solo el cliente puede confirmar su necesidad.",
        opcion("esperar", "Revisar en siete días", "Mantienes el seguimiento y evitas un contacto prematuro."),
        opcion("llamar", "Contrastar y contactar", "Revisas las señales disponibles antes de preguntar por el próximo pedido."))
    def resolver(pasos):
        if not pasos:
            return pregunta
        contacto = pasos[0] == "llamar"
        respuesta = contacto and not tension
        causa = ("La respuesta abre una oportunidad, pero no demuestra que el cliente vaya a comprar."
                 if respuesta else "No llegó una respuesta del cliente que permita confirmar una necesidad.")
        return desenlace("Necesidad confirmada" if respuesta else "Causa abierta", respuesta, causa,
            [("Día 1", "Comercial revisa los indicios al corte y contacta al cliente." if contacto else "Comercial programa una revisión."),
             ("Día 2", "El cliente solicita una cotización sin comprometer una compra." if respuesta else
              "Sin respuesta al contacto." if contacto else "No se ha iniciado un contacto."),
             ("Día 7", "Se abre una oportunidad para cotizar. La causa de la pausa no está confirmada." if respuesta
              else "Sin nueva solicitud. Comercial debe decidir si retoma el seguimiento.")],
            ("Solicitudes", int(respuesta), "sol."), ("Contactos", int(contacto), "intentos"),
            ("Primera revisión", 1 if contacto else 7, "días"))
    return resolver, ("Durante siete días no llegan pedidos espontáneos. Ante un contacto el cliente " +
                      ("no responde." if tension else "pide cotización al día siguiente.") + " No se atribuye retención ni ingreso.")


def neto_objetivo(datos):
    cantidad = datos["cantidad"]
    return max((datos["neto_cop"] + cantidad - 1) // cantidad, (datos["costo_unitario_cop"] * 100 + 79) // 80)


def venta(datos, tension, perdida):
    cantidad = datos["cantidad"]
    neto = datos["neto_cop"]
    costo = datos["costo_unitario_cop"] * cantidad
    objetivo = neto_objetivo(datos)
    pregunta = etapa("Al corte", "Gerencia" if perdida else "Comercial y Gerencia",
        "¿Cuándo revisarías la pérdida?" if perdida else "¿Qué precio probarías en la próxima venta?",
        f"{datos['sku']} · {cantidad} unidades. Venta neta de {pesos(neto)} y costo de {pesos(costo)}. Resultado de {pesos(neto - costo)}.",
        "El acuse deja constancia de la revisión. No modifica la factura ni autoriza cambios en precios." if perdida
        else "La factura se conserva. Un aumento puede proteger el margen de la siguiente venta y reducir la demanda.",
        opcion("cierre", "Revisar al cierre" if perdida else "Mantener el neto", "Conservas el ciclo habitual de revisión." if perdida
               else "Mantienes el volumen previsto, con el costo actualizado."),
        opcion("ahora", "Dar acuse ahora" if perdida else f"Probar {pesos(objetivo)} por unidad",
               "Adelantas la revisión del informe. La pérdida sigue registrada." if perdida
               else "Ensayas un margen mínimo del 20 % después del descuento."))
    def resolver(pasos):
        if not pasos:
            return pregunta
        ahora = pasos[0] == "ahora"
        if perdida:
            horas = (1 if ahora else 8) + (3 if tension else 0)
            return desenlace("Pérdida revisada", horas <= 2,
                f"El acuse tarda {horas} h. Revisar la factura antes no recupera la pérdida registrada.",
                [("Al corte", "Se mantiene la factura original y se prepara el informe."),
                (f"+{horas} h", "Gerencia acusa recibo. Cualquier revisión de la lista necesita otro proceso.")],
                ("Resultado facturado", neto - costo, "COP"), ("Tiempo hasta el acuse", horas, "h"),
                ("Pendiente a las 2 h", int(horas > 2), "casos"))
        unidades = cantidad // 2 if ahora and tension and objetivo * cantidad > neto else cantidad
        venta_neta = objetivo * unidades if ahora else neto
        resultado = venta_neta - datos["costo_unitario_cop"] * unidades
        margen = (f"El resultado dividido por la venta neta da un margen del {resultado / venta_neta:.1%}."
                  if venta_neta else "Sin ventas no hay margen que evaluar.")
        return desenlace("Venta futura simulada" if unidades else "Sin venta futura",
            venta_neta > 0 and resultado * 5 >= venta_neta, margen,
            [("Día 1", "Gerencia valida el neto de prueba." if ahora else "Se conserva el neto anterior."),
             ("Día 7", f"Se venden {unidades} unidades por {pesos(venta_neta)} netos. La factura anterior se mantiene.")],
            ("Resultado futuro", resultado, "COP"), ("Volumen", unidades, "uds."), ("Venta neta futura", venta_neta, "COP"))
    if perdida:
        return resolver, "Acuse inmediato en 1 h o al cierre en 8 h." + (" Se agregan 3 h de espera por carga operativa." if tension else " Sin espera adicional.")
    return resolver, ("Mismo costo durante siete días. Neto unitario de prueba igual al mayor entre el vigente y costo / 0,80, redondeado hacia arriba. "
                      + ("Si sube el precio, el volumen se reduce a la mitad entera." if tension else "Se repite la cantidad de la factura."))


def proyectar(caso, investigacion, contexto, pasos):
    """Reconstruye y valida la ruta desde el origen. Solo devuelve las etapas alcanzadas."""
    if contexto not in ("base", "tension") or len(pasos) > 3:
        raise ValueError("Parámetros de proyección inválidos")
    tension = contexto == "tension"
    if caso is None:
        resolver, supuesto = retencion(tension)
    else:
        if caso.senal not in SENALES or investigacion["caso"]["id"] != caso.id:
            raise ValueError("La señal no tiene proyección")
        datos = caso.disparador.datos
        funciones = {
            "mora": lambda: cartera(datos, tension), "stock": lambda: reposicion(datos, tension),
            "descuentos": lambda: descuento(datos, tension), "fuga": lambda: pausa(investigacion, tension),
            "margen": lambda: venta(datos, tension, False), "bajo-costo": lambda: venta(datos, tension, True),
        }
        resolver, supuesto = funciones[caso.flujo]()
    ruta = ()
    historial = []
    estado = resolver(ruta)
    for clave in pasos:
        elegida = next((o for o in estado.get("opciones", ()) if o["id"] == clave), None)
        if not elegida:
            raise ValueError("La ruta no corresponde al estado")
        historial.append({**estado, "elegida": elegida})
        ruta += (clave,)
        estado = resolver(ruta)
    salida = {"version": 1, "contexto": contexto, "supuesto": supuesto, "historial": historial,
              "meta": METAS[caso.flujo if caso else "guia"],
              "investigacion": investigacion, "efectos": []}
    if "opciones" in estado:
        return {**salida, "etapa": estado}
    def alternativas(prefijo, nombres):
        nodo = resolver(prefijo)
        if "opciones" not in nodo:
            return [{"ruta": prefijo, "nombre": " · ".join(nombres), **nodo}]
        return [resultado for o in nodo["opciones"]
                for resultado in alternativas((*prefijo, o["id"]), (*nombres, o["titulo"]))]
    return {**salida, "ruta": ruta, "resultado": estado, "alternativas": alternativas((), ())}
