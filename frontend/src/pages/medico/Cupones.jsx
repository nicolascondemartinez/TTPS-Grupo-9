import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import TablaCupones, { codigoLegible, sePuedeImprimir } from '../../components/TablaCupones.jsx'
import { mensajeDeError } from '../acceso/errores.js'

// Para el médico, un cupón "asignado a médico" es uno que todavía puede dar
const TEXTOS = { medico: { texto: 'Para asignar', tipo: 'neutro' } }

// Médico tratante: los cupones que le asignó la gerencia médica. Se los asigna a sus pacientes (LEL "Asignar cupón"),
// que reciben un aviso y un mail con el código para usarlo al pagar. Cada paciente puede recibir un solo cupón.
export default function CuponesMedico() {
  const notificar = useNotificar()
  const [cupones, setCupones] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const [asignando, setAsignando] = useState(null)

  const cargar = useCallback(() => (
    api.get('/cupones')
      .then((d) => { setCupones(d.cupones); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  ), [])

  useEffect(() => { cargar() }, [cargar])

  async function descargar(c) {
    try {
      await api.descargar(`/cupones/${c.codigo}/cupon.pdf`, `cupon-${c.codigo}.pdf`)
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    }
  }

  const conCupon = new Set(cupones.filter((c) => c.paciente).map((c) => c.paciente.id))
  return (
    <>
      <EncabezadoPagina etiqueta="Médico tratante" titulo="Cupones" />
      <div className="cupones">
        <p className="cupones__suave">
          Los cupones de descuento que te asignó la gerencia médica. Al asignarle uno a un paciente, le llega el código por
          aviso y por mail. Cada paciente puede recibir un solo cupón.
        </p>
        {estado === 'cargando' && <p role="status">Cargando cupones…</p>}
        {estado === 'error' && <p role="alert" className="cupones__error">{error}</p>}
        {estado === 'listo' && (
          <TablaCupones
            cupones={cupones}
            textos={TEXTOS}
            vacio="Todavía no tenés cupones asignados."
            acciones={(c) => (
              <>
                {c.estado === 'medico' && <Boton variante="secundario" onClick={() => setAsignando(c)}>Asignar a paciente</Boton>}
                {sePuedeImprimir(c) && (
                  <Boton variante="ghost" onClick={() => descargar(c)} aria-label={`Descargar el PDF del cupón ${c.codigo}`}>PDF</Boton>
                )}
              </>
            )}
          />
        )}
      </div>

      <AsignarAPaciente cupon={asignando} conCupon={conCupon} onCerrar={() => setAsignando(null)}
        alAsignar={() => { setAsignando(null); cargar() }} />
    </>
  )
}

function AsignarAPaciente({ cupon, conCupon, onCerrar, alAsignar }) {
  const notificar = useNotificar()
  const [pacientes, setPacientes] = useState(null)
  const [pacienteId, setPacienteId] = useState('')
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    if (!cupon || pacientes) return
    // solo los que dio de alta: a los que lo autorizaron no les asigna cupones
    api.get('/pacientes').then((d) => setPacientes(d.pacientes.filter((p) => p.a_cargo))).catch((e) => setError(mensajeDeError(e)))
  }, [cupon, pacientes])

  useEffect(() => { setPacienteId(''); setError('') }, [cupon])

  async function asignar() {
    if (!pacienteId) { setError('Elegí un paciente'); return }
    setEnviando(true)
    try {
      await api.post(`/cupones/${cupon.codigo}/paciente`, { paciente_id: pacienteId })
      const p = pacientes.find((x) => x.id === pacienteId)
      notificar(`Cupón ${codigoLegible(cupon.codigo)} asignado a ${p.nombre} ${p.apellido}. Le llegó el código por aviso y por mail.`)
      alAsignar()
    } catch (e) {
      setError(mensajeDeError(e))
    } finally {
      setEnviando(false)
    }
  }

  const opciones = [
    { valor: '', texto: pacientes ? 'Elegí un paciente' : 'Cargando pacientes…' },
    ...(pacientes ?? []).map((p) => ({
      valor: p.id,
      texto: `${p.apellido}, ${p.nombre} (DNI ${p.dni})${conCupon.has(p.id) ? ' · ya tiene cupón' : ''}`,
      deshabilitada: conCupon.has(p.id),
    })),
  ]
  return (
    <ModalConfirmacion abierto={Boolean(cupon)} titulo="Asignar a un paciente" textoConfirmar={enviando ? 'Asignando…' : 'Asignar'}
      onConfirmar={enviando ? () => {} : asignar} onCancelar={onCerrar}>
      {cupon && (
        <>
          <p className="cupones__suave">
            Cupón {codigoLegible(cupon.codigo)} del {cupon.descuento_porcentaje} %. El paciente lo usa al pagar el estudio.
            Una vez asignado no se puede cambiar.
          </p>
          <Campo etiqueta="Paciente" opciones={opciones} value={pacienteId} error={error}
            onChange={(e) => { setPacienteId(e.target.value); setError('') }} />
        </>
      )}
    </ModalConfirmacion>
  )
}
