import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tabla from '../../components/Tabla.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'

const ESTADOS_LOTE = {
  esperando_autorizacion_ministerio: { texto: 'Esperando Ministerio', tipo: 'atencion' },
  esperando_retiro: { texto: 'Esperando retiro', tipo: 'curso' },
  en_viaje_a_corea: { texto: 'En viaje a Corea', tipo: 'listo' },
}

function formatearFechaHora(iso) {
  if (!iso) return '—'
  return new Date(iso).toLocaleString('es-AR', {
    day: '2-digit',
    month: '2-digit',
    year: 'numeric',
    hour: '2-digit',
    minute: '2-digit',
  })
}

export default function Lotes() {
  const notificar = useNotificar()
  const [lotes, setLotes] = useState([])
  const [esperando, setEsperando] = useState(0)
  const [tamanoLote, setTamanoLote] = useState(10)
  const [estadoCarga, setEstadoCarga] = useState('cargando')
  const [error, setError] = useState('')
  const [loteAProgramar, setLoteAProgramar] = useState(null)
  const [fechaRetiro, setFechaRetiro] = useState('')
  const [horaRetiro, setHoraRetiro] = useState('15:00')
  const [lugarRetiro, setLugarRetiro] = useState('Laboratorio Central, La Plata, Buenos Aires')
  const [procesando, setProcesando] = useState(false)

  const cargar = useCallback(async (silencioso = false) => {
    if (!silencioso) setEstadoCarga('cargando')
    setError('')
    try {
      const data = await api.get('/lotes')
      setLotes(data.lotes)
      setEsperando(data.muestras_esperando)
      setTamanoLote(data.tamano_lote)
      setEstadoCarga('listo')
    } catch (e) {
      if (!silencioso) {
        setError(mensajeDeError(e))
        setEstadoCarga('error')
      }
    }
  }, [])

  useEffect(() => {
    cargar()
    const intervalo = setInterval(() => cargar(true), 15000)
    const alVolver = () => {
      if (document.visibilityState === 'visible') cargar(true)
    }
    window.addEventListener('focus', alVolver)
    document.addEventListener('visibilitychange', alVolver)
    return () => {
      clearInterval(intervalo)
      window.removeEventListener('focus', alVolver)
      document.removeEventListener('visibilitychange', alVolver)
    }
  }, [cargar])

  const descargar = async (ruta, nombre) => {
    try {
      await api.descargar(ruta, nombre)
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    }
  }

  const confirmarProgramacion = async () => {
    if (procesando) return
    if (!fechaRetiro || !horaRetiro) {
      notificar('Completá fecha y hora para programar el retiro', 'error')
      return
    }
    setProcesando(true)
    try {
      await api.post(`/lotes/${loteAProgramar.id}/programar-retiro`, {
        fecha_hora: `${fechaRetiro}T${horaRetiro}:00-03:00`,
        lugar: lugarRetiro,
      })
      notificar('Retiro programado con FedEx')
      setLoteAProgramar(null)
      await cargar()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setProcesando(false)
    }
  }

  const sincronizarFedEx = async (lote, forzarMock = false) => {
    setProcesando(true)
    try {
      const actualizado = await api.post(`/lotes/${lote.id}/sincronizar-fedex`, { forzar_mock: forzarMock })
      if (actualizado.estado === 'en_viaje_a_corea') {
        notificar('FedEx confirmó el retiro: el lote y sus estudios pasaron a En viaje a Corea')
      } else {
        notificar('FedEx informa que el lote sigue en estado PROGRAMADO (aún no alcanzó la fecha de retiro)', 'info')
      }
      await cargar()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setProcesando(false)
    }
  }

  const columnas = [
    {
      clave: 'id',
      titulo: 'Lote',
      render: (l) => (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
          <strong>{l.id.slice(0, 8).toUpperCase()}</strong>
          {l.es_urgente && <Chip tipo="error">Pompe urgente</Chip>}
        </div>
      ),
    },
    { clave: 'cantidad_muestras', titulo: 'Muestras', render: (l) => `${l.cantidad_muestras} / ${tamanoLote}` },
    {
      clave: 'estado',
      titulo: 'Estado',
      render: (l) => {
        const cfg = ESTADOS_LOTE[l.estado] || { texto: l.estado, tipo: 'neutro' }
        return <Chip tipo={cfg.tipo}>{cfg.texto}</Chip>
      },
    },
    {
      clave: 'documentos',
      titulo: 'Ministerio',
      render: (l) => (
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {l.tiene_csv && (
            <Boton variante="ghost" onClick={() => descargar(`/lotes/${l.id}/csv`, `lote-${l.id.slice(0, 8)}.csv`)}>
              Descargar CSV
            </Boton>
          )}
          {l.tiene_autorizacion_pdf && (
            <Boton
              variante="ghost"
              onClick={() => descargar(`/lotes/${l.id}/autorizacion.pdf`, `autorizacion-${l.id.slice(0, 8)}.pdf`)}
            >
              Descargar PDF
            </Boton>
          )}
        </div>
      ),
    },
    {
      clave: 'retiro_programado_at',
      titulo: 'Retiro FedEx',
      render: (l) =>
        l.retiro_programado_at
          ? formatearFechaHora(l.retiro_programado_at)
          : <span style={{ color: 'var(--texto-suave)' }}>Sin programar</span>,
    },
    {
      clave: 'acciones',
      titulo: <span className="sr-only">Acciones</span>,
      render: (l) => (
        <div style={{ display: 'flex', gap: '8px', flexWrap: 'wrap' }}>
          {l.estado === 'esperando_retiro' && !l.retiro_programado_at && (
            <Boton variante="secundario" disabled={procesando} onClick={() => setLoteAProgramar(l)}>
              Programar retiro (FedEx)
            </Boton>
          )}
          {l.estado === 'esperando_retiro' && l.retiro_programado_at && (
            <>
              <Boton variante="secundario" disabled={procesando} onClick={() => sincronizarFedEx(l, false)}>
                Consultar FedEx
              </Boton>
              {l.es_mock_fedex && (
                <Boton variante="ghost" disabled={procesando} onClick={() => sincronizarFedEx(l, true)}>
                  Simular retiro
                </Boton>
              )}
            </>
          )}
        </div>
      ),
    },
  ]

  return (
    <>
      <EncabezadoPagina etiqueta="Logística internacional" titulo="Lotes hacia Corea" />

      <div style={{ marginBottom: '20px' }}>
        <Tarjeta
          titulo="Muestras en laboratorio central"
          subtitulo={
            <>Actualmente hay {esperando} de {tamanoLote} muestras esperando el armado automático de un lote.
              <br />
              (Un caso de Pompe urgente arma el lote de inmediato.)
            </>
          }
          filo
        />
      </div>

      {estadoCarga === 'cargando' && <p role="status">Cargando lotes…</p>}
      {estadoCarga === 'error' && <p role="alert" style={{ color: '#9F1239' }}>{error}</p>}
      {estadoCarga === 'listo' && (
        <Tabla
          titulo="Lotes generados"
          columnas={columnas}
          filas={lotes}
          vacio="Todavía no se armó ningún lote."
        />
      )}

      <ModalConfirmacion
        abierto={loteAProgramar !== null}
        titulo="Programar retiro con FedEx"
        textoConfirmar={procesando ? 'Cargando…' : 'Programar retiro'}
        deshabilitado={procesando}
        onConfirmar={confirmarProgramacion}
        onCancelar={() => !procesando && setLoteAProgramar(null)}
      >
        <div style={{ display: 'flex', flexDirection: 'column', gap: '12px', marginTop: '8px' }}>
          <Campo
            etiqueta="Fecha de retiro (lunes a viernes, sin feriados)"
            type="date"
            value={fechaRetiro}
            onChange={(e) => setFechaRetiro(e.target.value)}
          />
          <Campo
            etiqueta="Hora de retiro (09:00 a 18:00)"
            type="time"
            value={horaRetiro}
            onChange={(e) => setHoraRetiro(e.target.value)}
          />
          <Campo
            etiqueta="Dirección de retiro"
            value={lugarRetiro}
            onChange={(e) => setLugarRetiro(e.target.value)}
          />
        </div>
      </ModalConfirmacion>
    </>
  )
}