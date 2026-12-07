import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { useSesion } from '../../sesion/SesionContext.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './mis-medicos.css'

const nombre = (m) => `${m.nombre} ${m.apellido}`
const detalle = (m) => [m.especialidades.join(', '), `Matrícula ${m.matricula}`].filter(Boolean).join(' · ')
const fecha = (iso) => new Date(iso).toLocaleDateString('es-AR')

// Paciente: los médicos que pueden ver su historia clínica. Su médico tratante la ve siempre; además puede autorizar a
// otros médicos del sistema (por ejemplo, un especialista), que ven sus datos, estudios e informes pero no hacen
// cambios. La autorización no se puede quitar.
export default function MisMedicos() {
  const { usuario } = useSesion()
  const notificar = useNotificar()
  const [datos, setDatos] = useState(null)
  const [error, setError] = useState('')
  const [medicoId, setMedicoId] = useState('')
  const [errorCampo, setErrorCampo] = useState('')
  const [confirmando, setConfirmando] = useState(false)
  const [enviando, setEnviando] = useState(false)

  const cargar = useCallback(() => {
    if (!usuario?.id) return
    api.get(`/pacientes/${usuario.id}/medicos-autorizados`).then(setDatos).catch((e) => setError(mensajeDeError(e)))
  }, [usuario?.id])

  useEffect(() => { cargar() }, [cargar])

  const elegido = datos?.disponibles.find((m) => m.id === medicoId)

  function pedirConfirmacion(ev) {
    ev.preventDefault()
    if (!elegido) { setErrorCampo('Elegí un médico'); return }
    setConfirmando(true)
  }

  async function autorizar() {
    setEnviando(true)
    try {
      await api.post(`/pacientes/${usuario.id}/medicos-autorizados`, { medico_id: medicoId })
      notificar(`Autorizaste a ${nombre(elegido)} a ver tu historia clínica.`)
      setMedicoId('')
      setConfirmando(false)
      cargar()
    } catch (e) {
      setConfirmando(false)
      setErrorCampo(mensajeDeError(e))
    } finally {
      setEnviando(false)
    }
  }

  const opciones = [
    { valor: '', texto: datos?.disponibles.length ? 'Elegí un médico' : 'No hay otros médicos para autorizar' },
    ...(datos?.disponibles ?? []).map((m) => ({ valor: m.id, texto: `${m.apellido}, ${m.nombre} · ${detalle(m)}` })),
  ]

  return (
    <>
      <EncabezadoPagina etiqueta="Paciente" titulo="Mis médicos" />
      {error && <p role="alert" className="mis-medicos__error">{error}</p>}
      {!datos && !error && <p role="status">Cargando médicos…</p>}
      {datos && (
        <div className="mis-medicos">
          <p className="mis-medicos__suave">
            Estos médicos pueden ver tu historia clínica, tus estudios y tus informes. Los cambios (pedir estudios,
            re-análisis) los hace solo tu médico tratante.
          </p>

          <Tarjeta titulo="Tu médico tratante" subtitulo="El que te dio de alta en el sistema">
            <Medico medico={datos.medico_alta} />
          </Tarjeta>

          <Tarjeta titulo="Médicos autorizados">
            {datos.autorizados.length ? (
              <ul className="mis-medicos__lista">
                {datos.autorizados.map((m) => (
                  <li key={m.id}><Medico medico={m} nota={`Autorizado el ${fecha(m.autorizado_at)}`} /></li>
                ))}
              </ul>
            ) : <p className="mis-medicos__suave">Todavía no autorizaste a otros médicos.</p>}
          </Tarjeta>

          <Tarjeta titulo="Autorizar a otro médico" subtitulo="Por ejemplo, un especialista que te atiende">
            <form className="mis-medicos__form" onSubmit={pedirConfirmacion} noValidate>
              <Campo etiqueta="Médico" opciones={opciones} value={medicoId} error={errorCampo}
                disabled={!datos.disponibles.length}
                onChange={(e) => { setMedicoId(e.target.value); setErrorCampo('') }} />
              <Boton type="submit" disabled={!medicoId}>Autorizar</Boton>
            </form>
          </Tarjeta>
        </div>
      )}

      <ModalConfirmacion abierto={confirmando} titulo="¿Autorizar a este médico?"
        textoConfirmar={enviando ? 'Autorizando…' : 'Autorizar'}
        onConfirmar={enviando ? () => {} : autorizar} onCancelar={() => setConfirmando(false)}>
        {elegido && (
          <p className="mis-medicos__suave">
            {nombre(elegido)} va a poder ver tu historia clínica, tus estudios y tus informes. Le va a llegar un aviso.
            Por ahora la autorización no se puede quitar.
          </p>
        )}
      </ModalConfirmacion>
    </>
  )
}

function Medico({ medico, nota }) {
  return (
    <div className="mis-medicos__medico">
      <strong>{nombre(medico)}</strong>
      <span className="mis-medicos__suave">{detalle(medico)}</span>
      {nota && <span className="mis-medicos__suave">{nota}</span>}
    </div>
  )
}
