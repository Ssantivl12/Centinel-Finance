"""Módulo de precios y descuentos de Centinela.

Detecta alzas de costo sin ajuste de precio, descuentos fuera de política, precios distintos a la
lista y ventas bajo costo; arma el Decision Package con un modelo de precio (elasticidad) y deja la
decisión al humano. Produce los contratos compartidos de `contratos/` (Alerta, ConsultaRegistrada,
DecisionPackage); no define contratos propios. Guía: docs/modulos/precios-independiente/README.md
"""
