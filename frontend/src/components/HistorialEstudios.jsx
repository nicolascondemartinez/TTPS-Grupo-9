import { useEffect, useState } from 'react'
import { api } from '../api/client.js'
import { mensajeDeError } from '../pages/acceso/errores.js'
import Boton from './Boton.jsx'
import Chip from './Chip.jsx'
import EstadoChip from './EstadoChip.jsx'
import { useNotificar } from './Notificaciones.jsx'
import Tarjeta from './Tarjeta.jsx'
import './historial-estudios.css'

const fecha = (iso) => new Date(iso).toLocaleDateString('es-AR')

// Lista de estudios con la descarga del informe: el último por estudio y, si hubo re-análisis, cada versión.
// mostrarPaciente: para el médico, que ve estudios de varios pacientes.
export default function HistorialEstudios({ mostrarPaciente = false, textoVacio }) {
  const notificar = useNotificar()
  const [estudios, setEstudios] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')

  useEffect(() => {
    api.get('/estudios/historial')
      .then((d) => { setEstudios(d.estudios); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  async function descargar(ruta, nombre) {
    try {
      await api.descargar(ruta, nombre)
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    }
  }

  if (estado === 'cargando') return <p role="status">Cargando estudios…</p>
  if (estado === 'error') return <p role="alert" className="historial__error">{error}</p>
  if (estudios.length === 0) return <Tarjeta><p>{textoVacio}</p></Tarjeta>

  return (
    <div className="historial__lista">
      {estudios.map((e) => (
        <EstudioConInforme key={e.estudio_id} estudio={e} mostrarPaciente={mostrarPaciente} descargar={descargar} />
      ))}
    </div>
  )
}

function EstudioConInforme({ estudio, mostrarPaciente, descargar }) {
  const { informes } = estudio
  const codigo = estudio.estudio_id.slice(0, 8).toUpperCase()
  const versiones = [...informes].reverse() // la más nueva primero

  return (
    <Tarjeta
      titulo={mostrarPaciente ? estudio.paciente : `Estudio ${codigo}`}
      subtitulo={`${mostrarPaciente ? `Estudio ${codigo} · DNI ${estudio.dni} · ` : ''}Pedido el ${fecha(estudio.creado_at)}`}
    >
      <div><EstadoChip estado={estudio.estado} /></div>

      {informes.length === 0 && <p className="historial__texto">Todavía no hay un informe disponible.</p>}

      {informes.length > 0 && (
        <div>
          <Boton onClick={() => descargar(`/estudios/${estudio.estudio_id}/informe.pdf`, `informe-${codigo}.pdf`)}>
            {informes.length > 1 ? 'Descargar último informe' : 'Descargar informe'}
          </Boton>
        </div>
      )}

      {informes.length > 1 && (
        <ul className="historial__versiones" aria-label={`Versiones del informe del estudio ${codigo}`}>
          {versiones.map((v, i) => (
            <li key={v.analisis_id} className="historial__version">
              <span>
                <strong>Versión {v.numero}</strong>
                {v.es_reanalisis ? ' · re-análisis' : ' · original'}{v.generado_at && ` · ${fecha(v.generado_at)}`}
              </span>
              {i === 0 && <Chip tipo="listo">Última</Chip>}
              <Boton
                variante="ghost"
                onClick={() => descargar(`/analisis/${v.analisis_id}/informe.pdf`, `informe-${codigo}-v${v.numero}.pdf`)}
                aria-label={`Descargar la versión ${v.numero} del informe del estudio ${codigo}`}
              >
                Descargar
              </Boton>
            </li>
          ))}
        </ul>
      )}
    </Tarjeta>
  )
}