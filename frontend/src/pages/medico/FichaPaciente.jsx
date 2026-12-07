import { useEffect, useState } from 'react'
import { Link, useNavigate, useParams } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import EstadoChip from '../../components/EstadoChip.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './pacientes.css'

const SOSPECHA = { clinica: 'Clínica', familiar: 'Familiar' }
const fecha = (iso) => (iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString('es-AR') : '—')

function edad(nacimiento) {
  const n = new Date(`${nacimiento}T12:00:00`)
  const hoy = new Date()
  let anios = hoy.getFullYear() - n.getFullYear()
  if (hoy.getMonth() < n.getMonth() || (hoy.getMonth() === n.getMonth() && hoy.getDate() < n.getDate())) anios -= 1
  if (anios > 0) return anios === 1 ? '1 año' : `${anios} años`
  const meses = Math.max(0, (hoy.getFullYear() - n.getFullYear()) * 12 + hoy.getMonth() - n.getMonth()
    - (hoy.getDate() < n.getDate() ? 1 : 0))
  return meses === 1 ? '1 mes' : `${meses} meses`
}

const nombreMedico = (m) => `${m.apellido}, ${m.nombre} (MP ${m.matricula})`

// Médico: ficha del paciente, de solo lectura. La ven el médico que lo dio de alta y los médicos que el paciente
// autorizó; estos últimos ven todo pero no hacen cambios. Los familiares no se listan: se ven en el familiograma.
export default function FichaPaciente() {
  const { id } = useParams()
  const navigate = useNavigate()
  const notificar = useNotificar()
  const [paciente, setPaciente] = useState(null)
  const [estudios, setEstudios] = useState(null)
  const [error, setError] = useState('')

  useEffect(() => {
    api.get(`/pacientes/${id}`).then(setPaciente).catch((e) => setError(mensajeDeError(e)))
    api.get(`/pacientes/${id}/estudios`).then((d) => setEstudios(d.estudios)).catch(() => setEstudios([]))
  }, [id])

  async function descargarFamiliograma() {
    try {
      await api.descargar(`/pacientes/${id}/familiograma`, `familiograma-${paciente.apellido}-${paciente.dni}.svg`)
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    }
  }

  async function reenviarCredenciales() {
    try {
      const { credenciales_enviadas: enviado } = await api.post(`/pacientes/${id}/credenciales`)
      if (enviado) notificar(`Le reenviamos el usuario y una contraseña nueva a ${paciente.nombre} ${paciente.apellido}.`)
      else notificar('No pudimos enviar el mail. Intentá de nuevo en unos minutos.', 'error')
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    }
  }

  const p = paciente
  return (
    <>
      <Link to="/medico/pacientes" className="estudios__volver">← Pacientes</Link>
      <EncabezadoPagina etiqueta={p ? `DNI ${p.dni}` : 'Médico tratante'} titulo={p ? `${p.apellido}, ${p.nombre}` : 'Paciente'}>
        {p?.a_cargo && p.primer_ingreso_pendiente && (
          <Boton variante="secundario" onClick={reenviarCredenciales}>Reenviar credenciales</Boton>
        )}
        {p?.a_cargo && !p.tiene_estudio_en_curso && (
          <Boton onClick={() => navigate(`/medico/estudios/nuevo?paciente=${id}`)}>Nuevo estudio</Boton>
        )}
      </EncabezadoPagina>

      {error && <p role="alert" className="pacientes__error">{error}</p>}
      {!p && !error && <p role="status">Cargando paciente…</p>}
      {p && (
        <div className="ficha">
          {!p.a_cargo && (
            <p className="ficha__aviso" role="note">
              Ves esta ficha porque el paciente te autorizó. Los cambios (estudios, re-análisis, cupones) los hace su
              médico tratante: {nombreMedico(p.medico_alta)}.
            </p>
          )}

          <Tarjeta titulo="Datos del paciente">
            <dl className="ficha__datos">
              <div><dt>Nacimiento</dt><dd>{fecha(p.fecha_nacimiento)} ({edad(p.fecha_nacimiento)})</dd></div>
              <div><dt>Correo</dt><dd>{p.correo}</dd></div>
              <div><dt>Teléfono</dt><dd>{p.telefono || '—'}</dd></div>
              <div><dt>Alta</dt><dd>{fecha(p.fecha_alta)}</dd></div>
              <div><dt>Médico tratante</dt><dd>{nombreMedico(p.medico_alta)}</dd></div>
              <div><dt>Acceso al sistema</dt><dd>{p.primer_ingreso_pendiente ? 'Pendiente de primer ingreso' : 'Ya ingresó'}</dd></div>
            </dl>
          </Tarjeta>

          <Tarjeta titulo="Diagnóstico presuntivo" subtitulo={`Sospecha ${SOSPECHA[p.tipo_sospecha].toLowerCase()}`}>
            <ul className="ficha__chips" aria-label="Patologías sospechadas">
              {p.patologias.map((nombre) => <li key={nombre}><Chip tipo="atencion">{nombre}</Chip></li>)}
            </ul>
            <h3 className="ficha__subtitulo">Síntomas</h3>
            {p.sintomas.length ? (
              <ul className="ficha__chips" aria-label="Síntomas">
                {p.sintomas.map((s) => <li key={s.snomed_code}><Chip>{s.termino}</Chip></li>)}
              </ul>
            ) : <p className="pacientes__suave">Sin síntomas cargados.</p>}
          </Tarjeta>

          <Tarjeta titulo="Historia clínica" subtitulo="Transcripta y confirmada en el alta">
            <p className="ficha__historia">{p.historia_clinica}</p>
          </Tarjeta>

          <Tarjeta titulo="Familiograma" subtitulo="Los familiares cargados en el alta, con sus diagnósticos">
            {p.tiene_familiograma
              ? <div><Boton variante="secundario" onClick={descargarFamiliograma}>Descargar familiograma</Boton></div>
              : <p className="pacientes__suave">El paciente no tiene familiograma.</p>}
          </Tarjeta>

          <Tarjeta titulo="Estudios">
            {estudios === null && <p role="status">Cargando estudios…</p>}
            {estudios?.length === 0 && <p className="pacientes__suave">Todavía no tiene estudios.</p>}
            {estudios?.length > 0 && (
              <ul className="ficha__estudios">
                {estudios.map((e) => (
                  <li key={e.id}>
                    <Link to={`/medico/estudios/${e.id}`} className="pacientes__enlace">
                      {e.patologias.join(', ')} · {fecha(e.fecha_alta)}
                    </Link>
                    <EstadoChip estado={e.estado} />
                    {e.es_pompe_urgente && <Chip tipo="atencion">Pompe urgente</Chip>}
                  </li>
                ))}
              </ul>
            )}
          </Tarjeta>
        </div>
      )}
    </>
  )
}
