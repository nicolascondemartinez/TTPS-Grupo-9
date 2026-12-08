import { useState } from 'react'
import { ESTADOS_ESTUDIO } from '../constants/estados.js'
import { api } from '../api/client.js'
import { mensajeDeError } from '../pages/acceso/errores.js'
import { useNotificar } from './Notificaciones.jsx'
import Chip from './Chip.jsx'
import EstadoChip from './EstadoChip.jsx'
import LineaDeTiempo from './LineaDeTiempo.jsx'
import Tarjeta from './Tarjeta.jsx'
import './detalle-estudio.css'

const RESULTADO = { positivo: 'Positivo', negativo: 'Negativo' }
export const fecha = (iso) => (iso ? new Date(iso).toLocaleDateString('es-AR') : '—')
const fechaHora = (iso) => new Date(iso).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' })
const plural = (n, uno, varios) => `${n} ${n === 1 ? uno : varios}`

// Detalle de un estudio (escenario "Consultar el historial de estudios"): resumen, análisis y recorrido de estados,
// cada uno en su tarjeta. Lo usan el médico (Estudios → detalle) y el paciente (Mis estudios) con lo que devuelve el
// backend, que ya decide qué ve cada uno (al paciente no le llega la lista de genes).
//
//   <DetalleEstudio estudio={estudio} />
export default function DetalleEstudio({ estudio }) {
  const recorrido = [...estudio.recorrido].reverse().map((p, i) => ({
    id: i, titulo: ESTADOS_ESTUDIO[p.estado]?.texto ?? p.estado, fecha: fechaHora(p.fecha),
  }))

  return (
    <div className="detalle-estudio">
      <Tarjeta titulo="Resumen">
        <dl className="detalle-estudio__datos">
          <dt>Estado</dt>
          <dd className="detalle-estudio__chips">
            <EstadoChip estado={estudio.estado} />
            {estudio.es_pompe_urgente && <Chip tipo="atencion">Pompe urgente</Chip>}
          </dd>
          <dt>Alta</dt>
          <dd>{fecha(estudio.fecha_alta)}</dd>
          <dt>Médico</dt>
          <dd>{estudio.medico.nombre} {estudio.medico.apellido}</dd>
          <dt>Patologías</dt>
          <dd>{estudio.patologias.join(', ')}</dd>
        </dl>
      </Tarjeta>

      <Tarjeta titulo="Análisis" subtitulo="El original y los re-análisis sobre el mismo exoma">
        <ul className="detalle-estudio__analisis">
          {estudio.analisis.map((a) => (
            <Analisis key={a.id} analisis={a} codigo={estudio.id.slice(0, 8).toUpperCase()} />
          ))}
        </ul>
      </Tarjeta>

      <Tarjeta titulo="Recorrido" subtitulo="Cada estado por el que pasó el estudio">
        <LineaDeTiempo items={recorrido} conUsuario={false} />
      </Tarjeta>
    </div>
  )
}

function Analisis({ analisis: a, codigo }) {
  const notificar = useNotificar()
  const [verGenes, setVerGenes] = useState(false)

  async function descargarInforme() {
    try {
      await api.descargar(`/analisis/${a.id}/informe.pdf`, `informe-${codigo}-v${a.numero}.pdf`)
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    }
  }
  return (
    <li className="detalle-estudio__item">
      <div className="detalle-estudio__cabecera">
        <strong>{a.numero === 1 ? 'Análisis original' : `Re-análisis ${a.numero - 1}`}</strong>
        <span className="detalle-estudio__suave">pedido el {fecha(a.solicitado_at)}</span>
      </div>
      <p>
        {a.patologias.length ? a.patologias.join(', ') : 'Sin patologías nuevas'}
        {' · '}{plural(a.cantidad_genes, 'gen', 'genes')}
        {a.incluye_hallazgos_secundarios && ' · con hallazgos secundarios'}
        {a.genes && (
          <>
            {' · '}
            <button type="button" className="detalle-estudio__ver" onClick={() => setVerGenes((v) => !v)} aria-expanded={verGenes}>
              {verGenes ? 'Ocultar genes' : 'Ver genes'}
            </button>
          </>
        )}
      </p>
      {verGenes && <div className="detalle-estudio__chips">{a.genes.map((g) => <Chip key={g.simbolo}>{g.simbolo}</Chip>)}</div>}
      <p>
        {a.resultado
          ? <>Resultado: <strong>{RESULTADO[a.resultado]}</strong> <span className="detalle-estudio__suave">({fecha(a.finalizado_at)})</span></>
          : <span className="detalle-estudio__suave">Sin resultado todavía</span>}
        {a.tiene_informe && (
          <>
            {' · '}
            <button type="button" className="detalle-estudio__ver" onClick={descargarInforme}
              aria-label={`Descargar el informe del ${a.numero === 1 ? 'análisis original' : `re-análisis ${a.numero - 1}`}`}>
              Descargar informe
            </button>
          </>
        )}
      </p>
    </li>
  )
}
