"""Detectores determinísticos del dominio de precios y descuentos (Vigía, plan sección 8).

Producen el contrato Alerta. Títulos, montos y métricas salen de consultas registradas; ninguna cifra
la escribe un modelo. Las detecciones con la misma causa se fusionan por `clave_causa`.

| Detector                  | Tipo                     | Regla                                                   | Clave de causa      |
|---------------------------|--------------------------|---------------------------------------------------------|---------------------|
| alza_costo_proveedor      | alza_costo_sin_ajuste    | costo +5% sobre el del precio vigente (OPE-POL-007 §4)  | proveedor:<id>      |
| descuentos_vendedor       | descuento_fuera_politica | descuento > tope sin aprobación (COM-POL-002 §2, §5)    | vendedor:<id>       |
| precio_vs_lista           | precio_fuera_lista       | precio unitario distinto al de lista                    | sku:<id>:precio     |
| venta_bajo_costo          | venta_bajo_costo         | valor neto < costo (COM-POL-002 §4)                     | según la causa      |
"""

from __future__ import annotations

import hashlib
from collections import defaultdict
from datetime import date, datetime, timedelta, timezone

import numpy as np

from contratos.alerta import (Alerta, Bandeja, CambioEstado, Confianza, Detector, Entidad, EstadoAlerta, Impacto,
                              Metrica, NivelConfianza, PoliticaRef, Severidad, TipoAlerta, TipoEntidad, TipoImpacto)
from precios import config
from precios.consultas import TODOS, Registro

ORDEN_SEVERIDAD = [Severidad.critica, Severidad.alta, Severidad.media, Severidad.baja]


def f(x: float, dec: int = 1) -> str:
    """Número en formato colombiano para títulos: 21,4 · 1.234.567."""
    if float(x).is_integer() and dec == 0 or abs(x) >= 1000:
        return f"{round(x):,}".replace(",", ".")
    return f"{round(x, dec):g}".replace(".", ",")


def dias_habiles(desde: str | date, hasta: date) -> int:
    return int(np.busday_count(date.fromisoformat(str(desde)), hasta + timedelta(days=1)))


def _alerta(tipo, entidad, clave, titulo, severidad, impacto, confianza, metricas, evidence, politicas, detector,
            corte, agrupadas=1) -> Alerta:
    ahora = datetime.now(timezone.utc)
    return Alerta(
        alert_id="AP-" + hashlib.sha1(f"{tipo}|{clave}".encode()).hexdigest()[:6].upper(),
        tipo=tipo, entidad=entidad, clave_causa=clave, alertas_agrupadas=agrupadas, titulo=titulo,
        severidad=severidad, bandeja=Bandeja.bandeja if severidad in (Severidad.critica, Severidad.alta) else Bandeja.digest,
        impacto=impacto, confianza=confianza, metricas=metricas, evidence_refs=list(dict.fromkeys(evidence)),
        politica_refs=[PoliticaRef(codigo=c, seccion=s) for c, s in politicas],
        detector=Detector(detector_id=detector, detector_version=config.DETECTOR_VERSION),
        fecha_simulada=corte, estado=EstadoAlerta.nueva,
        historial_estados=[CambioEstado(estado=EstadoAlerta.nueva, actor="vigia", en=ahora)], creada_en=ahora)


def alza_costo_proveedor(reg: Registro, corte: date) -> list[Alerta]:
    todas = reg.ejecutar("alza_costo_sin_ajuste", corte, umbral=config.UMBRAL_ALZA_COSTO, proveedor_id=TODOS).filas
    por_prov: dict[str, list[dict]] = defaultdict(list)
    for r in todas:
        por_prov[r["proveedor_id"]].append(r)
    alertas = []
    for pid, _ in sorted(por_prov.items()):
        q_alza = reg.ejecutar("alza_costo_sin_ajuste", corte, umbral=config.UMBRAL_ALZA_COSTO, proveedor_id=pid)
        q_marg = reg.ejecutar("margen_antes_y_despues_del_alza", corte, umbral=config.UMBRAL_ALZA_COSTO, proveedor_id=pid)
        skus = q_alza.filas
        marg = {m["sku"]: m for m in q_marg.filas}
        q_hist = reg.ejecutar("historial_costos_proveedor", corte, skus=",".join(s["sku"] for s in skus))
        for s in skus:
            m = marg.get(s["sku"], {})
            s["margen_desde_alza_pct"] = m.get("margen_desde_alza_pct")
            s["margen_antes_pct"] = m.get("margen_antes_pct")
            s["margen_perdido_cop"] = m.get("margen_perdido_cop") or 0
            s["dias_habiles"] = dias_habiles(s["fecha_alza"], corte)
        bajo_costo = [s for s in skus if (s["margen_desde_alza_pct"] or 0) < 0]
        bajo_min = [s for s in skus if s["margen_desde_alza_pct"] is not None
                    and s["margen_desde_alza_pct"] < s["margen_minimo_pct"]]
        salto = any(s["salto_max_pct"] > 100 * config.UMBRAL_ALZA_COSTO for s in skus)
        if salto and (bajo_costo or bajo_min):
            sev = Severidad.critica
        elif salto or bajo_costo:
            sev = Severidad.alta
        else:
            sev = Severidad.media
        peor = min(skus, key=lambda s: s["margen_desde_alza_pct"] if s["margen_desde_alza_pct"] is not None else 99)
        q_linea = reg.ejecutar("margen_semanal_linea", corte, linea=peor["linea"])
        lineas = sorted({s["linea"] for s in skus})
        alza_max = max(s["alza_pct"] for s in skus)
        perdido = sum(s["margen_perdido_cop"] for s in skus)
        titulo = (f"{pid} subió el costo de {len(skus)} SKU (hasta {f(alza_max)}%) y el precio de lista no se ha revisado"
                  + (f"; {bajo_costo[0]['sku']} ya se vende bajo el costo" if bajo_costo else ""))
        metricas = [
            Metrica(nombre="alza_costo_max_pct", valor=alza_max, unidad="%", umbral="> 5% sin revisión de precio",
                    query_id=q_alza.consulta.query_id),
            Metrica(nombre="dias_habiles_sin_revision", valor=max(s["dias_habiles"] for s in skus), linea_base=10,
                    unidad="días hábiles", umbral="revisar en máximo 10 días hábiles", query_id=q_alza.consulta.query_id),
        ]
        if peor["margen_desde_alza_pct"] is not None:
            metricas.append(Metrica(nombre=f"margen_desde_alza_{peor['sku']}", valor=peor["margen_desde_alza_pct"],
                                    linea_base=peor["margen_antes_pct"], unidad="%",
                                    umbral=f"mínimo de la línea {f(peor['margen_minimo_pct'])}%",
                                    query_id=q_marg.consulta.query_id))
        politicas = [("OPE-POL-007", "4")] + ([("COM-POL-002", "4")] if bajo_costo else [])
        alertas.append(_alerta(
            TipoAlerta.alza_costo_sin_ajuste,
            Entidad(tipo_entidad=TipoEntidad.proveedor, entidad_id=pid,
                    etiqueta=f"Proveedor {pid} · {len(skus)} SKU de {', '.join(lineas)}"),
            f"proveedor:{pid}", titulo, sev,
            Impacto(monto_cop=max(int(perdido), 0), tipo_impacto=TipoImpacto.recuperable,
                    formula_id="margen_perdido_por_alza", query_ids=[q_marg.consulta.query_id]),
            Confianza(valor=0.9 if salto else 0.7, nivel=NivelConfianza.alta if salto else NivelConfianza.media,
                      motivo="Alza registrada en una sola vigencia y precio de lista sin cambio" if salto
                      else "Alza acumulada en varias vigencias; la política igual pide revisar el precio"),
            metricas, [q_alza.consulta.query_id, q_marg.consulta.query_id, q_hist.consulta.query_id,
                       q_linea.consulta.query_id], politicas, "alza_costo_proveedor", corte, agrupadas=len(skus)))
    return alertas


def _racha(semanas: list[str], corte: date) -> int:
    """Semanas consecutivas con líneas fuera de política que terminan en la semana del corte o la anterior."""
    inicio = corte - timedelta(days=corte.weekday())
    marcadas = set(semanas)
    actual = inicio if inicio.isoformat() in marcadas else inicio - timedelta(days=7)
    n = 0
    while actual.isoformat() in marcadas:
        n += 1
        actual -= timedelta(days=7)
    return n


def descuentos_vendedor(reg: Registro, corte: date) -> list[Alerta]:
    todas = reg.ejecutar("descuentos_fuera_politica_semana", corte, vendedor_id=TODOS).filas
    por_vend: dict[str, list[dict]] = defaultdict(list)
    for r in todas:
        por_vend[r["vendedor_id"]].append(r)
    alertas = []
    for vid, filas in sorted(por_vend.items()):
        racha = _racha([r["semana"] for r in filas], corte)
        recientes = [r for r in filas if date.fromisoformat(r["semana"]) >= corte - timedelta(days=35)]
        if not recientes:
            continue
        q_sem = reg.ejecutar("descuentos_fuera_politica_semana", corte, vendedor_id=vid)
        q_ven = reg.ejecutar("vendedor", corte, vendedor_id=vid)
        desde = min(r["semana"] for r in (q_sem.filas[-racha:] if racha else recientes))
        q_imp = reg.ejecutar("margen_vendedor_con_topes", corte, vendedor_id=vid, desde=date.fromisoformat(desde))
        periodo = [r for r in q_sem.filas if r["semana"] >= desde]
        lineas = sum(r["lineas"] for r in periodo)
        exceso = sum(r["descuento_en_exceso_cop"] for r in periodo)
        sev = Severidad.critica if racha >= config.SEMANAS_CONSECUTIVAS_SANCION else Severidad.alta
        region = q_ven.filas[0]["region"] if q_ven.filas else ""
        titulo = (f"El vendedor {vid} dio {lineas} descuentos sobre el tope sin aprobación"
                  + (f" en {racha} semanas seguidas" if racha >= 2 else " en las últimas semanas"))
        imp = q_imp.filas[0]
        alertas.append(_alerta(
            TipoAlerta.descuento_fuera_politica,
            Entidad(tipo_entidad=TipoEntidad.vendedor, entidad_id=vid, etiqueta=f"Vendedor {vid} · {region}"),
            f"vendedor:{vid}", titulo, sev,
            Impacto(monto_cop=int(exceso), tipo_impacto=TipoImpacto.recuperable, formula_id="descuento_en_exceso",
                    query_ids=[q_sem.consulta.query_id]),
            Confianza(valor=0.95, nivel=NivelConfianza.alta, motivo="Incumplimiento directo de la política"),
            [Metrica(nombre="semanas_consecutivas", valor=racha, linea_base=config.SEMANAS_CONSECUTIVAS_SANCION,
                     unidad="semanas", umbral="2 semanas seguidas: pierde la facultad de cotizar sin revisión",
                     query_id=q_sem.consulta.query_id),
             Metrica(nombre="lineas_fuera_politica", valor=lineas, unidad="líneas", umbral="cualquier línea",
                     query_id=q_sem.consulta.query_id),
             Metrica(nombre="margen_pct", valor=imp["margen_pct"], linea_base=imp["margen_con_tope_pct"], unidad="%",
                     umbral="margen si respetara los topes", query_id=q_imp.consulta.query_id)],
            [q_sem.consulta.query_id, q_imp.consulta.query_id, q_ven.consulta.query_id],
            [("COM-POL-002", "2"), ("COM-POL-002", "3"), ("COM-POL-002", "5")], "descuentos_vendedor", corte,
            agrupadas=len(periodo)))
    return alertas


def precio_vs_lista(reg: Registro, corte: date) -> list[Alerta]:
    todas = reg.ejecutar("precio_vs_lista", corte, dias=config.DIAS_VENTANA_PRECIO, sku=TODOS).filas
    alertas = []
    for r in todas:
        q = reg.ejecutar("precio_vs_lista", corte, dias=config.DIAS_VENTANA_PRECIO, sku=r["sku"])
        q_lp = reg.ejecutar("lista_precios_sku", corte, sku=r["sku"])
        h = q.filas[0]
        bajo = h["pct_vs_lista"] < 0
        sev = Severidad.critica if h["lineas_bajo_costo"] else Severidad.alta
        titulo = (f"{h['nombre']} se vendió {f(abs(h['pct_vs_lista']))}% {'bajo' if bajo else 'sobre'} el precio de lista "
                  f"en {h['lineas']} líneas" + (f"; {h['lineas_bajo_costo']} quedaron bajo el costo" if h["lineas_bajo_costo"] else ""))
        alertas.append(_alerta(
            TipoAlerta.precio_fuera_lista,
            Entidad(tipo_entidad=TipoEntidad.sku, entidad_id=h["sku"], etiqueta=h["nombre"]),
            f"sku:{h['sku']}:precio", titulo, sev,
            Impacto(monto_cop=max(int(h["diferencia_cop"]), 0), tipo_impacto=TipoImpacto.recuperable,
                    formula_id="diferencia_vs_lista", query_ids=[q.consulta.query_id]),
            Confianza(valor=0.8, nivel=NivelConfianza.media,
                      motivo="La lista de precios no cambió; falta confirmar si hubo una promoción autorizada"),
            [Metrica(nombre="pct_vs_lista", valor=h["pct_vs_lista"], linea_base=0, unidad="%",
                     umbral="precio unitario distinto al de lista", query_id=q.consulta.query_id),
             Metrica(nombre="lineas_bajo_costo", valor=h["lineas_bajo_costo"], linea_base=0, unidad="líneas",
                     umbral="ninguna venta bajo costo sin aprobación escrita", query_id=q.consulta.query_id)],
            [q.consulta.query_id, q_lp.consulta.query_id], [("COM-POL-002", "4"), ("OPE-POL-007", "4")],
            "precio_vs_lista", corte, agrupadas=h["lineas"]))
    return alertas


def venta_bajo_costo(reg: Registro, corte: date, proveedores_con_alza: set[str]) -> list[Alerta]:
    q = reg.ejecutar("venta_bajo_costo", corte, dias=config.DIAS_VENTANA_PRECIO)
    grupos: dict[str, list[dict]] = defaultdict(list)
    for r in q.filas:
        if r["causa"] == "precio_distinto_a_lista":
            clave = f"sku:{r['sku']}:precio"
        elif r["causa"] == "descuento_sobre_tope":
            clave = f"vendedor:{r['vendedor_id']}"
        elif r["proveedor_id"] in proveedores_con_alza:
            clave = f"proveedor:{r['proveedor_id']}"
        else:
            clave = f"sku:{r['sku']}:costo"
        grupos[clave].append(r)
    alertas = []
    for clave, filas in grupos.items():
        perdida = sum(r["perdida_cop"] for r in filas)
        lineas = sum(r["lineas"] for r in filas)
        tipo_ent, ent_id = (TipoEntidad.sku, filas[0]["sku"]) if clave.startswith("sku:") else \
            (TipoEntidad.vendedor if clave.startswith("vendedor:") else TipoEntidad.proveedor, clave.split(":")[1])
        alertas.append(_alerta(
            TipoAlerta.venta_bajo_costo, Entidad(tipo_entidad=tipo_ent, entidad_id=ent_id, etiqueta=ent_id), clave,
            f"{lineas} líneas se vendieron bajo el costo ({ent_id}); pérdida de ${f(perdida, 0)}",
            Severidad.media, Impacto(monto_cop=int(perdida), tipo_impacto=TipoImpacto.recuperable,
                                     formula_id="perdida_bajo_costo", query_ids=[q.consulta.query_id]),
            Confianza(valor=0.9, nivel=NivelConfianza.alta, motivo="Valor neto menor al costo registrado"),
            [Metrica(nombre="lineas_bajo_costo", valor=lineas, linea_base=0, unidad="líneas",
                     umbral="ninguna sin aprobación escrita de Gerencia General", query_id=q.consulta.query_id)],
            [q.consulta.query_id], [("COM-POL-002", "4")], "venta_bajo_costo", corte, agrupadas=lineas))
    return alertas


def fusionar(alertas: list[Alerta]) -> list[Alerta]:
    """Una causa, una alerta: la detección principal absorbe evidencia y conteo de las demás."""
    prioridad = {TipoAlerta.venta_bajo_costo: 1}
    por_clave: dict[str, Alerta] = {}
    for a in sorted(alertas, key=lambda a: prioridad.get(a.tipo, 0)):
        if a.clave_causa not in por_clave:
            por_clave[a.clave_causa] = a
            continue
        p = por_clave[a.clave_causa]
        p.alertas_agrupadas += a.alertas_agrupadas
        p.evidence_refs = list(dict.fromkeys(p.evidence_refs + a.evidence_refs))
        refs = {(r.codigo, r.seccion) for r in p.politica_refs}
        p.politica_refs += [r for r in a.politica_refs if (r.codigo, r.seccion) not in refs]
        if ORDEN_SEVERIDAD.index(a.severidad) < ORDEN_SEVERIDAD.index(p.severidad):
            p.severidad = a.severidad
        if a.bandeja == Bandeja.bandeja:
            p.bandeja = Bandeja.bandeja
    return sorted(por_clave.values(), key=lambda a: (ORDEN_SEVERIDAD.index(a.severidad), -a.impacto.monto_cop))


def detectar(reg: Registro, corte: date) -> list[Alerta]:
    """Corre los detectores del dominio al día simulado `corte` y devuelve alertas fusionadas por causa."""
    alzas = alza_costo_proveedor(reg, corte)
    otras = descuentos_vendedor(reg, corte) + precio_vs_lista(reg, corte)
    bajo_costo = venta_bajo_costo(reg, corte, {a.entidad.entidad_id for a in alzas})
    return fusionar(alzas + otras + bajo_costo)
