import { useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import DetalleEstudio, { fecha } from '../../components/DetalleEstudio.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import EstadoChip from '../../components/EstadoChip.jsx'
import { useSesion } from '../../sesion/SesionContext.jsx'
import { mensajeDeError } from '../acceso/errores.js'

// Paciente: su historial de estudios (escenario "Consultar el historial de estudios"), el más nuevo primero. Cada
// estudio es un desplegable con su fecha, estado y patologías; el más nuevo arranca abierto.
export default function MisEstudios() {
  const { usuario } = useSesion()
  const [estudios, setEstudios] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    if (!usuario?.id) return
    api.get(`/pacientes/${usuario.id}/estudios`).then((d) => setEstudios(d.estudios)).catch((e) => setError(mensajeDeError(e)))
  }, [usuario?.id])

  return (
    <>
      <EncabezadoPagina etiqueta="Paciente" titulo="Mis estudios" />
      {error && <p role="alert" className="detalle-estudio__error">{error}</p>}
      {!estudios && !error && <p role="status">Cargando tus estudios…</p>}
      {estudios?.length === 0 && <p className="detalle-estudio__suave">Todavía no tenés estudios.</p>}
      <div className="mis-estudios">
        {estudios?.map((e, i) => (
          <details key={e.id} className="mis-estudios__estudio" open={i === 0}>
            <summary className="mis-estudios__resumen">
              <span className="mis-estudios__titulo">Estudio del {fecha(e.fecha_alta)}</span>
              <EstadoChip estado={e.estado} />
              <span className="detalle-estudio__suave">{e.patologias.join(', ')}</span>
            </summary>
            <div className="mis-estudios__contenido">
              <DetalleEstudio estudio={e} />
            </div>
          </details>
        ))}
      </div>
    </>
  )
}
