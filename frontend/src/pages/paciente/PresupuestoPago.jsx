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
import { Demanda, ElegirObraSocial, EsperandoRespuesta } from './ObraSocial.jsx'
import './pagos.css'

// Paciente: ve el presupuesto de su estudio y lo paga (escenarios "Abonar el estudio" y "Pagar con obra social").
// Puede pagar de forma particular (simulado, en un solo pago y con cupón opcional) o pedirle la autorización
// a su obra social. Si la obra social cubre una parte, paga la diferencia; si la rechaza, puede presentar
// una demanda o pagarlo de forma particular.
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
          {estudios.map((e) => <EstudioAPagar key={e.estudio_id} estudio={e} alCambiar={cargar} />)}
        </div>
      )}
    </>
  )
}

function EstudioAPagar({ estudio, alCambiar }) {
  const navigate = useNavigate()
  const [cupon, setCupon] = useState(null)          // el cupón ya validado, con su descuento
  const [forma, setForma] = useState('particular')  // particular | obra_social (solo si todavía no eligió)
  const { presupuesto, cobertura } = estudio
  const fecha = new Date(estudio.creado_at).toLocaleDateString('es-AR')
  const puedeElegir = presupuesto && estudio.estado === 'creado' && !cobertura   // todavía no pasó por la obra social
  const tienePago = presupuesto && (estudio.estado === 'creado' || estudio.estado === 'rechazado')

  return (
    <Tarjeta titulo="Exoma clínico" subtitulo={`Estudio pedido el ${fecha}`} filo={!!tienePago}>
      <div><EstadoChip estado={estudio.estado} /></div>

      {!presupuesto && (
        <p className="pagos__texto">Tu presupuesto todavía no está listo. Te avisamos por mail cuando lo esté.</p>
      )}

      {presupuesto && <Desglose presupuesto={presupuesto} cobertura={cobertura} cupon={cupon} />}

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
        tienePago && <Pagar estudio={estudio} cupon={cupon} setCupon={setCupon} alPagar={alCambiar} />
      )}

      {estudio.estado === 'pagado' && (
        <div className="pagos__acciones">
          <p className="pagos__texto">Tu estudio está pago. El siguiente paso es sacar el turno para la extracción.</p>
          <Boton variante="secundario" onClick={() => navigate('/paciente/turno')}>Sacar turno</Boton>
        </div>
      )}
    </Tarjeta>
  )
}

// El cupón y el botón de pagar: el total, o la diferencia si la obra social cubrió una parte.
function Pagar({ estudio, cupon, setCupon, alPagar }) {
  const notificar = useNotificar()
  const [codigo, setCodigo] = useState('')            // lo que escribe el paciente
  const [validando, setValidando] = useState(false)
  const [errorCupon, setErrorCupon] = useState('')
  const [confirmando, setConfirmando] = useState(false)
  const [pagando, setPagando] = useState(false)
  const [error, setError] = useState('')
  const aPagar = cupon ? cupon.monto_a_pagar : estudio.monto_a_pagar   // con cupón, ya descontado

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
      {error && <p role="alert" className="pagos__error">{error}</p>}

      <ModalConfirmacion
        abierto={confirmando} titulo="¿Confirmás el pago?" textoConfirmar="Pagar"
        onConfirmar={pagar} onCancelar={() => setConfirmando(false)}
      >
        Vas a pagar <Monto valor={aPagar} /> por tu exoma clínico{cupon && ', con el cupón aplicado'}. Por ahora el pago es simulado.
      </ModalConfirmacion>
    </>
  )
}

function Desglose({ presupuesto, cobertura, cupon }) {
  const adicionales = presupuesto.genes_adicionales
  const subtotalAdicionales = Number(presupuesto.precio_gen_adicional) * adicionales
  const cubre = cobertura?.estado === 'autorizada'   // la obra social pagó una parte (o todo)
  const conDescuentos = cubre || cupon               // si hay algo que restar, el total pasa a ser subtotal
  // lo que queda para el paciente: con cupón ya viene calculado; si no, lo que no cubre la obra social
  const final = cupon ? cupon.monto_a_pagar : cobertura?.monto_paciente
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
      {conDescuentos && (
        <div className="pagos__total">
          <dt>A tu cargo</dt>
          <dd><Monto valor={final} /></dd>
        </div>
      )}
    </dl>
  )
}