SET search_path TO centinela;

CREATE OR REPLACE VIEW v_facturas AS
SELECT factura_id, pedido_id, cliente_id, fecha_factura, fecha_vencimiento, valor_total FROM facturas;

CREATE OR REPLACE VIEW v_pagos AS
SELECT pago_id, factura_id, fecha_pago, valor FROM pagos;

CREATE OR REPLACE VIEW v_clientes_credito AS
SELECT cliente_id, segmento, region, vendedor_id, plazo_dias, cupo_credito FROM clientes;

GRANT SELECT ON v_facturas, v_pagos, v_clientes_credito TO centinela_ro;
