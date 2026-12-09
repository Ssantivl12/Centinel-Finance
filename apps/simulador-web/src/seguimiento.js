export function prepararSeguimiento(episodios) {
  return episodios.map((episodio) => ({
    ...episodio,
    hitos: episodio.hitos.map((hito) => ({ ...hito, tiempo: Date.parse(hito.hecho.disponible_en) })),
  }));
}

export function seguimientoAlCorte(episodios, corte) {
  const grupos = { pendiente: [], resuelta: [], otros: [] };
  for (const episodio of episodios) {
    if (episodio.hitos[0].tiempo > corte) continue;
    const hitos = episodio.hitos.filter((hito) => hito.tiempo <= corte);
    const estado = (hitos.length === episodio.hitos.length && episodio.cierre) || "pendiente";
    const grupo = estado === "impacto" || estado === "sin_resolver" ? "otros" : estado;
    grupos[grupo].push({
      id: episodio.id, entidad: episodio.entidad, titulo: episodio.titulo, clase: episodio.clase,
      estado, hitos, ultimo: hitos.at(-1),
    });
  }
  // Antigüedad para los casos que todavía esperan atención y recencia para los cierres.
  grupos.pendiente.sort((a, b) => a.hitos[0].tiempo - b.hitos[0].tiempo);
  grupos.resuelta.sort((a, b) => b.ultimo.tiempo - a.ultimo.tiempo);
  grupos.otros.sort((a, b) => b.ultimo.tiempo - a.ultimo.tiempo);
  return grupos;
}
