"""Control de margen: causas por política (OPE-POL-007, COM-POL-002), caída de línea como síntoma y propuestas acotadas."""
from datetime import date, timedelta

import pytest
from fastapi.testclient import TestClient

from agentes.acciones import filas, por_nombre
from agentes.ejecutor import AccionNoPermitida, validar
from agentes.investigacion import EvidenciaCliente
from agentes.margen import alternativas_margen, evidencia as evidencia_margen
from agentes.orquestador import Orquestador
from agentes.verificador import verificar_analisis
from conocimiento.catalogo import FragmentoPolitica
from contratos.alerta import EstadoAlerta
from contratos.paquete import DecisionHumana
from datos import margen as m
from datos.calendario import dias_habiles_entre, festivos, sumar_dias_habiles
from datos.clientes import Snapshot
from plataforma.app import almacen
from tests.falsos import ClaudeFalso, decisor_ok
from vigia import descuentos as vigia_descuentos
from vigia import margen as vigia

ALZA = date(2026, 8, 15)
GERENCIA = {"usuario": "gerencia.comercial", "rol": "gerencia"}
SKUS = {"H1": ("Hogar", "PRX"), "H2": ("Hogar", "PRX"), "H3": ("Hogar", "PRY"),
        "A1": ("Aseo", "PRZ"), "A2": ("Aseo", "PRZ"), "F1": ("Alimentos", "PRW")}
CLIENTES = {"C-MIN": "Minoristas", "C-GS": "Grandes superficies"}


class Datos:
    """Una línea diaria por SKU con lista 100, costo 60 y 5% de descuento a un minorista (tope 10%)."""

    def __init__(self, desde=date(2026, 5, 1), hasta=date(2026, 9, 30)):
        self.pedidos, self.lineas, self.n = [], [], 0
        self.precios = [{"sku": s, "fecha_vigencia": "2025-10-01", "precio_lista": 100.0} for s in SKUS]
        self.costos = [{"sku": s, "proveedor_id": SKUS[s][1], "fecha_vigencia": "2025-10-01",
                        "costo_unitario": 88.0 if s == "F1" else 60.0} for s in SKUS]
        dia = desde
        while dia <= hasta:
            for sku in ("H1", "H2", "H3", "A1", "F1"):
                self.linea(dia, sku)
            dia += timedelta(days=1)

    def costo(self, sku, dia):
        vigentes = [c for c in self.costos if c["sku"] == sku and date.fromisoformat(c["fecha_vigencia"]) <= dia]
        return max(vigentes, key=lambda c: c["fecha_vigencia"])["costo_unitario"]

    def lista(self, sku, dia):
        vigentes = [p for p in self.precios if p["sku"] == sku and date.fromisoformat(p["fecha_vigencia"]) <= dia]
        return max(vigentes, key=lambda p: p["fecha_vigencia"])["precio_lista"]

    def linea(self, dia, sku, vendedor="V01", cliente="C-MIN", descuento=5.0, precio=None, cantidad=10):
        self.n += 1
        pedido = {"pedido_id": f"PED-{self.n}", "fecha": dia.isoformat(), "cliente_id": cliente, "vendedor_id": vendedor,
                  "ciudad": "Cali", "estado": "Facturado", "canal": "Televenta"}
        lista = self.lista(sku, dia)
        unitario = lista if precio is None else precio
        self.pedidos.append(pedido)
        self.lineas.append({**pedido, "sku": sku, "linea": SKUS[sku][0], "clase_abc": "A", "proveedor_id": SKUS[sku][1],
                            "cantidad": cantidad, "precio_lista": lista, "precio_unitario": unitario,
                            "descuento_pct": descuento, "aprobacion_especial": "N",
                            "valor_neto": round(cantidad*unitario*(1-descuento/100)), "costo_unitario": self.costo(sku, dia)})

    def alza(self, skus, dia, costo):
        for s in skus:
            self.costos.append({"sku": s, "proveedor_id": SKUS[s][1], "fecha_vigencia": dia.isoformat(), "costo_unitario": costo})
        for linea in self.lineas:
            if linea["sku"] in skus and date.fromisoformat(linea["fecha"]) >= dia:
                linea["costo_unitario"] = self.costo(linea["sku"], date.fromisoformat(linea["fecha"]))

    def revisar_lista(self, skus, dia, precio):
        for s in skus:
            self.precios.append({"sku": s, "fecha_vigencia": dia.isoformat(), "precio_lista": precio})
        for linea in self.lineas:
            if linea["sku"] in skus and date.fromisoformat(linea["fecha"]) >= dia:
                linea.update(precio_lista=precio, precio_unitario=precio,
                             valor_neto=round(linea["cantidad"]*precio*(1-linea["descuento_pct"]/100)))

    def snapshot(self, corte):
        clientes = [{"cliente_id": c, "segmento": s, "vendedor_id": "V01", "ciudad": "Cali", "fecha_alta": "2025-01-01",
                     "plazo_dias": 30, "cupo_credito": 1000000} for c, s in CLIENTES.items()]
        return Snapshot(corte, self.pedidos, self.lineas, clientes, precios=self.precios, costos=self.costos)


@pytest.fixture
def datos():
    return Datos()


def barrer_hasta(datos, desde, hasta):
    nuevas, dia = [], desde
    while dia <= hasta:
        almacen.fecha_simulada = dia
        nuevas += vigia.barrer(almacen, datos.snapshot(dia))
        dia += timedelta(days=1)
    return nuevas


def en_bandeja(nuevas):
    return [almacen.alertas[i] for i in nuevas if almacen.alertas[i].bandeja == "bandeja"]


def test_plazo_habil_cuenta_festivos_de_colombia():
    assert date(2026, 8, 17) in festivos(2026) and date(2026, 1, 12) in festivos(2026)
    assert sumar_dias_habiles(ALZA, 10) == date(2026, 8, 31)
    assert dias_habiles_entre(date(2026, 8, 28), date(2026, 8, 31)) == 1


def test_regla_de_revision_sale_del_catalogo_y_se_valida():
    r = m.reglas(ALZA)
    assert r.umbral_alza_pct == 5 and r.plazo_dias_habiles == 10 and r.minimos["Hogar"] == 25
    assert m.reglas(date(2025, 12, 31)) is None
    with pytest.raises(ValueError):
        FragmentoPolitica(id="OPE-POL-007-PRECIO-001", documento="d", codigo="OPE-POL-007", version=3,
                          vigente_desde=date(2026, 1, 1), aprobado_por="GG", seccion="Revisión de precios", tipo="regla",
                          contenido="x", metadata={"aumento_costo_pct_mayor_a": 5, "plazo_revision_dias_habiles": "diez"},
                          fuente="Politica_Inventario_y_Precios.pdf", pagina=1)


def test_alza_sobre_el_umbral_crea_una_alerta_por_proveedor_y_fecha(datos):
    datos.alza(["H1", "H2"], ALZA, 80.0)
    datos.alza(["H3"], ALZA, 63.0)
    assert m.alzas(datos.snapshot(ALZA-timedelta(days=1))) == []
    nuevas = barrer_hasta(datos, ALZA, ALZA)
    [alerta] = en_bandeja(nuevas)
    assert alerta.tipo == "margen_erosion" and alerta.entidad.tipo_entidad == "proveedor" and alerta.entidad.entidad_id == "PRX"
    assert alerta.alertas_agrupadas == 2 and alerta.severidad == "alta" and "vence el 31/08" in alerta.titulo
    assert alerta.impacto.monto_cop == 2*20*300
    assert all(q in almacen.consultas for q in alerta.evidence_refs)
    revision = filas(por_nombre({q: almacen.consultas[q] for q in alerta.evidence_refs}, "revision_precio_proveedor"))
    assert {f["sku"] for f in revision} == {"H1", "H2"} and revision[0]["fecha_limite"] == "2026-08-31"
    assert vigia.barrer(almacen, datos.snapshot(ALZA)) == []


def test_alza_antes_de_la_politica_no_alerta(datos):
    datos.alza(["H1"], date(2025, 11, 1), 80.0)
    assert m.alzas(datos.snapshot(date(2025, 11, 5))) == []


def test_plazo_vencido_sube_la_severidad_y_la_revision_cierra(datos):
    datos.alza(["H1", "H2"], ALZA, 80.0)
    [alerta] = en_bandeja(barrer_hasta(datos, ALZA, date(2026, 9, 1)))
    assert alerta.severidad == "critica" and "venció el 31/08" in alerta.titulo
    assert [e for e in almacen.bitacora if e.tipo == "plazo_revision_vencido"]
    datos.revisar_lista(["H1", "H2"], date(2026, 9, 2), 120.0)
    barrer_hasta(datos, date(2026, 9, 2), date(2026, 9, 2))
    assert alerta.estado_episodio == "en_observacion"
    assert [e for e in almacen.bitacora if e.tipo == "revision_precio_registrada"]


def test_alza_ya_revisada_no_crea_alerta_en_una_simulacion_nueva(datos):
    datos.alza(["H1", "H2"], ALZA, 80.0)
    datos.revisar_lista(["H1", "H2"], date(2026, 8, 20), 120.0)
    assert en_bandeja(barrer_hasta(datos, date(2026, 9, 1), date(2026, 9, 1))) == []


def test_caida_de_linea_explicada_por_el_alza_no_duplica_la_alerta(datos):
    datos.alza(["H1", "H2"], ALZA, 80.0)
    nuevas = barrer_hasta(datos, ALZA, date(2026, 8, 22))
    assert len(en_bandeja(nuevas)) == 1
    hogar = next(l for l in m.control_margen(datos.snapshot(date(2026, 8, 22)))["lineas"] if l["linea"] == "Hogar")
    assert hogar["estado"] == "caida" and hogar["explicada_por_episodio"] == m.episodio_alza("PRX", ALZA)
    [evento] = [e for e in almacen.bitacora if e.tipo == "margen_linea_explicada"]
    assert evento.datos["linea"] == "Hogar" and evento.alert_id == en_bandeja(nuevas)[0].alert_id


def test_puente_suma_exacta_y_atribuye_el_costo(datos):
    datos.alza(["H1", "H2"], ALZA, 80.0)
    p = m.puente_linea(datos.snapshot(date(2026, 8, 22)), "Hogar")
    componentes = sum(p[f"{c}_pp"] for c in m.COMPONENTES)
    assert abs(componentes-p["variacion_pp"]) < 0.02 and p["costo_pp"] < -10 and abs(p["descuento_pp"]) < 0.01
    assert set(p["por_sku"].sort_values("costo").index[:2]) == {"H1", "H2"}


def test_caida_sin_causa_detectada_crea_alerta_de_linea(datos):
    for d in range(7):
        datos.linea(date(2026, 9, 24)+timedelta(days=d), "A1", cliente="C-GS", descuento=17, cantidad=60)
    nuevas = barrer_hasta(datos, date(2026, 9, 30), date(2026, 9, 30))
    [alerta] = en_bandeja(nuevas)
    assert alerta.entidad.tipo_entidad == "linea" and alerta.entidad.entidad_id == "Aseo"
    assert "sin una causa única" in alerta.titulo
    p = m.puente_linea(datos.snapshot(date(2026, 9, 30)), "Aseo")
    assert p["descuento_pp"] < -3 and abs(p["descuento_fuera_politica_pp"]) < 0.01


def test_precio_fuera_de_lista_una_alerta_por_sku_enlazada_a_descuentos(datos):
    for vendedor in ("V01", "V02"):
        for dia in (date(2026, 9, 1), date(2026, 9, 2)):
            datos.linea(dia, "A2", vendedor=vendedor, descuento=0, precio=50.0)
    corte = date(2026, 9, 7)
    almacen.fecha_simulada = corte
    s = datos.snapshot(corte)
    descuentos = vigia_descuentos.barrer(almacen, s)
    nuevas = vigia.barrer(almacen, s)
    precio = [almacen.alertas[i] for i in nuevas if almacen.alertas[i].tipo == "precio_fuera_lista"]
    assert len(precio) == 1
    alerta = precio[0]
    assert alerta.entidad.entidad_id == "A2" and alerta.severidad == "alta" and "4 bajo costo" in alerta.titulo
    assert set(descuentos) <= set(alerta.relacionadas) and descuentos
    assert all(alerta.alert_id in almacen.alertas[d].relacionadas for d in descuentos)
    barrer_hasta(datos, date(2026, 9, 10), date(2026, 9, 10))
    assert alerta.estado_episodio == "en_observacion"


def test_margen_estructural_bajo_el_minimo_va_al_digest(datos):
    nuevas = barrer_hasta(datos, date(2026, 9, 30), date(2026, 9, 30))
    alimentos = [almacen.alertas[i] for i in nuevas if almacen.alertas[i].entidad.entidad_id == "Alimentos"]
    assert alimentos and all(a.bandeja == "digest" for a in alimentos)
    assert en_bandeja(nuevas) == []


def test_alternativas_respetan_el_piso_y_los_pasos_obligatorios(datos, monkeypatch):
    for variable in ("CENTINELA_DATOS", "KIT_DIR", "DATABASE_URL"):
        monkeypatch.delenv(variable, raising=False)
    datos.alza(["H1", "H2"], ALZA, 80.0)
    [alerta] = en_bandeja(barrer_hasta(datos, ALZA, ALZA))
    consultas = {q.query_id: q for q in EvidenciaCliente(lambda c: datos.snapshot(c))(alerta, None) if True} \
        if False else {q.query_id: q for q in __import__("agentes.margen", fromlist=["evidencia"]).evidencia(datos.snapshot(ALZA), alerta)}
    anexo = filas(por_nombre(consultas, "simulacion_pricing"))
    assert anexo and all(f["estado"] == "NO_DISPONIBLE" for f in anexo)
    alternativas = alternativas_margen(consultas)
    assert [a.accion_id for a in alternativas] == ["ajustar_lista_piso_margen", "restaurar_margen_previo", "piso_y_renegociar"]
    for a in alternativas:
        assert any("OPE-POL-007" in p.descripcion and p.tipo == "tarea" for p in a.pasos)
        assert a.roles_permitidos == ["gerencia"]
        for sku, lista in a.parametros["precios_lista"].items():
            assert lista*0.95 >= 80/(1-0.25)
    assert alternativas[0].parametros["precios_lista"] == {"H1": 120.0, "H2": 120.0}
    assert alternativas[1].parametros["precios_lista"] == {"H1": 140.0, "H2": 140.0}
    assert "PRX" in alternativas[2].pasos[-2].descripcion
    with pytest.raises(AccionNoPermitida):
        validar(alternativas[0], {**alternativas[0].parametros, "precios_lista": {"H1": 101.0, "H2": 101.0}})


def _analisis(consultas):
    revision = por_nombre(consultas, "revision_precio_proveedor")
    fila = filas(revision)[0]
    return {"que_paso": "PRX subió el costo de dos SKU de Hogar sin ajuste de la lista.",
            "causa": {"texto": "Alza de costo del proveedor sin revisión de precio.", "confianza": "alta",
                      "estado": "hecho_observado", "query_ids": [revision.query_id]},
            "afirmaciones": [{"texto": f"El costo subió {str(fila['alza_pct']).replace('.', ',')}%.",
                              "valores": [fila["alza_pct"]], "query_id": revision.query_id,
                              "referencias": [{"columna": "alza_pct", "fila": 0, "valor": fila["alza_pct"], "unidad": "%",
                                               "entidad": "PRX", "fecha_corte": str(revision.fecha_corte)}]}],
            "riesgos_y_supuestos": ["La reacción de la demanda al precio no está medida."]}


def test_flujo_de_agentes_aprueba_y_ejecuta_en_sandbox(datos, monkeypatch):
    monkeypatch.setenv("MARGEN_SIMULACION_PRICING", "0")
    datos.alza(["H1", "H2"], ALZA, 80.0)
    [alerta] = en_bandeja(barrer_hasta(datos, ALZA, ALZA))
    s = datos.snapshot(ALZA)
    consultas = {q: almacen.consultas[q] for q in alerta.evidence_refs}
    total, fallas = verificar_analisis(_analisis(consultas), consultas, [], estricto=True)
    assert not fallas and total >= 1
    claude = ClaudeFalso({"AnalisisLLM": [_analisis(consultas)],
        "RedaccionEstratega": [{"accion_recomendada": "ajustar_lista_piso_margen",
                                "resumen": "Ajustar la lista al piso de margen de Hogar.",
                                "riesgos": ["El volumen puede bajar con el aumento."]}],
        "RespuestaDecisor": [decisor_ok("ajustar_lista_piso_margen")]})
    orquestador = Orquestador(claude, almacen, EvidenciaCliente(lambda corte: s))
    almacen.cambiar_estado(alerta.alert_id, EstadoAlerta.en_analisis, "prueba")
    orquestador.analizar(alerta.alert_id)
    paquete = almacen.paquetes[alerta.alert_id]
    assert alerta.estado == EstadoAlerta.propuesta and len(paquete.alternativas) == 3
    assert "OPE-POL-007" in claude.llamadas[0]["mensajes"][0]["content"]
    decision = DecisionHumana(decision="aprobar", accion_id="ajustar_lista_piso_margen", version_paquete=1, **GERENCIA)
    almacen.decidir(alerta.alert_id, decision)
    orquestador.reanudar(alerta.alert_id, decision)
    artefactos = almacen.sandbox[f"{alerta.alert_id}:ajustar_lista_piso_margen:v1"]["artefactos"]
    assert {"tarea", "condicion_comercial", "borrador_contacto"} <= {a["tipo"] for a in artefactos}
    assert alerta.estado == EstadoAlerta.ejecutada


def test_api_control_de_margen(monkeypatch, datos):
    from plataforma import app as api
    datos.alza(["H1", "H2"], ALZA, 80.0)
    corte = date(2026, 8, 22)
    monkeypatch.setattr(api, "fuente", lambda c: datos.snapshot(c))
    almacen.fecha_simulada = corte
    cliente = TestClient(api.app)
    r = cliente.get("/margen/control")
    assert r.status_code == 200
    cuerpo = r.json()
    [revision] = cuerpo["revisiones"]
    assert revision["proveedor_id"] == "PRX" and revision["estado"] == "en_plazo" and revision["alert_id"] is None
    hogar = next(l for l in cuerpo["lineas"] if l["linea"] == "Hogar")
    assert hogar["estado"] == "caida" and len(hogar["serie"]) == m.VENTANAS_SERIE
    assert cliente.post("/simulacion/evaluar").status_code == 200
    cuerpo = cliente.get("/margen/control").json()
    assert cuerpo["revisiones"][0]["alert_id"] in almacen.alertas
    assert next(l for l in cuerpo["lineas"] if l["linea"] == "Hogar")["explicada_por"] == cuerpo["revisiones"][0]["alert_id"]
    almacen.fecha_simulada = date(2025, 12, 15)
    assert cliente.get("/margen/control").status_code == 422
