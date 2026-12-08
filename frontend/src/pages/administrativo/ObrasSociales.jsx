import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import Monto from '../../components/Monto.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tabla from '../../components/Tabla.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './administrativo.css'

// Estado de la solicitud a la obra social (lo calcula el backend a partir del estado del estudio).
const ESTADOS = {
  pendiente: { texto: 'Esperando respuesta', tipo: 'atencion' },
  autorizada: { texto: 'Autorizada', tipo: 'listo' },
  rechazada: { texto: 'Rechazada', tipo: 'error' },
}

const FILTROS = [
  { valor: '', texto: 'Todas' },
  { valor: 'pendiente', texto: 'Esperando respuesta' },
  { valor: 'autorizada', texto: 'Autorizadas' },
  { valor: 'rechazada', texto: 'Rechazadas' },
]

// Administrativo: todas las solicitudes a obras sociales (escenarios "Autorizar un estudio" y "Notificar
// rechazo"). La obra social responde en el módulo 6; desde acá se le pregunta si ya respondió y se revisa
// la demanda judicial que subió el paciente.
export default function ObrasSociales() {
  const notificar = useNotificar()
  const [coberturas, setCoberturas] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const [filtro, setFiltro] = useState('pendiente')
  const [ocupado, setOcupado] = useState(false) // mientras se consulta al módulo 6

  const cargar = useCallback(() => {
    api.get('/coberturas')
      .then((d) => { setCoberturas(d.coberturas.map((c) => ({ ...c, id: c.estudio_id }))); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  useEffect(cargar, [cargar])

  const consultarTodas = async () => {
    setOcupado(true)
    try {
      const r = await api.post('/coberturas/consultar')
      const errores = r.errores ? ` (${r.errores} no se pudieron consultar)` : ''
      notificar(`Se consultaron ${r.consultadas} solicitudes: ${r.respondidas} ya tienen respuesta${errores}.`)
      cargar()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setOcupado(false)
    }
  }

  const consultarUna = async (c) => {
    setOcupado(true)
    try {
      const r = await api.post(`/coberturas/${c.estudio_id}/consultar`)
      const sigue = ['esperando_autorizacion', 'demanda_en_curso'].includes(r.estado_estudio)
      notificar(sigue ? `${c.obra_social} todavía no respondió.` : `${c.obra_social} ya respondió: se actualizó el estudio.`)
      cargar()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setOcupado(false)
    }
  }

  const verDemanda = (c) =>
    api.descargar(`/coberturas/${c.estudio_id}/demanda.pdf`, `demanda-${c.dni}.pdf`)
      .catch((e) => notificar(mensajeDeError(e), 'error'))

  const columnas = [
    {
      clave: 'paciente',
      titulo: 'Paciente',
      render: (c) => <><strong>{c.paciente}</strong><span className="admin__detalle">DNI {c.dni}</span></>,
    },
    { clave: 'obra_social', titulo: 'Obra social' },
    {
      clave: 'estado',
      titulo: 'Estado',
      render: (c) => {
        const info = ESTADOS[c.estado]
        return (
          <>
            <Chip tipo={info.tipo}>{info.texto}</Chip>
            {c.estado_estudio === 'demanda_en_curso' && <span className="admin__detalle">Con demanda judicial</span>}
            {c.estado === 'rechazada' && c.motivo_rechazo && <span className="admin__detalle">{c.motivo_rechazo}</span>}
          </>
        )
      },
    },
    {
      clave: 'cobertura',
      titulo: 'Cobertura',
      render: (c) => (c.porcentaje === null ? '—' : (
        <>
          {Number(c.porcentaje)} %: <Monto valor={c.monto_obra_social} />
          {Number(c.monto_paciente) > 0 && (
            <span className="admin__detalle">El paciente abona <Monto valor={c.monto_paciente} /></span>
          )}
        </>
      )),
    },
    { clave: 'solicitada_at', titulo: 'Solicitada', render: (c) => new Date(c.solicitada_at).toLocaleDateString('es-AR') },
    {
      clave: 'acciones',
      titulo: <span className="sr-only">Acciones</span>,
      render: (c) => (
        <div className="admin__acciones">
          {c.estado === 'pendiente' && (
            <Boton variante="secundario" disabled={ocupado} onClick={() => consultarUna(c)}>Consultar</Boton>
          )}
          {c.tiene_demanda && <Boton variante="ghost" onClick={() => verDemanda(c)}>Ver demanda</Boton>}
        </div>
      ),
    },
  ]

  const filas = filtro ? coberturas.filter((c) => c.estado === filtro) : coberturas

  return (
    <>
      <EncabezadoPagina etiqueta="Pagos" titulo="Obras sociales">
        <Boton onClick={consultarTodas} disabled={ocupado || estado !== 'listo'}>
          {ocupado ? 'Consultando…' : 'Consultar autorizaciones pendientes'}
        </Boton>
      </EncabezadoPagina>

      <div className="admin__filtros">
        <Campo etiqueta="Estado de la solicitud" opciones={FILTROS} value={filtro} onChange={(e) => setFiltro(e.target.value)} />
      </div>

      {estado === 'cargando' && <p role="status">Cargando solicitudes…</p>}
      {estado === 'error' && <p role="alert" className="admin__error">{error}</p>}
      {estado === 'listo' && (
        <Tabla titulo="Solicitudes a obras sociales" columnas={columnas} filas={filas} vacio="No hay solicitudes con ese estado." />
      )}
    </>
  )
}