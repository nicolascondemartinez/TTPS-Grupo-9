import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import DetalleEstudio from '../../components/DetalleEstudio.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './pacientes.css'

// Médico tratante: detalle de un estudio (resumen, análisis y recorrido). Si está Finalizado, desde acá se pide el
// re-análisis.
export default function EstudioDetalle() {
  const { id } = useParams()
  const navigate = useNavigate()
  const [estudio, setEstudio] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get(`/estudios/${id}`).then(setEstudio).catch((e) => setError(mensajeDeError(e)))
  }, [id])

  const paciente = estudio?.paciente
  return (
    <>
      <Link to="/medico/estudios" className="estudios__volver">← Estudios</Link>
      <EncabezadoPagina etiqueta={paciente ? `DNI ${paciente.dni}` : 'Médico tratante'}
        titulo={paciente ? `Estudio de ${paciente.apellido}, ${paciente.nombre}` : 'Estudio'}>
        {estudio?.puede_pedir_reanalisis && (
          <Boton onClick={() => navigate(`/medico/estudios/${id}/reanalisis`)}>Pedir re-análisis</Boton>
        )}
      </EncabezadoPagina>
      {error && <p role="alert" className="pacientes__error">{error}</p>}
      {!estudio && !error && <p role="status">Cargando estudio…</p>}
      {estudio && <DetalleEstudio estudio={estudio} />}
    </>
  )
}
