SET search_path TO centinela;
CREATE OR REPLACE VIEW v_eventos_pedidos AS
SELECT pedido_id, fecha, cliente_id, vendedor_id, ciudad, estado, canal FROM pedidos;
CREATE OR REPLACE VIEW v_lineas_cliente AS
SELECT p.pedido_id, p.fecha, p.cliente_id, p.estado, d.sku, d.cantidad,
       d.precio_unitario, d.descuento_pct, d.valor_neto, d.costo_unitario,
       d.aprobacion_especial, pr.linea, pr.clase_abc,
       pr.proveedor_id, p.canal, p.vendedor_id
FROM pedidos p JOIN pedidos_detalle d USING(pedido_id) JOIN productos pr USING(sku);
GRANT SELECT ON v_eventos_pedidos, v_lineas_cliente TO centinela_ro;
