import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import SeguimientoMuestra from '../../components/SeguimientoMuestra.jsx'
import Tabla from '../../components/Tabla.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'

export default function Logistica() {
  const notificar = useNotificar()
  const [panel, setPanel] = useState(null)
  const [estadoCarga, setEstadoCarga] = useState('cargando')
  const [error, setError] = useState('')
  const [fechaOrden, setFechaOrden] = useState('')
  const [generando, setGenerando] = useState(false)
  const [busqueda, setBusqueda] = useState('')
  const [estudioSeleccionado, setEstudioSeleccionado] = useState(null)
  const alternarEstudio = (estudio) => {setEstudioSeleccionado((actual) => (actual?.id === estudio.id ? null : estudio))}

  const cargar = useCallback(async (silencioso = false) => {
    if (!silencioso) setEstadoCarga('cargando')
    setError('')
    try {
      const data = await api.get('/logistica/seguimiento')
      setPanel(data)
      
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
    const intervalo = setInterval(() => cargar(true), 15000) //cada 15 segundos se consultan los envíos en segundo plano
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

  const generarOrdenes = async () => {
    setGenerando(true)
    try {
      const body = fechaOrden ? { fecha: fechaOrden } : {}
      const res = await api.post('/logistica/ordenes-del-dia/generar', body)
      const cantidad = res.ordenes?.length ?? 0
      if (cantidad === 0) {
        notificar('No había muestras listas para retirar pendientes de asignar', 'info')
      } else {
        notificar(`Se generaron ${cantidad} orden(es) del día`)
      }
      await cargar(true)
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setGenerando(false)
    }
  }

  const estudiosFiltrados = (panel?.estudios_en_transito ?? [])
    .map((e) => ({ ...e, id: e.estudio_id }))
    .filter((e) => {
      const q = busqueda.trim().toLowerCase()
      if (!q) return true
      return (
        e.paciente.toLowerCase().includes(q) ||
        e.dni.toLowerCase().includes(q) ||
        (q.length > 8 ? e.estudio_id.toLowerCase().includes(q) : e.estudio_id.slice(0, 8).toLowerCase().includes(q)) ||
        e.provincia.toLowerCase().includes(q)
      )
    })

  const columnasOrdenes = [
    { clave: 'provincia', titulo: 'Provincia', render: (o) => <strong>{o.provincia}</strong> },
    { clave: 'transportista', titulo: 'Transportista' },
    {
      clave: 'progreso',
      titulo: 'Paradas',
      render: (o) => `${o.paradas_recogidas} / ${o.paradas_totales}`,
    },
    {
      clave: 'estado',
      titulo: 'Estado',
      render: (o) =>
        o.llegada_central_at ? (
          <Chip tipo="listo">Entregada en central</Chip>
        ) : o.paradas_recogidas > 0 ? (
          <Chip tipo="curso">En recorrido</Chip>
        ) : (
          <Chip tipo="neutro">Pendiente de inicio</Chip>
        ),
    },
  ]

  const columnasTransito = [
    {
      clave: 'estudio_id',
      titulo: 'Estudio',
      render: (e) => (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '4px' }}>
          <strong title={e.estudio_id}>{e.estudio_id.slice(0, 8).toUpperCase()}</strong>
          {e.es_pompe_urgente && <Chip tipo="error">Pompe urgente</Chip>}
        </div>
      ),
    },
    { clave: 'paciente', titulo: 'Paciente' },
    { clave: 'dni', titulo: 'DNI' },
    { clave: 'centro', titulo: 'Centro de extracción' },
    { clave: 'transportista', titulo: 'Transportista' },
    {
      clave: 'acciones',
      titulo: <span className="sr-only">Acciones</span>,
      render: (e) => {
        const abierto = estudioSeleccionado?.id === e.id
        return (
          <Boton
            variante={abierto ? 'ghost' : 'secundario'}
            onClick={(ev) => {
              ev.stopPropagation()
              alternarEstudio(e)
            }}
          >
            {abierto ? 'Ocultar mapa' : 'Ver en mapa'}
          </Boton>
        )
      }
    }
  ]

  return (
    <div style={{ display: 'flex', flexDirection: 'column', gap: '24px' }}>
      <EncabezadoPagina etiqueta="Logística" titulo="Recorridos y seguimiento" />

      {estadoCarga === 'cargando' && <p role="status">Cargando información de logística…</p>}
      {estadoCarga === 'error' && <p role="alert" style={{ color: '#9F1239' }}>{error}</p>}

      {estadoCarga === 'listo' && panel && (
        <>
          <Tarjeta
            titulo="Generar órdenes del día"
            subtitulo={`Muestras listas para retirar sin asignar a una orden: ${panel.listos_para_retirar}`}
            filo
          >
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '12px', alignItems: 'flex-end' }}>
              <div style={{ minWidth: '200px' }}>
                <Campo
                  etiqueta="Fecha (opcional, por defecto hoy)"
                  type="date"
                  value={fechaOrden}
                  onChange={(e) => setFechaOrden(e.target.value)}
                />
              </div>
              <Boton disabled={generando} onClick={generarOrdenes}>
                {generando ? 'Generando…' : 'Generar'}
              </Boton>
            </div>
          </Tarjeta>

          <div className="tabla-scroll" style={{ display: 'flex', flexDirection: 'column', gap: '10px' }}>
            <h2 className="tarjeta__titulo" style={{ margin: 0 }}>
              Órdenes generadas para el día de hoy:
            </h2>
            <Tabla
              titulo={`Órdenes generadas hoy (${panel.fecha})`}
              columnas={columnasOrdenes}
              filas={panel.ordenes_del_dia}
              vacio="Todavía no se generaron órdenes del día para hoy."
            />
          </div>

          <div style={{ display: 'flex', flexDirection: 'column', gap: '16px' }}>
            <h2 className="tarjeta__titulo" style={{ margin: 0 }}>
              Muestras recogidas en camino al laboratorio central:
            </h2>
            <div style={{ maxWidth: '480px' }}>
              <Campo
                etiqueta="Buscar estudio en tránsito"
                etiquetaOculta
                icono="buscar"
                placeholder="Buscar muestra de un paciente, DNI, provincia o ID"
                value={busqueda}
                onChange={(e) => setBusqueda(e.target.value)}
              />
            </div>

            <div className="tabla-scroll">
              <Tabla
                titulo="Muestras en camino al laboratorio central"
                columnas={columnasTransito}
                filas={estudiosFiltrados}
                seleccionadaId={estudioSeleccionado?.id}
                onSeleccionar={alternarEstudio}
                vacio="No hay muestras en camino al laboratorio central en este momento."
              />
            </div>

            {estudioSeleccionado && (
              <SeguimientoMuestra
                estudioId={estudioSeleccionado.estudio_id}
                titulo={`Seguimiento — ${estudioSeleccionado.paciente} (DNI ${estudioSeleccionado.dni})`}
                onCerrar={() => setEstudioSeleccionado(null)}
              />
            )}
          </div>
        </>
      )}
    </div>
  )
}