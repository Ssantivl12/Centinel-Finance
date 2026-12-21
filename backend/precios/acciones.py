"""Catálogo de acciones del dominio, alternativas con impacto calculado por Python y guardrails.

El Estratega (LLM) solo ordena y redacta sobre estas alternativas; nunca crea una ni pone un monto.
Las acciones se ejecutan en borrador (sandbox) tras la aprobación humana: ver precios/ejecutor.py.
"""

from __future__ import annotations

from dataclasses import dataclass

from contratos.alerta import Alerta, TipoAlerta, TipoEntidad
from contratos.paquete import Alternativa, ImpactoEsperado
from precios import config, modelo
from precios.consultas import Registro


@dataclass(frozen=True)
class Accion:
    accion_id: str
    tipos: tuple[TipoAlerta, ...]
    permitida_por: str
    responsable: str
    herramienta: str
    idempotente: bool = True


_PRECIO = (TipoAlerta.alza_costo_sin_ajuste, TipoAlerta.margen_erosion)
CATALOGO = {a.accion_id: a for a in [
    Accion("ajuste_precio_borrador", _PRECIO, "OPE-POL-007 sección 4: revisar el precio si el costo sube más de 5%",
           "Gerencia Comercial", "precio_lista_borrador"),
    Accion("trasladar_alza_precio", _PRECIO, "OPE-POL-007 sección 4: precios alineados con los costos",
           "Gerencia Comercial", "precio_lista_borrador"),
    Accion("renegociar_proveedor", _PRECIO, "OPE-POL-007 secciones 3 y 4: gestión con el proveedor o alterno",
           "Compras", "tarea"),
    Accion("fijar_descuento_maximo_sku", _PRECIO + (TipoAlerta.venta_bajo_costo,),
           "OPE-POL-007 sección 4 (margen mínimo) y COM-POL-002 sección 2 (topes)", "Gerencia Comercial",
           "descuento_maximo_borrador"),
    Accion("retiro_facultad_cotizar", (TipoAlerta.descuento_fuera_politica,),
           "COM-POL-002 sección 5: dos semanas consecutivas fuera de política", "Control Comercial", "revision_vendedor"),
    Accion("bloqueo_descuento_sobre_tope", (TipoAlerta.descuento_fuera_politica,),
           "COM-POL-002 secciones 2 y 3: tope por segmento salvo aprobación especial", "Control Comercial",
           "regla_cotizador"),
    Accion("correccion_precio_mal_cargado", (TipoAlerta.precio_fuera_lista,),
           "OPE-POL-007 sección 4 y COM-POL-002 sección 4: no vender bajo costo", "Gerencia Comercial", "tarea"),
    Accion("revision_ventas_bajo_costo", (TipoAlerta.precio_fuera_lista, TipoAlerta.venta_bajo_costo),
           "COM-POL-002 sección 4: venta bajo costo requiere aprobación escrita de Gerencia General",
           "Gerencia General", "tarea"),
]}


def _alt(accion_id: str, descripcion: str, parametros: dict, monto: int, formula: str, supuestos: list[str],
         query_ids: list[str], riesgos: list[str] | None = None) -> Alternativa:
    a = CATALOGO[accion_id]
    return Alternativa(accion_id=accion_id, descripcion=descripcion, parametros=parametros,
                       impacto_esperado=ImpactoEsperado(monto_cop=max(int(monto), 0), formula_id=formula,
                                                        supuestos=supuestos, query_ids=list(dict.fromkeys(query_ids))),
                       permitida_por=a.permitida_por, responsable=a.responsable, riesgos=riesgos or [])


def _cop(x: float) -> str:
    return "$" + f"{round(x):,}".replace(",", ".")


def _pct(x: float) -> str:
    return f"{round(x, 2):g}".replace(".", ",") + "%"


def skus_de_la_alerta(reg: Registro, alerta: Alerta) -> list[str]:
    corte = alerta.fecha_simulada
    if alerta.entidad.tipo_entidad == TipoEntidad.proveedor:
        filas = reg.ejecutar("alza_costo_sin_ajuste", corte, umbral=config.UMBRAL_ALZA_COSTO,
                             proveedor_id=alerta.entidad.entidad_id).filas
        return [f["sku"] for f in filas]
    if alerta.entidad.tipo_entidad == TipoEntidad.sku:
        return [alerta.entidad.entidad_id]
    return []


def simulacion_precios(reg: Registro, alerta: Alerta, restricciones: dict | None = None) -> dict:
    """Corre el modelo para cada SKU de la alerta y registra la tabla de opciones como cálculo citable."""
    r = restricciones or {}
    alza = r.get("alza_maxima_pct")
    corte = alerta.fecha_simulada
    sims = [modelo.proponer_precio(reg, s, corte, alza_maxima=alza / 100 if alza is not None else None,
                                   margen_objetivo=r.get("margen_objetivo_pct")) for s in skus_de_la_alerta(reg, alerta)]
    columnas = ["sku", "opcion", "precio_lista", "cambio_precio_pct", "margen_esperado_pct", "cambio_unidades_pct",
                "utilidad_bruta_mes_cop", "diferencia_utilidad_vs_mantener_cop", "diferencia_minima_cop",
                "diferencia_maxima_cop", "descuento_maximo_pct", "precio_neto_piso", "elasticidad"]
    filas = []
    for s in sims:
        for o in s["opciones"].values():
            dmax = min(v["descuento_maximo_pct"] for v in o["control_descuentos"]["por_segmento"].values())
            filas.append([s["sku"], o["opcion"], o["precio_lista"], o["cambio_precio_pct"], o["margen_esperado_pct"],
                          o["cambio_unidades_pct"], o["utilidad_bruta_mes_cop"], o["diferencia_utilidad_vs_mantener_cop"],
                          *o["diferencia_utilidad_rango_cop"], dmax, o["control_descuentos"]["precio_neto_piso"], s["elasticidad"]["usada"]])
    entradas = sorted({q for s in sims for q in s["query_ids"]})
    consulta = reg.registrar_calculo(
        "simulacion_precio", corte, {"alert_id": alerta.alert_id, **{k: v for k, v in r.items() if v is not None},
                                     "consultas_de_entrada": entradas},
        columnas, filas, modelo.FORMULA_ID + "@" + config.DETECTOR_VERSION)
    return {"skus": sims, "query_id": consulta.query_id, "entradas": entradas, "restricciones": r}


def alternativas_precio(sim: dict) -> list[Alternativa]:
    sims, qid = sim["skus"], sim["query_id"]
    qids = [qid]
    if not sims:
        return []
    el = sims[0]["elasticidad"]
    supuestos = [
        f"Elasticidad precio-demanda {el['usada']} (estimada en datos {el['estimada_datos']}, a priori {el['a_priori']})",
        f"Demanda base de los últimos {config.DIAS_DEMANDA} días y la misma mezcla de segmentos y descuentos",
        "Utilidad bruta mensual frente a mantener el precio actual",
    ]

    e_bajo, e_alto = sims[0]["elasticidad_sensibilidad"]
    supuestos.append(f"Prueba de sensibilidad con elasticidad entre {e_bajo} y {e_alto}")
    pocos = [s["sku"] for s in sims if s["demanda_con_pocos_datos"]]
    if pocos:
        supuestos.append(f"Demanda base con pocas ventas en {', '.join(pocos)}: la proyección es menos confiable")

    def sensibilidad(opcion_por_sku) -> list[str]:
        bajo = sum(s["opciones"][opcion_por_sku(s)]["diferencia_utilidad_rango_cop"][0] for s in sims)
        alto = sum(s["opciones"][opcion_por_sku(s)]["diferencia_utilidad_rango_cop"][1] for s in sims)
        nota = f"Según la elasticidad, la utilidad mensual frente a mantener va de {_cop(bajo)} a {_cop(alto)}"
        return [nota + (": con la elasticidad más alta esta opción pierde utilidad" if bajo < 0 else "")]

    def precios(opcion_por_sku):
        filas, total = [], 0
        for s in sims:
            o = s["opciones"][opcion_por_sku(s)]
            total += o["diferencia_utilidad_vs_mantener_cop"]
            filas.append({"sku": s["sku"], "opcion": o["opcion"], "precio_actual": s["precio_lista_actual"],
                          "precio_nuevo": o["precio_lista"], "cambio_pct": o["cambio_precio_pct"],
                          "margen_esperado_pct": o["margen_esperado_pct"],
                          "descuento_maximo_pct": {k: v["descuento_maximo_pct"]
                                                   for k, v in o["control_descuentos"]["por_segmento"].items()},
                          "precio_neto_piso": o["control_descuentos"]["precio_neto_piso"],
                          "costo_actual": s["costo_actual"]})
        return filas, total

    base = {"alza_maxima_pct": sims[0]["alza_maxima_pct"], "margen_objetivo_pct": sims[0]["margen_objetivo_pct"]}
    out = []
    sug, total_sug = precios(lambda s: s["opcion_sugerida"])
    cambian = [p for p in sug if p["precio_nuevo"] != p["precio_actual"]]
    if cambian:
        escalonados = [p["sku"] for p in sug if p["opcion"] == "D"]
        desc = "Subir en borrador el precio de lista de " + ", ".join(
            f"{p['sku']} a {_cop(p['precio_nuevo'])} (+{_pct(p['cambio_pct'])})" for p in cambian)
        desc += " y fijar el descuento máximo por segmento"
        if escalonados:
            desc += f"; {', '.join(escalonados)} sube en dos pasos y se revisa en 30 días"
        riesgos = [f"{s['sku']}: llegar al margen mínimo exige +{_pct(s['opciones']['A']['cambio_precio_pct'])}"
                   for s in sims if s["opcion_sugerida"] == "D"]
        out.append(_alt("ajuste_precio_borrador", desc, {**base, "precios": sug}, total_sug,
                        modelo.FORMULA_ID, supuestos, qids, riesgos + sensibilidad(lambda s: s["opcion_sugerida"])))
        tras, total_tras = precios(lambda s: "B")
        if any(p["precio_nuevo"] != q["precio_nuevo"] for p, q in zip(tras, sug)):
            out.append(_alt("trasladar_alza_precio", "Trasladar toda el alza de costo al precio de lista: " + ", ".join(
                f"{p['sku']} a {_cop(p['precio_nuevo'])} (+{_pct(p['cambio_pct'])})" for p in tras),
                {**base, "precios": tras}, total_tras, modelo.FORMULA_ID, supuestos, qids,
                ["Mayor riesgo de perder volumen frente a la competencia"] + sensibilidad(lambda s: "B")))
        recup = sum(s["unidades_mes_base"] * (s["costo_actual"] - s["costo_cuando_se_fijo_el_precio"]) for s in sims)
        prov = sims[0]["proveedor_id"]
        out.append(_alt("renegociar_proveedor", f"Pedir a {prov} volver al costo anterior o cotizar un proveedor alterno, "
                        "sin cambiar todavía el precio de venta",
                        {"proveedor_id": prov, "costos_objetivo": {s["sku"]: s["costo_cuando_se_fijo_el_precio"] for s in sims}},
                        recup, "margen_mensual_recuperable_si_costo_vuelve",
                        ["Unidades del mes base por la diferencia entre el costo actual y el anterior"], qids,
                        ["Mientras se negocia, las ventas siguen con el margen reducido"]))
    else:
        out.append(_alt("fijar_descuento_maximo_sku", "Mantener el precio y fijar el descuento máximo por segmento: " + ", ".join(
            f"{p['sku']} hasta {_pct(min(p['descuento_maximo_pct'].values()))}" for p in sug),
            {**base, "precios": sug}, 0, modelo.FORMULA_ID, supuestos, qids,
            ["El precio actual ya cumple el margen con la mezcla de descuentos reciente"]))
    return out[:3]


def alternativas_descuento(reg: Registro, alerta: Alerta) -> list[Alternativa]:
    vid, corte = alerta.entidad.entidad_id, alerta.fecha_simulada
    q = reg.ejecutar("descuentos_fuera_politica_semana", corte, vendedor_id=vid)
    q_topes = reg.ejecutar("topes_y_margenes", corte)
    ultimas = q.filas[-4:]
    mensual = sum(r["descuento_en_exceso_cop"] for r in ultimas) / max(len(ultimas), 1) * 4
    racha = next((m.valor for m in alerta.metricas if m.nombre == "semanas_consecutivas"), 0)
    supuestos = ["Promedio semanal del descuento en exceso de las últimas 4 semanas con líneas fuera de política, por 4"]
    topes = {r["segmento"]: r["tope_descuento_pct"] for r in q_topes.filas}
    out = []
    if racha >= config.SEMANAS_CONSECUTIVAS_SANCION:
        out.append(_alt("retiro_facultad_cotizar", f"Quitar a {vid} la facultad de cotizar sin revisión previa de Control "
                        "Comercial", {"vendedor_id": vid, "desde": corte.isoformat()}, mensual, "exceso_mensual_evitado",
                        supuestos, [q.consulta.query_id]))
    out.append(_alt("bloqueo_descuento_sobre_tope", f"Bloquear en el cotizador de {vid} todo descuento sobre el tope del "
                    "segmento sin aprobación especial", {"vendedor_id": vid, "topes_pct": topes}, mensual,
                    "exceso_mensual_evitado", supuestos, [q.consulta.query_id, q_topes.consulta.query_id]))
    return out


def alternativas_precio_lista(reg: Registro, alerta: Alerta) -> list[Alternativa]:
    sku, corte = alerta.entidad.entidad_id, alerta.fecha_simulada
    q = reg.ejecutar("precio_vs_lista", corte, dias=config.DIAS_VENTANA_PRECIO, sku=sku)
    q_lp = reg.ejecutar("lista_precios_sku", corte, sku=sku)
    h, lista = q.filas[0], q_lp.filas[-1]["precio_lista"]
    out = [_alt("correccion_precio_mal_cargado", f"Revisar y corregir el precio cargado de {sku} para que vuelva al de "
                f"lista ({_cop(lista)}) y confirmar si hubo una promoción autorizada",
                {"sku": sku, "precio_lista_vigente": lista}, h["diferencia_cop"], "diferencia_vs_lista",
                [f"Diferencia frente a la lista en los últimos {config.DIAS_VENTANA_PRECIO} días"],
                [q.consulta.query_id, q_lp.consulta.query_id])]
    if h["lineas_bajo_costo"]:
        out.append(_alt("revision_ventas_bajo_costo", f"Escalar a Gerencia General las {h['lineas_bajo_costo']} líneas de "
                        f"{sku} vendidas bajo el costo", {"sku": sku}, h["perdida_bajo_costo_cop"], "perdida_bajo_costo",
                        ["Diferencia entre costo y valor neto de las líneas bajo costo"], [q.consulta.query_id]))
    return out


def alternativas_bajo_costo(reg: Registro, alerta: Alerta) -> list[Alternativa]:
    q = reg.ejecutar("venta_bajo_costo", alerta.fecha_simulada, dias=config.DIAS_VENTANA_PRECIO)
    ent = alerta.entidad.entidad_id
    filas = [r for r in q.filas if ent in (r["sku"], r["vendedor_id"], r["proveedor_id"])]
    perdida = sum(r["perdida_cop"] for r in filas)
    return [_alt("revision_ventas_bajo_costo", f"Escalar a Gerencia General las ventas bajo costo de {ent}",
                 {"entidad": ent}, perdida, "perdida_bajo_costo", ["Pérdida registrada en la ventana"],
                 [q.consulta.query_id])]


def construir(reg: Registro, alerta: Alerta, restricciones: dict | None = None) -> tuple[list[Alternativa], dict | None]:
    """Alternativas permitidas para la alerta (1 a 3) y, si aplica, la simulación de precios."""
    if alerta.tipo in _PRECIO:
        sim = simulacion_precios(reg, alerta, restricciones)
        return alternativas_precio(sim), sim
    if alerta.tipo == TipoAlerta.descuento_fuera_politica:
        return alternativas_descuento(reg, alerta), None
    if alerta.tipo == TipoAlerta.precio_fuera_lista:
        return alternativas_precio_lista(reg, alerta), None
    return alternativas_bajo_costo(reg, alerta), None


def validar_parametros(accion_id: str, parametros: dict, alternativa: Alternativa, topes: dict[str, float]) -> list[str]:
    """Errores que impiden aprobar los parámetros editados (vacío = se puede ejecutar en borrador)."""
    errores = []
    if accion_id not in CATALOGO:
        return [f"La acción {accion_id} no está en el catálogo"]
    if accion_id in ("ajuste_precio_borrador", "trasladar_alza_precio", "fijar_descuento_maximo_sku"):
        originales = {p["sku"]: p for p in alternativa.parametros.get("precios", [])}
        for p in parametros.get("precios", []):
            o = originales.get(p.get("sku"))
            if not o:
                errores.append(f"El SKU {p.get('sku')} no es parte de esta alerta")
                continue
            nuevo = float(p.get("precio_nuevo", o["precio_nuevo"]))
            if nuevo < o["precio_actual"]:
                errores.append(f"{o['sku']}: el borrador no puede bajar el precio de lista")
            peor = (max(topes.values()) + config.PUNTOS_APROBACION_ESPECIAL) / 100
            if nuevo * (1 - peor) < o["costo_actual"]:
                errores.append(f"{o['sku']}: con el descuento máximo aprobable ({round(100 * peor)}%) quedaría bajo el costo")
            for seg, d in (p.get("descuento_maximo_pct") or {}).items():
                if seg in topes and float(d) > topes[seg]:
                    errores.append(f"{o['sku']}: el descuento máximo de {seg} supera el tope de la política ({topes[seg]}%)")
    return errores
