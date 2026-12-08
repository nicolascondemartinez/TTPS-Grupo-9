import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import TablaCupones, { codigoLegible, sePuedeImprimir } from '../../components/TablaCupones.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { ESTADOS_CUPON } from '../../constants/estados.js'
import { mensajeDeError } from '../acceso/errores.js'

const FILTROS = [
  { valor: 'todos', texto: 'Todos' },
  ...Object.entries(ESTADOS_CUPON).map(([valor, { texto }]) => ({ valor, texto })),
]

// Gerente médico: genera cupones de descuento en el módulo de cupones y se los asigna a los médicos tratantes
// (escenario "Generar el cupón de descuento"). Después cada médico se los asigna a sus pacientes.
export default function Cupones() {
  const notificar = useNotificar()
  const [cupones, setCupones] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const [filtro, setFiltro] = useState('todos')
  const [asignando, setAsignando] = useState(null) // el cupón que se está por asignar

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

  const filas = filtro === 'todos' ? cupones : cupones.filter((c) => c.estado === filtro)
  return (
    <>
      <EncabezadoPagina etiqueta="Gerencia médica" titulo="Cupones" />
      <div className="cupones">
        <GenerarCupones alGenerar={cargar} />

        {estado === 'cargando' && <p role="status">Cargando cupones…</p>}
        {estado === 'error' && <p role="alert" className="cupones__error">{error}</p>}
        {estado === 'listo' && (
          <>
            <div className="cupones__filtro">
              <Campo etiqueta="Estado" opciones={FILTROS} value={filtro} onChange={(e) => setFiltro(e.target.value)} />
            </div>
            <TablaCupones
              cupones={filas}
              conMedico
              vacio={cupones.length ? 'No hay cupones en ese estado.' : 'Todavía no generaste cupones.'}
              acciones={(c) => (
                <>
                  {c.estado === 'disponible' && <Boton variante="secundario" onClick={() => setAsignando(c)}>Asignar a médico</Boton>}
                  {sePuedeImprimir(c) && (
                    <Boton variante="ghost" onClick={() => descargar(c)} aria-label={`Descargar el PDF del cupón ${c.codigo}`}>PDF</Boton>
                  )}
                </>
              )}
            />
          </>
        )}
      </div>

      <AsignarAMedico cupon={asignando} onCerrar={() => setAsignando(null)}
        alAsignar={() => { setAsignando(null); cargar() }} />
    </>
  )
}

function GenerarCupones({ alGenerar }) {
  const notificar = useNotificar()
  const [descuento, setDescuento] = useState('')
  const [cantidad, setCantidad] = useState('1')
  const [errores, setErrores] = useState({})
  const [enviando, setEnviando] = useState(false)

  async function generar(ev) {
    ev.preventDefault()
    setErrores({})
    setEnviando(true)
    try {
      const d = await api.post('/cupones', { descuento_porcentaje: Number(descuento), cantidad: Number(cantidad) })
      const n = d.cupones.length
      notificar(n === 1 ? `Se generó 1 cupón del ${descuento} %.` : `Se generaron ${n} cupones del ${descuento} %.`)
      setDescuento('')
      setCantidad('1')
      alGenerar()
    } catch (e) {
      const campos = e.data?.error?.detalle?.campos
      if (campos) setErrores(Object.fromEntries(campos.map((c) => [c.campo, c.problema])))
      else notificar(mensajeDeError(e), 'error')
    } finally {
      setEnviando(false)
    }
  }

  return (
    <Tarjeta titulo="Generar cupones" subtitulo="Los genera el módulo de cupones y vencen a los 30 días.">
      <form className="cupones__generar" onSubmit={generar} noValidate>
        <Campo etiqueta="Descuento (%)" type="number" min="0.01" max="100" step="0.01" required value={descuento}
          onChange={(e) => setDescuento(e.target.value)} error={errores.descuento_porcentaje} />
        <Campo etiqueta="Cantidad" type="number" min="1" max="1000" step="1" required value={cantidad}
          onChange={(e) => setCantidad(e.target.value)} error={errores.cantidad} />
        <Boton type="submit" disabled={enviando || !descuento || !cantidad}>{enviando ? 'Generando…' : 'Generar'}</Boton>
      </form>
    </Tarjeta>
  )
}

function AsignarAMedico({ cupon, onCerrar, alAsignar }) {
  const notificar = useNotificar()
  const [medicos, setMedicos] = useState(null)
  const [medicoId, setMedicoId] = useState('')
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  useEffect(() => {
    if (!cupon || medicos) return
    api.get('/medicos').then((d) => setMedicos(d.medicos)).catch((e) => setError(mensajeDeError(e)))
  }, [cupon, medicos])

  useEffect(() => { setMedicoId(''); setError('') }, [cupon])

  async function asignar() {
    if (!medicoId) { setError('Elegí un médico'); return }
    setEnviando(true)
    try {
      await api.post(`/cupones/${cupon.codigo}/medico`, { medico_id: medicoId })
      const m = medicos.find((x) => x.id === medicoId)
      notificar(`Cupón ${codigoLegible(cupon.codigo)} asignado a ${m.nombre} ${m.apellido}.`)
      alAsignar()
    } catch (e) {
      setError(mensajeDeError(e))
    } finally {
      setEnviando(false)
    }
  }

  const opciones = [
    { valor: '', texto: medicos ? 'Elegí un médico' : 'Cargando médicos…' },
    ...(medicos ?? []).map((m) => ({ valor: m.id, texto: `${m.apellido}, ${m.nombre} (${m.matricula})` })),
  ]
  return (
    <ModalConfirmacion abierto={Boolean(cupon)} titulo="Asignar a un médico" textoConfirmar={enviando ? 'Asignando…' : 'Asignar'}
      onConfirmar={enviando ? () => {} : asignar} onCancelar={onCerrar}>
      {cupon && (
        <>
          <p className="cupones__suave">Cupón {codigoLegible(cupon.codigo)} del {cupon.descuento_porcentaje} %. Una vez asignado no se puede cambiar.</p>
          <Campo etiqueta="Médico" opciones={opciones} value={medicoId} error={error}
            onChange={(e) => { setMedicoId(e.target.value); setError('') }} />
        </>
      )}
    </ModalConfirmacion>
  )
}
