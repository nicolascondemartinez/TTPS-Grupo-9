import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import EstadoChip from '../../components/EstadoChip.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import Monto, { formatearUSD } from '../../components/Monto.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './pagos.css'

// Paciente: ve el presupuesto de su estudio y lo paga (escenario "Abonar el estudio").
// El pago es simulado y en un solo pago, con un cupón de descuento opcional. La obra social se suma después.
export default function PresupuestoPago() {
  const [estudios, setEstudios] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')

  const cargar = useCallback(() => {
    api.get('/presupuestos/mios')
      .then((d) => { setEstudios(d.estudios); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  useEffect(cargar, [cargar])

  return (
    <>
      <EncabezadoPagina etiqueta="Pagos" titulo="Presupuesto y pago" />

      {estado === 'cargando' && <p role="status">Cargando tu presupuesto…</p>}
      {estado === 'error' && <p role="alert" className="pagos__error">{error}</p>}
      {estado === 'listo' && estudios.length === 0 && (
        <Tarjeta><p>Todavía no tenés estudios. Cuando tu médico te dé de alta uno, vas a ver acá el presupuesto.</p></Tarjeta>
      )}
      {estado === 'listo' && (
        <div className="pagos__lista">
          {estudios.map((e) => <EstudioAPagar key={e.estudio_id} estudio={e} alPagar={cargar} />)}
        </div>
      )}
    </>
  )
}

function EstudioAPagar({ estudio, alPagar }) {
  const navigate = useNavigate()
  const notificar = useNotificar()
  const [confirmando, setConfirmando] = useState(false)
  const [pagando, setPagando] = useState(false)
  const [error, setError] = useState('')
  const [codigo, setCodigo] = useState('')            // lo que escribe el paciente
  const [cupon, setCupon] = useState(null)            // el cupón ya validado, con su descuento
  const [validando, setValidando] = useState(false)
  const [errorCupon, setErrorCupon] = useState('')
  const { presupuesto } = estudio
  const fecha = new Date(estudio.creado_at).toLocaleDateString('es-AR')
  const aPagar = cupon ? cupon.monto_a_pagar : presupuesto?.monto_total   // con cupón, el total ya descontado

  // le pregunta al back cuánto descuenta el cupón; todavía no lo usa
  const aplicarCupon = async (ev) => {
    ev.preventDefault()   // que el form no recargue la página
    setValidando(true)
    setErrorCupon('')
    try {
      setCupon(await api.post(`/estudios/${estudio.estudio_id}/cupon/validar`, { codigo_cupon: codigo }))
    } catch (e) {
      setErrorCupon(mensajeDeError(e))
    } finally {
      setValidando(false)
    }
  }

  const quitarCupon = () => { setCupon(null); setCodigo('') }

  const pagar = async () => {
    setConfirmando(false)
    setPagando(true)
    setError('')
    try {
      // si hay cupón va en el cuerpo, y recién ahí el back lo marca como usado
      await api.post(`/estudios/${estudio.estudio_id}/pagos`, cupon ? { codigo_cupon: cupon.codigo } : undefined)
      notificar('Pago registrado. Ya podés sacar tu turno.')
      alPagar()
    } catch (e) {
      setError(mensajeDeError(e))
    } finally {
      setPagando(false)
    }
  }

  return (
    <Tarjeta titulo="Exoma clínico" subtitulo={`Estudio pedido el ${fecha}`} filo={estudio.estado === 'creado' && !!presupuesto}>
      <div><EstadoChip estado={estudio.estado} /></div>

      {!presupuesto && (
        <p className="pagos__texto">Tu presupuesto todavía no está listo. Te avisamos por mail cuando lo esté.</p>
      )}

      {presupuesto && <Desglose presupuesto={presupuesto} cupon={cupon} />}

      {presupuesto && estudio.estado === 'creado' && (
        <>
          {!cupon ? (
            <form className="pagos__cupon" onSubmit={aplicarCupon}>
              <Campo
                etiqueta="¿Tenés un cupón de descuento?" placeholder="Código del cupón" value={codigo}
                onChange={(e) => setCodigo(e.target.value)} error={errorCupon}
              />
              <Boton type="submit" variante="secundario" disabled={!codigo.trim() || validando}>
                {validando ? 'Validando…' : 'Aplicar'}
              </Boton>
            </form>
          ) : (
            <div className="pagos__acciones">
              <p className="pagos__texto">Cupón aplicado. Se usa cuando confirmes el pago.</p>
              <Boton variante="ghost" onClick={quitarCupon} disabled={pagando}>Quitar cupón</Boton>
            </div>
          )}
          <p className="pagos__texto">El pago es en un solo pago e incluye la extracción de sangre.</p>
          <div className="pagos__acciones">
            <Boton onClick={() => setConfirmando(true)} disabled={pagando}>
              {pagando ? 'Procesando…' : `Pagar ${formatearUSD(aPagar)}`}
            </Boton>
          </div>
        </>
      )}

      {estudio.estado === 'pagado' && (
        <div className="pagos__acciones">
          <p className="pagos__texto">Tu estudio está pago. El siguiente paso es sacar el turno para la extracción.</p>
          <Boton variante="secundario" onClick={() => navigate('/paciente/turno')}>Sacar turno</Boton>
        </div>
      )}

      {error && <p role="alert" className="pagos__error">{error}</p>}

      {presupuesto && (
        <ModalConfirmacion
          abierto={confirmando} titulo="¿Confirmás el pago?" textoConfirmar="Pagar"
          onConfirmar={pagar} onCancelar={() => setConfirmando(false)}
        >
          Vas a pagar <Monto valor={aPagar} /> por tu exoma clínico{cupon && ', con el cupón aplicado'}. Por ahora el pago es simulado.
        </ModalConfirmacion>
      )}
    </Tarjeta>
  )
}

function Desglose({ presupuesto, cupon }) {
  const adicionales = presupuesto.genes_adicionales
  const subtotalAdicionales = Number(presupuesto.precio_gen_adicional) * adicionales
  return (
    <dl className="pagos__desglose">
      <div>
        <dt>Estudio (hasta {presupuesto.genes_incluidos} genes)</dt>
        <dd><Monto valor={presupuesto.precio_base} /></dd>
      </div>
      {adicionales > 0 && (
        <div>
          <dt>{adicionales} {adicionales === 1 ? 'gen adicional' : 'genes adicionales'} × <Monto valor={presupuesto.precio_gen_adicional} /></dt>
          <dd><Monto valor={subtotalAdicionales} /></dd>
        </div>
      )}
      {/* con cupón, el total pasa a ser subtotal y abajo va el descuento */}
      <div className={cupon ? undefined : 'pagos__total'}>
        <dt>{cupon ? 'Subtotal' : 'Total'} ({presupuesto.cantidad_genes} genes)</dt>
        <dd><Monto valor={presupuesto.monto_total} /></dd>
      </div>
      {cupon && (
        <>
          <div className="pagos__descuento">
            <dt>Cupón {cupon.codigo} ({Number(cupon.descuento_porcentaje).toLocaleString('es-AR')} %)</dt>
            <dd>− <Monto valor={cupon.descuento} /></dd>
          </div>
          <div className="pagos__total">
            <dt>Total a pagar</dt>
            <dd><Monto valor={cupon.monto_a_pagar} /></dd>
          </div>
        </>
      )}
    </dl>
  )
}