"""Operación manual de retención con reloj, evidencia y autoridades de demo."""

from datetime import date, datetime, timedelta
from hashlib import sha256
from typing import Annotated

from fastapi import APIRouter, HTTPException, Path

from contratos.api import Error
from contratos.cotizaciones import DatosCotizacion
from contratos.quiebre_simulado import (
    AccionPedidoQuiebre, AvanceQuiebre, ComandoQuiebre, CorregirRecepcionQuiebre,
    ResponderReprogramacionQuiebre, RutaId,
)
from contratos.retencion_simulada import (
    CasoRetencion, ComandoRetencion, ConstanciaFinancieraRetencion, DetalleRetencion, EntradaRetencion,
    EscalamientoRetencion, OfertaRetencion, RecompraRetencion, VarianteRetencion,
)
from datos.churn_simulado import evaluar_cadencia_semanal
from datos.cotizaciones import evaluar_cotizacion
from datos.quiebre_simulado import FIN as FIN_QUIEBRE, HORA_ESCENARIO, instante
from datos.retencion_simulada import (
    COSTO_COP, FACTURA_ID, INICIO_RETENCION, LISTA_COP, PAGO_ID, PEDIDO_ID, RESPUESTA_CARTERA,
    SALDO_INICIAL_COP, VENTANA_ORIGINAL, VENTANA_RECUPERACION, condicion_al_corte, fecha_pago, hitos,
)
from plataforma.almacen import Almacen
from plataforma.quiebre_simulado import SimulacionQuiebre, conflicto, nuevo_caso

ROLES = {
    "registrar_necesidad": "cliente",
    "acordar_ventana": "cliente",
    "aceptar_cotizacion": "cliente",
    "rechazar_cotizacion": "cliente",
    "resolver_revision": "supervisor_comercial",
    "tratar_envio_observado": "supervisor_comercial",
    "escalar_bloqueo": "cartera",
    "levantar_bloqueo": "direccion_financiera",
}


class SimulacionRetencion:
    def __init__(self, almacen: Almacen):
        self.almacen = almacen
        self.quiebre = SimulacionQuiebre(almacen, self._registrar_abastecimiento)

    def _registrar_abastecimiento(self, caso_id: str, tipo: str, datos: dict) -> None:
        if tipo != "reloj_avanzado":
            self.almacen.registrar(f"retencion_abastecimiento_{tipo}", f"RETENCION-SIM-{caso_id}", datos)

    def registrar(self, caso: CasoRetencion, tipo: str, datos: dict) -> None:
        self.almacen.registrar(f"retencion_simulada_{tipo}", f"RETENCION-SIM-{caso.id}", {
            "fecha_registro": caso.reloj.isoformat(), **datos,
        })

    def obtener(self, caso_id: str) -> CasoRetencion:
        caso = self.almacen.casos_retencion_simulada.get(caso_id)
        if caso is None:
            raise HTTPException(404, ("caso_no_encontrado", "Abra primero una corrida de retención"))
        return caso

    def abrir(self, caso_id: str, variante: VarianteRetencion) -> CasoRetencion:
        caso = self.almacen.casos_retencion_simulada.get(caso_id)
        if caso is not None:
            if caso.variante != variante:
                raise conflicto("variante_distinta", "Use otro identificador para una variante distinta")
            return caso
        cliente = "FERRETERIA-NORTE"
        senal = evaluar_cadencia_semanal(cliente, date(2026, 6, 2), INICIO_RETENCION.date(), "PEDIDOS-RET-01")
        if senal is None:
            raise conflicto("sin_senal", "El historial no alcanza el umbral de ausencia")
        caso = CasoRetencion(id=caso_id, variante=variante, reloj=INICIO_RETENCION, cliente_id=cliente,
                             senal=senal, ventana=VENTANA_ORIGINAL,
                             descuento_solicitado_pct=11 if variante == "revision_tardia" else 5)
        self.almacen.casos_retencion_simulada[caso_id] = caso
        self.registrar(caso, "abierta", {"fuente": "historial_pedidos", "cliente_id": caso.cliente_id,
                                        "variante": variante, "escenario_version": caso.escenario_version,
                                        "senal": senal.model_dump(mode="json")})
        return caso

    def _acreditar_cartera(self, caso: CasoRetencion, fuente: str, referencia: str, efectiva: date) -> None:
        evaluacion = condicion_al_corte(caso)
        constancia = ConstanciaFinancieraRetencion(referencia=referencia, efectiva_en=efectiva,
                                                   conocida_en=caso.reloj, evaluacion=evaluacion)
        caso.cartera.append(constancia)
        self.registrar(caso, "constancia_cartera", {"fuente": fuente, **constancia.model_dump(mode="json")})
        if evaluacion.condicion == "despacho_bloqueado" and caso.bloqueo_aplicado_en is None:
            caso.bloqueo_aplicado_en = caso.reloj
            self.registrar(caso, "bloqueo_aplicado", {"referencia": referencia, "dias": evaluacion.dias_vencidos})

    def _necesidad(self, caso: CasoRetencion, motivo: str) -> dict:
        caso.necesidad_conocida_en = caso.reloj
        caso.necesidad = motivo
        return {"fuente": "cliente", "referencia": "SOL-RET-01", "cantidad": 20,
                "descuento_solicitado_pct": caso.descuento_solicitado_pct,
                "ventana": caso.ventana.model_dump(mode="json")}

    def _hito(self, caso: CasoRetencion, hito: str) -> None:
        match hito:
            case "oc_retrasada":
                variante = "perdida_ventana" if caso.variante == "ruta_perdida" else "normal"
                caso.abastecimiento = nuevo_caso(caso.id, variante)
                self.registrar(caso, hito, {"fuente": "compras", "referencia": caso.abastecimiento.oc_id,
                                            "politica_ids": list(caso.abastecimiento.politica_ids)})
            case "necesidad_entrante":
                evidencia = self._necesidad(caso, "Solicita 20 unidades de SKU-01 para la mañana del D3")
                self.registrar(caso, hito, evidencia)
            case "cartera_acreditada" | "corte_financiero":
                self._acreditar_cartera(caso, "cartera", FACTURA_ID, caso.reloj.date())
            case "pago_informado":
                caso.pago_informado_en = caso.reloj
                self.registrar(caso, hito, {"fuente": "cliente", "referencia": PAGO_ID,
                                            "factura_id": FACTURA_ID, "importe_cop": SALDO_INICIAL_COP,
                                            "fecha_efectiva": fecha_pago(caso).isoformat()})
            case "pago_verificado":
                caso.pago_verificado_en = caso.reloj
                self._acreditar_cartera(caso, "cartera", PAGO_ID, fecha_pago(caso))
            case "stock_corregido":
                recepcion = caso.abastecimiento.recepciones.get("REC-ALT-01") if caso.abastecimiento else None
                if recepcion is not None and recepcion.habilitadas != 6:
                    self.quiebre.procesar(caso.abastecimiento, CorregirRecepcionQuiebre(
                        accion="corregir_recepcion", id_evento="_hito_stock", rol="bodega", usuario="bodega.demo",
                        motivo="Conteo de control del alterno", recepcion_id="REC-ALT-01", habilitadas=6,
                    ))
                elif recepcion is not None:
                    self.registrar(caso, "stock_corroborado", {
                        "fuente": "bodega", "referencia": recepcion.id, "habilitadas": 6,
                    })

    def avanzar(self, caso: CasoRetencion, hasta: datetime) -> None:
        hasta = hasta.astimezone(HORA_ESCENARIO)
        if hasta < caso.reloj:
            raise conflicto("fuera_de_rango", "El reloj de la corrida solo puede avanzar")
        desde = caso.reloj
        if desde == hasta:
            return
        for momento, hito in hitos(caso.variante):
            if desde < momento <= hasta:
                self._avanzar_abastecimiento(caso, momento)
                caso.reloj = momento
                self._hito(caso, hito)
        self._avanzar_abastecimiento(caso, hasta)
        caso.reloj = hasta
        self.registrar(caso, "reloj_avanzado", {"desde": desde.isoformat(), "etapa": caso.etapa})

    def _avanzar_abastecimiento(self, caso: CasoRetencion, hasta: datetime) -> None:
        if caso.abastecimiento is not None:
            self.quiebre.avanzar(caso.abastecimiento, min(hasta, FIN_QUIEBRE))

    def _pedido(self, caso: CasoRetencion):
        return caso.abastecimiento.pedidos[PEDIDO_ID] if caso.abastecimiento else None

    def _exigir_activo(self, caso: CasoRetencion) -> None:
        if caso.seguimiento != "activo" or caso.recompra:
            raise conflicto("seguimiento_no_activo", "La operación requiere seguimiento comercial activo")

    def _exigir_previo_al_compromiso(self, caso: CasoRetencion) -> None:
        self._exigir_activo(caso)
        pedido = self._pedido(caso)
        if pedido is not None and pedido.compromisos:
            raise conflicto("pedido_ya_comprometido", "Gestione el compromiso mediante la operación de entrega")

    def _seguimiento(self, caso: CasoRetencion, evento) -> dict:
        pedido = self._pedido(caso)
        if caso.seguimiento == "cerrado" or caso.recompra or (pedido is not None and pedido.compromisos):
            raise conflicto("seguimiento_no_revisable", "El seguimiento terminó o tiene un compromiso que gestionar")
        if evento.accion == "observar":
            self._exigir_activo(caso)
            try:
                caso.revisar_en = caso.reloj + timedelta(days=7)
            except OverflowError as exc:
                raise conflicto("fuera_de_rango", "El reloj debe admitir una revisión en siete días") from exc
            caso.seguimiento = "en_observacion"
        elif evento.accion == "retomar":
            if caso.seguimiento != "en_observacion":
                raise conflicto("sin_observacion", "La reanudación requiere una observación activa")
            novedades = [caso.necesidad_conocida_en, *(c.conocida_en for c in caso.cartera)]
            if caso.abastecimiento is not None:
                novedades.extend(r.fecha_registro for r in caso.abastecimiento.recepciones.values())
            if caso.reloj < caso.revisar_en and not any(
                n is not None and n > caso.decision_seguimiento_en for n in novedades
            ):
                raise conflicto("revision_aun_no_disponible", "Espere la revisión o aporte una novedad relevante")
            caso.seguimiento = "activo"
            caso.revisar_en = None
        else:
            caso.seguimiento = "cerrado"
            caso.revisar_en = None
        caso.decision_seguimiento_en = caso.reloj
        caso.responsable_seguimiento = evento.usuario
        caso.motivo_seguimiento = evento.motivo
        return {"seguimiento": caso.seguimiento,
                "revisar_en": caso.revisar_en.isoformat() if caso.revisar_en else None}

    def _condicion_vigente(self, caso: CasoRetencion, oferta: OfertaRetencion, *, confirmar: bool
                           ) -> ConstanciaFinancieraRetencion:
        if not caso.cartera or caso.cartera[-1].evaluacion.condicion == "indeterminada":
            raise conflicto("cartera_pendiente", "Falta acreditar una condición de pago vigente")
        constancia = caso.cartera[-1]
        condicion = constancia.evaluacion
        en_bloqueo = caso.bloqueo_aplicado_en is not None and caso.bloqueo_levantado_en is None
        if confirmar and (en_bloqueo or condicion.condicion == "despacho_bloqueado"):
            raise conflicto("revision_despacho", "Dirección Financiera debe resolver el bloqueo de despacho")
        if oferta.forma_pago == "credito":
            if condicion.condicion in ("solo_contado", "despacho_bloqueado"):
                raise conflicto("solo_contado", "La condición de pago no permite emitir ni confirmar a crédito")
            if condicion.saldo_abierto_cop + oferta.total_con_iva_cop > condicion.cupo_cop:
                raise conflicto("cupo_excedido", "El saldo abierto más el pedido supera el cupo autorizado")
        return constancia

    def _oferta(self, caso: CasoRetencion, version: int, *, historica: bool = False) -> OfertaRetencion:
        if not 1 <= version <= len(caso.ofertas):
            raise conflicto("version_no_encontrada", "Seleccione una versión que exista en la corrida")
        if not historica and version != len(caso.ofertas):
            raise conflicto("version_obsoleta", "Revise la versión vigente de la cotización")
        return caso.ofertas[version - 1]

    def _preparar(self, caso: CasoRetencion, evento) -> dict:
        self._exigir_previo_al_compromiso(caso)
        if not caso.necesidad_conocida_en or caso.reloj >= caso.ventana.cotizar_antes_de:
            raise conflicto("sin_ventana_de_cotizacion", "Se requiere necesidad confirmada y ventana vigente")
        version_actual = len(caso.ofertas)
        if (evento.version_anterior or 0) != version_actual:
            raise conflicto("version_obsoleta", "Identifique la versión previa para preparar el cambio")
        if version_actual:
            caso.ofertas[-1].sustituida_en = caso.reloj
        neto = LISTA_COP * (100 - evento.descuento_pct) // 100
        oferta = OfertaRetencion(
            version=version_actual + 1, preparada_en=caso.reloj, preparada_por=evento.usuario,
            forma_pago=evento.forma_pago, descuento_pct=evento.descuento_pct, lista_cop=LISTA_COP,
            neto_cop=neto, costo_cop=COSTO_COP, total_con_iva_cop=neto * 119 // 100, ventana=caso.ventana,
        )
        caso.ofertas.append(oferta)
        return {"oferta": oferta.model_dump(mode="json")}

    def _evaluar_oferta(self, oferta: OfertaRetencion, fecha: date, autorizada: bool | None, *,
                       observada: bool = False):
        datos = DatosCotizacion(segmento="Minoristas", lista_cop=oferta.lista_cop,
                                neto_cop=oferta.neto_cop, costo_cop=oferta.costo_cop)
        return evaluar_cotizacion(datos, fecha, autorizada, observada=observada)

    def _resolver_revision(self, caso: CasoRetencion, oferta: OfertaRetencion, evento) -> dict:
        if oferta.revision != "pendiente" or oferta.enviada_en:
            raise conflicto("sin_revision_pendiente", "Seleccione una solicitud de revisión pendiente")
        if evento.usuario == oferta.preparada_por:
            raise HTTPException(403, ("autoaprobacion", "La revisión debe resolverla otro usuario"))
        if caso.variante == "revision_tardia" and caso.reloj < instante(2, 11, 5):
            raise conflicto("supervisor_no_disponible", "El Supervisor está disponible desde las 11:05 del D2")
        if evento.decision == "autorizar":
            evaluacion = self._evaluar_oferta(oferta, caso.reloj.date(), True)
            if evaluacion.resultado != "cumple":
                raise conflicto("fuera_de_delegacion", evaluacion.motivo)
        oferta.revision = {"autorizar": "autorizada", "pedir_ajuste": "devuelta", "rechazar": "rechazada"}[evento.decision]
        oferta.revision_en = caso.reloj
        oferta.revision_por = evento.usuario
        return {"revision": oferta.revision}

    def _emitir(self, caso: CasoRetencion, oferta: OfertaRetencion) -> dict:
        if oferta.enviada_en or caso.reloj >= oferta.ventana.cotizar_antes_de:
            raise conflicto("emision_fuera_de_ventana", "La versión ya salió o venció su plazo de emisión")
        constancia = self._condicion_vigente(caso, oferta, confirmar=False)
        evaluacion = self._evaluar_oferta(oferta, caso.reloj.date(), oferta.revision == "autorizada")
        if evaluacion.resultado != "cumple" or oferta.revision not in ("sin_solicitud", "autorizada"):
            raise conflicto("cotizacion_no_autorizada", evaluacion.motivo if evaluacion.resultado != "cumple"
                            else "Resuelva la revisión de esta versión antes de emitir")
        oferta.evidencia_emision = constancia
        oferta.evaluacion_emision = evaluacion
        oferta.enviada_en = caso.reloj
        return {"entrega_sujeta_a_confirmacion": True, "evaluacion": evaluacion.model_dump(mode="json"),
                "cartera": constancia.model_dump(mode="json"), "ventana": oferta.ventana.model_dump(mode="json")}

    def _confirmar(self, caso: CasoRetencion, oferta: OfertaRetencion, evento) -> dict:
        if (oferta.aceptada_en is None or oferta.incidencia_emision or oferta.confirmada_en
                or caso.reloj >= oferta.ventana.confirmar_antes_de):
            raise conflicto("sin_aceptacion_vigente", "Se requiere una cotización aceptada y vigente")
        constancia = self._condicion_vigente(caso, oferta, confirmar=True)
        pedido = self._pedido(caso)
        if pedido is None:
            raise conflicto("sin_abastecimiento", "Faltan la asignación y la ruta")
        ruta_id: RutaId = "ruta_original" if oferta.ventana == VENTANA_ORIGINAL else "ruta_recuperacion"
        if pedido.ruta_validada != ruta_id or pedido.compromisos:
            raise conflicto("falta_ruta_validada", "Logística debe validar la ruta de la ventana aceptada")
        # La fecha original se conserva como referencia de puntualidad. Una cotización de recuperación
        # ya incluye la nueva fecha aceptada por el cliente.
        abastecimiento = caso.abastecimiento
        if ruta_id == "ruta_recuperacion":
            self.quiebre.procesar(abastecimiento, AccionPedidoQuiebre(
                accion="proponer_reprogramacion", id_evento=f"_propuesta_{oferta.version}", rol="comercial",
                usuario=evento.usuario, motivo=evento.motivo, pedido_id=PEDIDO_ID,
            ))
            self.quiebre.procesar(abastecimiento, ResponderReprogramacionQuiebre(
                accion="aceptar_reprogramacion", id_evento=evento.id_evento, rol="cliente",
                usuario=oferta.aceptada_por, motivo="Constancia de aceptación de la ventana en la cotización",
                pedido_id=PEDIDO_ID, propuesta_id=f"_propuesta_{oferta.version}",
            ))
        else:
            self.quiebre.procesar(abastecimiento, AccionPedidoQuiebre(
                accion="comprometer", id_evento=evento.id_evento, rol="comercial",
                usuario=evento.usuario, motivo=evento.motivo, pedido_id=PEDIDO_ID,
            ))
        oferta.confirmada_en = caso.reloj
        oferta.evidencia_confirmacion = constancia
        return {"pedido_id": PEDIDO_ID, "cartera": constancia.model_dump(mode="json"),
                "compromiso": pedido.compromisos[-1].model_dump(mode="json")}

    def _envio_observado(self, caso: CasoRetencion, oferta: OfertaRetencion, evento) -> dict:
        if not oferta.preparada_en <= evento.enviado_en <= caso.reloj:
            raise conflicto("fecha_invalida", "El envío observado debe estar fechado entre preparación y registro")
        if oferta.enviada_en:
            raise conflicto("ya_enviada", "Esta versión ya tiene un envío registrado")
        fecha = evento.enviado_en.astimezone(HORA_ESCENARIO)
        autorizada = oferta.revision == "autorizada" and oferta.revision_en <= fecha
        evaluacion = self._evaluar_oferta(oferta, fecha.date(), autorizada, observada=True)
        cartera = next((c for c in reversed(caso.cartera) if c.conocida_en <= fecha), None)
        oferta.enviada_en = fecha
        oferta.evaluacion_emision = evaluacion
        oferta.evidencia_emision = cartera
        oferta.envio_observado = True
        if evaluacion.resultado != "cumple":
            oferta.incidencia_emision = evaluacion.motivo
        elif cartera is None or cartera.evaluacion.condicion == "indeterminada" or (
            oferta.forma_pago == "credito" and (
                cartera.evaluacion.condicion != "sin_restriccion_por_mora"
                or cartera.evaluacion.saldo_abierto_cop + oferta.total_con_iva_cop > cartera.evaluacion.cupo_cop
            )
        ):
            oferta.incidencia_emision = "Falta respaldo financiero compatible con los términos al envío"
        elif fecha >= oferta.ventana.cotizar_antes_de:
            oferta.incidencia_emision = "Envío fuera de la ventana acordada"
        return {"fecha_efectiva": fecha.isoformat(), "incidencia": oferta.incidencia_emision}

    def _actuar_oferta(self, caso: CasoRetencion, evento) -> dict:
        historica = evento.accion in ("registrar_envio_observado", "tratar_envio_observado")
        if not historica:
            self._exigir_previo_al_compromiso(caso)
        oferta = self._oferta(caso, evento.version, historica=historica)
        if not historica and oferta.ventana != caso.ventana:
            raise conflicto("ventana_obsoleta", "La cotización pertenece a una ventana que el cliente sustituyó")
        efecto = {}
        match evento.accion:
            case "solicitar_revision":
                if oferta.revision != "sin_solicitud" or oferta.enviada_en:
                    raise conflicto("revision_no_disponible", "Prepare una nueva versión editable para solicitar revisión")
                oferta.revision = "pendiente"
            case "resolver_revision":
                efecto = self._resolver_revision(caso, oferta, evento)
            case "emitir_cotizacion":
                efecto = self._emitir(caso, oferta)
            case "registrar_envio_observado":
                efecto = self._envio_observado(caso, oferta, evento)
            case "tratar_envio_observado":
                if not oferta.incidencia_emision or oferta.tratamiento_envio:
                    raise conflicto("sin_envio_en_revision", "La versión requiere una incidencia de envío pendiente")
                oferta.tratamiento_envio = evento.decision
                efecto = {"tratamiento": evento.decision}
            case "aceptar_cotizacion" | "rechazar_cotizacion":
                if (not oferta.enviada_en or oferta.aceptada_en or oferta.rechazada_en
                        or caso.reloj > oferta.ventana.aceptar_antes_de):
                    raise conflicto("cotizacion_no_vigente", "Seleccione una versión enviada pendiente de respuesta")
                if evento.accion == "aceptar_cotizacion":
                    oferta.aceptada_en = caso.reloj
                    oferta.aceptada_por = evento.usuario
                else:
                    oferta.rechazada_en = caso.reloj
            case "confirmar_pedido":
                efecto = self._confirmar(caso, oferta, evento)
        return {"version": oferta.version, **efecto}

    def _escalamiento(self, caso: CasoRetencion, evento) -> dict:
        if evento.accion == "acusar_escalamiento":
            escalamiento = caso.escalamientos.get(evento.escalamiento_id)
            if escalamiento is None or escalamiento.acusado_en:
                raise conflicto("sin_escalamiento_pendiente", "Seleccione un escalamiento pendiente de acuse")
            if evento.rol != escalamiento.destinatario:
                raise HTTPException(403, ("rol_no_autorizado", f"El acuse corresponde a {escalamiento.destinatario}"))
            escalamiento.acusado_en = caso.reloj
            escalamiento.acusado_por = evento.usuario
        else:
            if evento.accion == "escalar_cartera":
                self._exigir_activo(caso)
                if caso.reloj < RESPUESTA_CARTERA or caso.cartera:
                    raise conflicto("sin_respuesta_vencida", "La consulta financiera aún está a tiempo o ya fue acreditada")
                destinatario = "cartera"
            else:
                if not caso.bloqueo_aplicado_en or caso.bloqueo_levantado_en:
                    raise conflicto("sin_bloqueo", "Se requiere un bloqueo de despacho aplicado")
                destinatario = "direccion_financiera"
            if any(e.destinatario == destinatario for e in caso.escalamientos.values()):
                raise conflicto("ya_escalado", "La derivación ya está registrada")
            escalamiento = EscalamientoRetencion(id=evento.id_evento, destinatario=destinatario,
                                                  registrado_en=caso.reloj)
            caso.escalamientos[escalamiento.id] = escalamiento
        return {"escalamiento": escalamiento.model_dump(mode="json")}

    def _actuar(self, caso: CasoRetencion, evento: ComandoRetencion) -> dict:
        esperado = ROLES.get(evento.accion, "comercial")
        if evento.accion != "acusar_escalamiento" and evento.rol != esperado:
            raise HTTPException(403, ("rol_no_autorizado", f"Esta operación corresponde a {esperado}"))
        match evento.accion:
            case "observar" | "retomar" | "cerrar_seguimiento":
                return self._seguimiento(caso, evento)
            case "contactar_cliente":
                self._exigir_previo_al_compromiso(caso)
                if caso.contacto_en:
                    raise conflicto("contacto_registrado", "El intento diagnóstico ya quedó registrado")
                caso.contacto_en = caso.reloj
            case "registrar_necesidad":
                self._exigir_previo_al_compromiso(caso)
                if not caso.contacto_en or caso.necesidad_conocida_en:
                    raise conflicto("sin_respuesta_pendiente", "Se requiere un contacto abierto sin respuesta previa")
                return self._necesidad(caso, evento.motivo)
            case "acordar_ventana":
                self._exigir_previo_al_compromiso(caso)
                if (not caso.necesidad_conocida_en or caso.reloj < VENTANA_ORIGINAL.cotizar_antes_de
                        or caso.reloj >= VENTANA_RECUPERACION.cotizar_antes_de or caso.ventana != VENTANA_ORIGINAL):
                    raise conflicto("ventana_no_disponible", "La oportunidad requiere una nueva ventana antes de su cierre")
                caso.ventana = VENTANA_RECUPERACION
                return {"ventana": caso.ventana.model_dump(mode="json")}
            case "actualizar_cliente":
                pedido = self._pedido(caso)
                if pedido is None or pedido.estado not in ("en_revision", "incidencia_entrega"):
                    self._exigir_activo(caso)
                return {"etapa": caso.etapa}
            case "solicitar_evidencia":
                self._exigir_activo(caso)
                return {"destinatario": evento.area}
            case "escalar_cartera" | "escalar_bloqueo" | "acusar_escalamiento":
                return self._escalamiento(caso, evento)
            case "levantar_bloqueo":
                if (not caso.bloqueo_aplicado_en or caso.bloqueo_levantado_en or not caso.pago_verificado_en
                        or not any(e.destinatario == "direccion_financiera" for e in caso.escalamientos.values())
                        or caso.cartera[-1].evaluacion.condicion != "sin_restriccion_por_mora"):
                    raise conflicto("bloqueo_no_resuelto", "Se requiere derivación financiera y verificación del saneamiento")
                caso.bloqueo_levantado_en = caso.reloj
                return {"referencia": PAGO_ID, "bloqueo_levantado_en": caso.reloj.isoformat()}
            case "registrar_recompra":
                pedido = self._pedido(caso)
                if caso.recompra or (evento.pedido_id == PEDIDO_ID and (pedido is None or pedido.entrega_en is None)):
                    raise conflicto("recompra_no_acreditada", "Se requiere un pedido nuevo respaldado en el historial")
                caso.recompra = RecompraRetencion(pedido_id=evento.pedido_id, referencia=evento.referencia,
                                                  conocida_en=caso.reloj)
                caso.seguimiento = "cerrado"
                caso.revisar_en = None
                return caso.recompra.model_dump(mode="json")
            case "preparar_oferta":
                return self._preparar(caso, evento)
            case _:
                return self._actuar_oferta(caso, evento)
        return {}

    def _operar_abastecimiento(self, caso: CasoRetencion, evento: ComandoQuiebre) -> None:
        abastecimiento = caso.abastecimiento
        if abastecimiento is None or caso.reloj > FIN_QUIEBRE:
            raise conflicto("fuera_de_operacion", "Consulte la ventana operativa de esta corrida")
        if getattr(evento, "pedido_id", PEDIDO_ID) != PEDIDO_ID or evento.accion == "comprometer":
            raise conflicto("operacion_fuera_de_alcance", "Confirme el pedido de retención desde su cotización")
        pedido = abastecimiento.pedidos[PEDIDO_ID]
        if evento.accion == "escalar_sobrecosto":
            self._exigir_activo(caso)
            if not caso.necesidad_conocida_en:
                raise conflicto("necesidad_no_acreditada", "Confirme primero la necesidad del cliente")
        if evento.accion in ("proponer_reprogramacion", "aceptar_reprogramacion", "rechazar_reprogramacion"):
            oferta = next((o for o in caso.ofertas if o.confirmada_en), None)
            if oferta is None:
                raise conflicto("sin_compromiso", "Para una primera entrega en otra ventana, emita una nueva cotización")
            if evento.accion != "rechazar_reprogramacion":
                self._condicion_vigente(caso, oferta, confirmar=True)
        if evento.accion == "despachar" and (caso.bloqueo_aplicado_en and not caso.bloqueo_levantado_en):
            raise conflicto("revision_despacho", "Dirección Financiera debe resolver el bloqueo de despacho")
        if evento.accion == "validar_ruta" and not caso.necesidad_conocida_en:
            raise conflicto("necesidad_no_acreditada", "Confirme primero la necesidad del cliente")
        if evento.accion == "escalar_compromiso" and pedido.estado == "en_seguimiento":
            if caso.reloj < caso.ventana.cotizar_antes_de or not caso.necesidad_conocida_en:
                raise conflicto("sin_revision", "El pedido aún no requiere revisar la ventana comprometida")
        self.quiebre.procesar(abastecimiento, evento)

    def procesar(self, caso: CasoRetencion, evento: ComandoRetencion | ComandoQuiebre) -> None:
        if evento.id_evento.startswith("_"):
            raise conflicto("identificador_reservado", "El identificador debe empezar con una letra o un número")
        huella = sha256(evento.model_dump_json().encode()).hexdigest()
        previa = caso.huellas_comandos.get(evento.id_evento)
        if previa is not None:
            if previa != huella:
                raise conflicto("identidad_en_conflicto", "El identificador ya corresponde a otro evento")
            return
        if isinstance(evento, EntradaRetencion):
            efecto = self._actuar(caso, evento)
            self.registrar(caso, evento.accion, {**evento.model_dump(mode="json"), "etapa": caso.etapa, **efecto})
        else:
            self._operar_abastecimiento(caso, evento)
        caso.huellas_comandos[evento.id_evento] = huella


CasoId = Annotated[str, Path(min_length=1, max_length=64, pattern=r"^[a-zA-Z0-9_-]+$")]


def crear_router(almacen: Almacen) -> APIRouter:
    router = APIRouter(prefix="/simulacion/retencion", tags=["Simulación de retención integrada"],
                       responses={codigo: {"model": Error} for codigo in (403, 404, 409, 422)})
    simulacion = SimulacionRetencion(almacen)

    @router.post("/{caso_id}/abrir", response_model=DetalleRetencion)
    def abrir_retencion(caso_id: CasoId, variante: VarianteRetencion = "normal"):
        """Abra el episodio de ausencia en el primer día por encima del umbral."""
        with almacen.transaccion():
            return simulacion.abrir(caso_id, variante).model_copy(deep=True)

    @router.get("/{caso_id}", response_model=DetalleRetencion)
    def detalle_retencion(caso_id: CasoId):
        """Consulte el caso y lo acreditado por cada área al reloj de la corrida."""
        with almacen.transaccion():
            return simulacion.obtener(caso_id).model_copy(deep=True)

    @router.post("/{caso_id}/avanzar", response_model=DetalleRetencion)
    def avanzar_retencion(caso_id: CasoId, entrada: AvanceQuiebre):
        """Avance el reloj y entregue los hechos del guion que se conocen hasta ese instante."""
        with almacen.transaccion():
            caso = simulacion.obtener(caso_id)
            simulacion.avanzar(caso, entrada.hasta)
            return caso.model_copy(deep=True)

    @router.post("/{caso_id}/eventos", response_model=DetalleRetencion)
    def evento_retencion(caso_id: CasoId, evento: ComandoRetencion):
        """Registre decisiones, cotizaciones, aceptaciones y seguimiento por sus responsables."""
        with almacen.transaccion():
            caso = simulacion.obtener(caso_id)
            simulacion.procesar(caso, evento)
            return caso.model_copy(deep=True)

    @router.post("/{caso_id}/abastecimiento/eventos", response_model=DetalleRetencion)
    def evento_abastecimiento_retencion(caso_id: CasoId, evento: ComandoQuiebre):
        """Registre los relevos de Compras, Bodega, Logística y Gerencia dentro de la corrida."""
        with almacen.transaccion():
            caso = simulacion.obtener(caso_id)
            simulacion.procesar(caso, evento)
            return caso.model_copy(deep=True)

    return router
