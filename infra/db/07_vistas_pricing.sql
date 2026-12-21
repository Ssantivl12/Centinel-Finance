SET search_path TO centinela;
CREATE OR REPLACE VIEW v_pricing_costos_proveedor AS
SELECT sku, proveedor_id, fecha_vigencia, costo_unitario FROM costos_proveedor;
CREATE OR REPLACE VIEW v_pricing_lista_precios AS
SELECT sku, fecha_vigencia, precio_lista FROM lista_precios;
CREATE OR REPLACE VIEW v_pricing_pedidos AS
SELECT pedido_id, fecha, cliente_id, vendedor_id, ciudad, canal, estado FROM pedidos;
CREATE OR REPLACE VIEW v_pricing_pedidos_detalle AS
SELECT pedido_id, linea_n, sku, cantidad, precio_lista, precio_unitario,
       descuento_pct, aprobacion_especial, valor_neto, costo_unitario FROM pedidos_detalle;
CREATE OR REPLACE VIEW v_pricing_productos AS
SELECT sku, linea, proveedor_id, clase_abc, unidad FROM productos;
CREATE OR REPLACE VIEW v_pricing_clientes AS
SELECT cliente_id, segmento, ciudad, region, vendedor_id, plazo_dias, cupo_credito, fecha_alta FROM clientes;
CREATE OR REPLACE VIEW v_pricing_inventario_diario AS
SELECT fecha, bodega_id, sku, existencia_inicial, entradas, salidas, existencia_final FROM inventario_diario;
CREATE OR REPLACE VIEW v_pricing_ref_margen_minimo_linea AS
SELECT linea, margen_minimo_pct FROM ref_margen_minimo_linea;
GRANT SELECT ON v_pricing_costos_proveedor, v_pricing_lista_precios, v_pricing_pedidos,
    v_pricing_pedidos_detalle, v_pricing_productos, v_pricing_clientes,
    v_pricing_inventario_diario, v_pricing_ref_margen_minimo_linea TO centinela_ro;
