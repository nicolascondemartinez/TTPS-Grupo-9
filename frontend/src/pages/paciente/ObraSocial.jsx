import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import SubirArchivo from '../../components/SubirArchivo.jsx'
import { mensajeDeError } from '../acceso/errores.js'

// Paciente: elige su obra social y pide la autorización (escenario "Pagar con obra social").
export function ElegirObraSocial({ estudioId, alPedir }) {
  const notificar = useNotificar()
  const [texto, setTexto] = useState('')          // lo que escribe para buscar
  const [obras, setObras] = useState([])          // las que encontró el back
  const [elegida, setElegida] = useState('')      // el id de la obra social elegida
  const [error, setError] = useState('')
  const [enviando, setEnviando] = useState(false)

  // busca mientras escribe, pero espera un momento para no pedir en cada letra
  useEffect(() => {
    const espera = setTimeout(() => {
      api.get(`/obras-sociales?buscar=${encodeURIComponent(texto)}`)
        .then((d) => { setObras(d.obras_sociales); setError('') })
        .catch((e) => setError(mensajeDeError(e)))
    }, 300)
    return () => clearTimeout(espera)   // si escribe otra letra antes, se cancela la búsqueda anterior
  }, [texto])

  const pedir = async () => {
    setEnviando(true)
    try {
      await api.post(`/estudios/${estudioId}/cobertura`, { obra_social_id: elegida })
      notificar('Pedimos la autorización a tu obra social.')
      alPedir()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
      setEnviando(false)
    }
  }

  // las opciones del select: la primera vacía para obligar a elegir
  const opciones = [
    { valor: '', texto: obras.length ? 'Elegí tu obra social' : 'No encontramos obras sociales' },
    ...obras.map((o) => ({ valor: o.id, texto: `${o.nombre} (cubre hasta ${Number(o.porcentaje_cobertura)} %)` })),
  ]

  return (
    <div className="pagos__obra-social">
      <Campo
        etiqueta="Buscá tu obra social" placeholder="Nombre, sigla o código" icono="buscar"
        value={texto} onChange={(e) => setTexto(e.target.value)}
      />
      <Campo
        etiqueta="Obra social" opciones={opciones} value={elegida}
        onChange={(e) => setElegida(e.target.value)} error={error}
      />
      <p className="pagos__texto">
        La obra social decide cuánto cubre. Si cubre una parte, después pagás la diferencia acá.
      </p>
      <div className="pagos__acciones">
        <Boton onClick={pedir} disabled={!elegida || enviando}>
          {enviando ? 'Enviando…' : 'Pedir autorización'}
        </Boton>
      </div>
    </div>
  )
}

// Paciente: la solicitud (o la demanda) ya se mandó y espera la respuesta de la obra social.
// Al entrar a la pantalla le pregunta sola si ya respondió; también se puede preguntar con el botón.
// estado: esperando_autorizacion | demanda_en_curso
export function EsperandoRespuesta({ estudioId, estado, obraSocial, alResponder }) {
  const notificar = useNotificar()
  const [consultando, setConsultando] = useState(false)

  const consultar = useCallback(async (avisar) => {
    setConsultando(true)
    try {
      const r = await api.post(`/estudios/${estudioId}/cobertura/consultar`)
      if (r.estado_estudio !== estado) alResponder()   // respondió: recargo la pantalla
      else if (avisar) notificar(`${obraSocial} todavía no respondió.`)
    } catch (e) {
      if (avisar) notificar(mensajeDeError(e), 'error')
    } finally {
      setConsultando(false)
    }
  }, [estudioId, estado, obraSocial, alResponder, notificar])

  useEffect(() => { consultar(false) }, [consultar])   // una vez al entrar, sin avisar si sigue igual

  return (
    <div className="pagos__acciones">
      <p className="pagos__texto">
        {estado === 'demanda_en_curso'
          ? <>Presentaste la demanda. <strong>{obraSocial}</strong> la está revisando.</>
          : <>Le pedimos la autorización a <strong>{obraSocial}</strong>.</>}
        {' '}Te avisamos por mail cuando responda.
      </p>
      <Boton variante="secundario" onClick={() => consultar(true)} disabled={consultando}>
        {consultando ? 'Consultando…' : 'Ver si respondió'}
      </Boton>
    </div>
  )
}

// Paciente: si la obra social rechazó el estudio, sube la demanda en PDF y se vuelve a pedir la autorización.
export function Demanda({ estudioId, alPresentar }) {
  const notificar = useNotificar()
  const [archivo, setArchivo] = useState(null)
  const [enviando, setEnviando] = useState(false)

  const presentar = async () => {
    const datos = new FormData()
    datos.append('archivo', archivo) // el back lo lee del campo "archivo"
    setEnviando(true)
    try {
      await api.enviarArchivos(`/estudios/${estudioId}/demanda`, datos)
      notificar('Demanda presentada. La obra social la va a revisar.')
      alPresentar()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
      setEnviando(false)
    }
  }

  return (
    <div className="pagos__obra-social">
      <SubirArchivo etiqueta="Presentar una demanda" ayuda="El PDF de la demanda, hasta 5 MB." onChange={setArchivo} />
      <div className="pagos__acciones">
        <Boton variante="secundario" onClick={presentar} disabled={!archivo || enviando}>
          {enviando ? 'Enviando…' : 'Presentar demanda'}
        </Boton>
      </div>
    </div>
  )
}