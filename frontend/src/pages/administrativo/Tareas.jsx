import { useCallback, useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
// import Campo from '../../components/Campo.jsx' // lo usa el calendario de fecha simulada (comentado abajo)
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tabla from '../../components/Tabla.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './administrativo.css'

const DISPARADORES = { scheduler: 'Automática', cron: 'Cron externo', usuario: 'A mano', consola: 'Consola' }

const fechaHora = (iso) => new Date(iso).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' })

// {"enviados": 2, "dia_recordado": "2026-12-09"} → "enviados: 2 · dia recordado: 2026-12-09"
const textoResumen = (resumen) =>
  Object.entries(resumen ?? {}).map(([clave, valor]) => `${clave.replaceAll('_', ' ')}: ${valor}`).join(' · ')

function Resultado({ corrida }) {
  if (!corrida) return <span className="admin__detalle">Nunca se ejecutó</span>
  if (corrida.ok === null) return <Chip tipo="curso">Ejecutándose</Chip>
  return (
    <>
      <Chip tipo={corrida.ok ? 'listo' : 'error'}>{corrida.ok ? 'OK' : 'Falló'}</Chip>
      <span className="admin__detalle">{corrida.ok ? textoResumen(corrida.resumen) : corrida.error}</span>
    </>
  )
}

// Administrativo: tareas programadas (escenario "Ejecutar tarea programada"). Corren solas en su horario;
// "Ejecutar ahora" sirve para no esperar, y la fecha simulada para la demo ("hoy = X").
export default function Tareas() {
  const notificar = useNotificar()
  const [datos, setDatos] = useState({ tareas: [], historial: [] })
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  // Fecha simulada desactivada para producción: siempre se ejecuta con el día real.
  // Para volver a usarla, descomentar esto, el import de Campo y el calendario de abajo.
  // const [fecha, setFecha] = useState('') // vacía = hoy de verdad
  const fecha = ''
  const [ejecutando, setEjecutando] = useState(null) // nombre de la tarea que está corriendo

  const cargar = useCallback(() => {
    api.get('/jobs')
      .then((d) => { setDatos(d); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  useEffect(cargar, [cargar])

  const ejecutar = async (tarea) => {
    setEjecutando(tarea.nombre)
    try {
      const r = await api.post(`/jobs/${tarea.nombre}/ejecutar`, fecha ? { fecha } : undefined)
      if (r.ok) notificar(`${tarea.titulo}: ${textoResumen(r.resumen)}`)
      else notificar(`${tarea.titulo} falló: ${r.error}`, 'error')
      cargar()
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    } finally {
      setEjecutando(null)
    }
  }

  const columnas = [
    {
      clave: 'titulo',
      titulo: 'Tarea',
      render: (t) => <><strong>{t.titulo}</strong><span className="admin__detalle">{t.descripcion}</span></>,
    },
    { clave: 'cuando', titulo: 'Cuándo corre' },
    {
      clave: 'ultima',
      titulo: 'Última ejecución',
      render: (t) => (
        <>
          {t.ultima && <span className="admin__detalle">{fechaHora(t.ultima.iniciado_at)}</span>}
          <Resultado corrida={t.ultima} />
        </>
      ),
    },
    {
      clave: 'acciones',
      titulo: <span className="sr-only">Acciones</span>,
      render: (t) => (
        <Boton variante="secundario" disabled={ejecutando !== null} onClick={() => ejecutar(t)}>
          {ejecutando === t.nombre ? 'Ejecutando…' : 'Ejecutar ahora'}
        </Boton>
      ),
    },
  ]

  const columnasHistorial = [
    { clave: 'iniciado_at', titulo: 'Cuándo', render: (c) => fechaHora(c.iniciado_at) },
    { clave: 'tarea', titulo: 'Tarea', render: (c) => datos.tareas.find((t) => t.nombre === c.tarea)?.titulo ?? c.tarea },
    {
      clave: 'disparado_por',
      titulo: 'Origen',
      render: (c) => (
        <>
          {DISPARADORES[c.disparado_por] ?? c.disparado_por}
          {c.fecha_simulada && <span className="admin__detalle">Simulando el {c.fecha_simulada}</span>}
        </>
      ),
    },
    { clave: 'resultado', titulo: 'Resultado', render: (c) => <Resultado corrida={c} /> },
  ]

  return (
    <>
      <EncabezadoPagina etiqueta="Sistema" titulo="Tareas programadas" />

      {/* Calendario para simular otro día: desactivado para producción.
      <div className="admin__filtros">
        <Campo
          etiqueta="Simular el día de hoy (opcional)" type="date" value={fecha}
          ayuda="Para la demo: ejecuta la tarea como si hoy fuera ese día."
          onChange={(e) => setFecha(e.target.value)}
        />
        {fecha && <Boton variante="ghost" onClick={() => setFecha('')}>Usar el día real</Boton>}
      </div>
      */}

      {estado === 'cargando' && <p role="status">Cargando tareas…</p>}
      {estado === 'error' && <p role="alert" className="admin__error">{error}</p>}
      {estado === 'listo' && (
        <>
          <Tabla titulo="Tareas programadas" columnas={columnas} filas={datos.tareas.map((t) => ({ ...t, id: t.nombre }))} />
          <section className="admin__tablas">
            <div>
              <h2 className="admin__subtitulo">Últimas ejecuciones</h2>
              <Tabla titulo="Últimas ejecuciones" columnas={columnasHistorial} filas={datos.historial} vacio="Todavía no se ejecutó ninguna tarea." />
            </div>
          </section>
        </>
      )}
    </>
  )
}