import { useCallback, useEffect, useRef, useState } from 'react'
import { useNavigate, useSearchParams } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import EstadoChip from '../../components/EstadoChip.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import Monto, { formatearARS, formatearUSD } from '../../components/Monto.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import { Demanda, ElegirObraSocial, EsperandoRespuesta } from './ObraSocial.jsx'
import './pagos.css'

// Paciente: ve el presupuesto de su estudio y lo paga (escenarios "Abonar el estudio" y "Pagar con obra social").
// Puede pagar de forma particular con Mercado Pago, en 1, 3, 6 o 12 cuotas y con cupón opcional, o pedirle
// la autorización a su obra social. Si la obra social cubre una parte, paga la diferencia; si la rechaza,
// puede presentar una demanda o pagarlo de forma particular.
export default function PresupuestoPago() {
  const notificar = useNotificar()
  const [params, setParams] = useSearchParams()
  const [estudios, setEstudios] = useState([])
  const [opciones, setOpciones] = useState({ cuotas: [1], cotizacion: '1' }) // las manda el back
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const confirmado = useRef(false) // en desarrollo React corre los efectos dos veces: se confirma una sola

  const cargar = useCallback(() => {
    api.get('/presupuestos/mios')
      .then((d) => {
        setEstudios(d.estudios)
        setOpciones({ cuotas: d.cantidades_de_cuotas, cotizacion: d.cotizacion_dolar })
        setEstado('listo')
      })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  // Al volver de Mercado Pago la URL trae ?payment_id=...&status=... Se le pide al back que confirme el pago
  // (el back le pregunta a Mercado Pago: no se confía en la URL) y después se limpia la URL.
  useEffect(() => {
    const pagoId = params.get('payment_id')
    const resultado = params.get('status') || params.get('collection_status')
    if (!resultado || confirmado.current) { cargar(); return }
    confirmado.current = true
    setParams({}, { replace: true })
    if (resultado === 'approved' && pagoId) {
      api.post('/pagos/mercadopago/confirmar', { payment_id: pagoId })
        .then((r) => notificar(`Recibimos la cuota ${r.cuota} de ${r.cantidad_cuotas}.`))
        .catch((e) => notificar(mensajeDeError(e), 'error'))
        .finally(cargar)
    } else {
      // pending / in_process: el webhook lo registra cuando se acredite. rejected / null: no se pagó.
      const pendiente = resultado === 'pending' || resultado === 'in_process'
      notificar(pendiente ? 'Tu pago está pendiente. Te avisamos cuando se acredite.' : 'El pago no se completó.',
        pendiente ? undefined : 'error')
      cargar()
    }
  }, []) // [] = solo al entrar a la pantalla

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
          {estudios.map((e) => <EstudioAPagar key={e.estudio_id} estudio={e} opciones={opciones} alCambiar={cargar} />)}
        </div>
      )}
    </>
  )
}

function EstudioAPagar({ estudio, opciones, alCambiar }) {
  const navigate = useNavigate()
  const [cupon, setCupon] = useState(null)          // el cupón ya validado, con su descuento
  const [forma, setForma] = useState('particular')  // particular | obra_social (solo si todavía no eligió)
  const { presupuesto, cobertura, plan } = estudio
  const fecha = new Date(estudio.creado_at).toLocaleDateString('es-AR')
  // todavía no pasó por la obra social ni eligió las cuotas
  const puedeElegir = presupuesto && estudio.estado === 'creado' && !cobertura && !plan
  const tienePago = presupuesto && (estudio.estado === 'creado' || estudio.estado === 'rechazado')

  return (
    <Tarjeta titulo="Exoma clínico" subtitulo={`Estudio pedido el ${fecha}`} filo={!!tienePago}>
      <div><EstadoChip estado={estudio.estado} /></div>

      {!presupuesto && (
        <p className="pagos__texto">Tu presupuesto todavía no está listo. Te avisamos por mail cuando lo esté.</p>
      )}

      {presupuesto && <Desglose presupuesto={presupuesto} cobertura={cobertura} cupon={cupon} plan={plan} />}

      {/* según en qué quedó la obra social, un texto distinto */}
      {(estudio.estado === 'esperando_autorizacion' || estudio.estado === 'demanda_en_curso') && (
        <EsperandoRespuesta estudioId={estudio.estudio_id} estado={estudio.estado} obraSocial={cobertura.obra_social}
          alResponder={alCambiar} />
      )}
      {estudio.estado === 'creado' && cobertura?.estado === 'autorizada' && (
        <p className="pagos__texto">
          {cobertura.obra_social} cubre el {Number(cobertura.porcentaje)} %. Te queda pagar la diferencia.
        </p>
      )}
      {estudio.estado === 'rechazado' && (
        <>
          <p role="alert" className="pagos__error">
            {cobertura.obra_social} rechazó el estudio. Motivo: {cobertura.motivo_rechazo}
          </p>
          <Demanda estudioId={estudio.estudio_id} alPresentar={alCambiar} />
          <p className="pagos__texto">O, si preferís, lo podés pagar de forma particular:</p>
        </>
      )}

      {/* todavía no eligió: particular o con obra social */}
      {puedeElegir && (
        <div className="pagos__forma" role="radiogroup" aria-label="Forma de pago">
          <Boton variante={forma === 'particular' ? 'primario' : 'secundario'} aria-pressed={forma === 'particular'}
            onClick={() => setForma('particular')}>Particular</Boton>
          <Boton variante={forma === 'obra_social' ? 'primario' : 'secundario'} aria-pressed={forma === 'obra_social'}
            onClick={() => { setForma('obra_social'); setCupon(null) }}>Con obra social</Boton>
        </div>
      )}

      {puedeElegir && forma === 'obra_social' ? (
        <ElegirObraSocial estudioId={estudio.estudio_id} alPedir={alCambiar} />
      ) : (
        tienePago && !plan && (
          <Pagar estudio={estudio} opciones={opciones} cupon={cupon} setCupon={setCupon} alPagar={alCambiar} />
        )
      )}

      {plan && <Cuotas estudioId={estudio.estudio_id} plan={plan} />}

      {estudio.estado === 'pagado' && (
        <div className="pagos__acciones">
          <p className="pagos__texto">Tu estudio está pago. El siguiente paso es sacar el turno para la extracción.</p>
          <Boton variante="secundario" onClick={() => navigate('/paciente/turno')}>Sacar turno</Boton>
        </div>
      )}
    </Tarjeta>
  )
}

// Mercado Pago: se arma el pedido de cobro de la próxima cuota y se manda al paciente a la página de pago.
// Al terminar, Mercado Pago lo devuelve a esta misma pantalla (ver el useEffect de PresupuestoPago).
async function irAMercadoPago(estudioId) {
  const { url_pago: url } = await api.post(`/estudios/${estudioId}/cuotas/pagar`)
  window.location.href = url
}

// Todavía no eligió el plan: cupón, cantidad de cuotas y el botón de pagar (el total, o la diferencia si la
// obra social cubrió una parte).
function Pagar({ estudio, opciones, cupon, setCupon, alPagar }) {
  const [codigo, setCodigo] = useState('')            // lo que escribe el paciente
  const [validando, setValidando] = useState(false)
  const [errorCupon, setErrorCupon] = useState('')
  const [cuotas, setCuotas] = useState(opciones.cuotas[0])
  const [confirmando, setConfirmando] = useState(false)
  const [pagando, setPagando] = useState(false)
  const [error, setError] = useState('')
  const aPagar = Number(cupon ? cupon.monto_a_pagar : estudio.monto_a_pagar)   // con cupón, ya descontado
  // aproximado: el back divide sin perder centavos (la última cuota puede variar por unos centavos)
  const porCuota = aPagar / cuotas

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
      // se guarda el plan (y se usa el cupón); después se va a Mercado Pago a pagar la primera cuota
      const { plan } = await api.post(`/estudios/${estudio.estudio_id}/plan-pago`,
        { cantidad_cuotas: cuotas, ...(cupon ? { codigo_cupon: cupon.codigo } : {}) })
      if (plan) await irAMercadoPago(estudio.estudio_id)
      else alPagar()   // el cupón cubrió todo: ya está pago
    } catch (e) {
      setError(mensajeDeError(e))
      setPagando(false)
      alPagar()        // por si el plan quedó guardado: se muestra con sus cuotas
    }
  }

  return (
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

      {aPagar > 0 && (
        <>
          <p className="pagos__texto">¿En cuántas cuotas querés pagar?</p>
          <div className="pagos__forma" role="radiogroup" aria-label="Cantidad de cuotas">
            {opciones.cuotas.map((n) => (
              <Boton key={n} variante={cuotas === n ? 'primario' : 'secundario'} aria-pressed={cuotas === n}
                onClick={() => setCuotas(n)} disabled={pagando}>
                {n === 1 ? '1 pago' : `${n} cuotas`}
              </Boton>
            ))}
          </div>
          <p className="pagos__texto">
            {cuotas === 1 ? 'Un pago' : `${cuotas} cuotas`} de {formatearUSD(porCuota.toFixed(2))} (
            {formatearARS(porCuota * Number(opciones.cotizacion))} al cambio de {formatearARS(opciones.cotizacion)} por dólar).
            Se pagan con Mercado Pago, una por vez. Con la primera ya podés sacar el turno.
          </p>
        </>
      )}

      <div className="pagos__acciones">
        <Boton onClick={() => setConfirmando(true)} disabled={pagando}>
          {pagando ? 'Procesando…' : aPagar > 0 ? 'Pagar con Mercado Pago' : 'Confirmar'}
        </Boton>
      </div>
      {error && <p role="alert" className="pagos__error">{error}</p>}

      <ModalConfirmacion
        abierto={confirmando} titulo="¿Confirmás el pago?" textoConfirmar={aPagar > 0 ? 'Ir a pagar' : 'Confirmar'}
        onConfirmar={pagar} onCancelar={() => setConfirmando(false)}
      >
        {aPagar > 0
          ? <>Vas a pagar <Monto valor={aPagar} /> en {cuotas === 1 ? 'un pago' : `${cuotas} cuotas`}{cupon && ', con el cupón aplicado'}.
              Después no se puede cambiar la cantidad de cuotas. Ahora te llevamos a Mercado Pago para pagar la primera.</>
          : 'Tu cupón cubre todo el estudio: no tenés nada para pagar.'}
      </ModalConfirmacion>
    </>
  )
}

// Ya eligió el plan: qué cuotas pagó y el botón para pagar la próxima.
function Cuotas({ estudioId, plan }) {
  const [pagando, setPagando] = useState(false)
  const [error, setError] = useState('')
  const proxima = plan.cuotas.find((c) => c.numero === plan.proxima_cuota)

  const pagar = async () => {
    setPagando(true)
    setError('')
    try {
      await irAMercadoPago(estudioId)
    } catch (e) {
      setError(mensajeDeError(e))
      setPagando(false)
    }
  }

  return (
    <div className="pagos__cuotas">
      <p className="pagos__texto">
        {proxima
          ? `Pagaste ${plan.cuotas_pagadas} de ${plan.cantidad_cuotas} ${plan.cantidad_cuotas === 1 ? 'cuota' : 'cuotas'}. Te quedan ${formatearUSD(plan.saldo)}.`
          : plan.cantidad_cuotas === 1 ? 'Ya pagaste el estudio.' : `Pagaste las ${plan.cantidad_cuotas} cuotas.`}
      </p>
      <ol className="pagos__lista-cuotas">
        {plan.cuotas.map((c) => (
          <li key={c.numero} className={c.estado === 'pagada' ? 'pagos__cuota--pagada' : undefined}>
            <span>Cuota {c.numero} de {plan.cantidad_cuotas}</span>
            <span><Monto valor={c.monto} /> <span className="pagos__ars">({formatearARS(c.monto_ars)})</span></span>
            <span>{c.estado === 'pagada' ? `Pagada el ${new Date(c.pagada_at).toLocaleDateString('es-AR')}` : 'Pendiente'}</span>
          </li>
        ))}
      </ol>
      {proxima && (
        <div className="pagos__acciones">
          <Boton onClick={pagar} disabled={pagando}>
            {pagando ? 'Abriendo Mercado Pago…' : `Pagar cuota ${proxima.numero} (${formatearARS(proxima.monto_ars)})`}
          </Boton>
        </div>
      )}
      {error && <p role="alert" className="pagos__error">{error}</p>}
    </div>
  )
}

function Desglose({ presupuesto, cobertura, cupon, plan }) {
  const adicionales = presupuesto.genes_adicionales
  const subtotalAdicionales = Number(presupuesto.precio_gen_adicional) * adicionales
  const cubre = cobertura?.estado === 'autorizada'   // la obra social pagó una parte (o todo)
  const cuponDelPlan = plan && Number(plan.descuento) > 0   // el cupón que ya se usó al elegir las cuotas
  const conDescuentos = cubre || cupon || cuponDelPlan // si hay algo que restar, el total pasa a ser subtotal
  // lo que queda para el paciente: con plan o cupón ya viene calculado; si no, lo que no cubre la obra social
  const final = plan ? plan.monto_total : cupon ? cupon.monto_a_pagar : cobertura?.monto_paciente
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
      <div className={conDescuentos ? undefined : 'pagos__total'}>
        <dt>{conDescuentos ? 'Subtotal' : 'Total'} ({presupuesto.cantidad_genes} genes)</dt>
        <dd><Monto valor={presupuesto.monto_total} /></dd>
      </div>
      {cubre && (
        <div className="pagos__descuento">
          <dt>Cubre {cobertura.obra_social} ({Number(cobertura.porcentaje).toLocaleString('es-AR')} %)</dt>
          <dd>− <Monto valor={cobertura.monto_obra_social} /></dd>
        </div>
      )}
      {cupon && (
        <div className="pagos__descuento">
          <dt>Cupón {cupon.codigo} ({Number(cupon.descuento_porcentaje).toLocaleString('es-AR')} %)</dt>
          <dd>− <Monto valor={cupon.descuento} /></dd>
        </div>
      )}
      {cuponDelPlan && (
        <div className="pagos__descuento">
          <dt>Cupón de descuento</dt>
          <dd>− <Monto valor={plan.descuento} /></dd>
        </div>
      )}
      {conDescuentos && (
        <div className="pagos__total">
          <dt>A tu cargo</dt>
          <dd><Monto valor={final} /></dd>
        </div>
      )}
    </dl>
  )
}