// Historial de cambios (auditoría). items: [{ id, titulo, fecha, usuario }], del más reciente al más viejo.
// Con conUsuario={false} muestra solo la fecha (cuando no se informa quién hizo el cambio).
export default function LineaDeTiempo({ items, conUsuario = true }) {
  return (
    <ol className="linea-tiempo">
      {items.map((item) => (
        <li key={item.id} className="linea-tiempo__item">
          <span className="linea-tiempo__eje" aria-hidden="true">
            <span className="linea-tiempo__punto" />
            <span className="linea-tiempo__linea" />
          </span>
          <span className="linea-tiempo__texto">
            <span className="linea-tiempo__titulo">{item.titulo}</span>
            <span className="linea-tiempo__detalle">{conUsuario ? `${item.fecha} · ${item.usuario ?? 'Sistema'}` : item.fecha}</span>
          </span>
        </li>
      ))}
    </ol>
  )
}
