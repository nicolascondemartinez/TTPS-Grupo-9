import { useCallback, useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import ModalConfirmacion from '../../components/ModalConfirmacion.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tabla from '../../components/Tabla.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './bioinformatico.css'

const codigo = (a) => a.estudio_id.slice(0, 8).toUpperCase()
const formatearFechaHora = (iso) =>
  new Date(iso).toLocaleString('es-AR', { day: '2-digit', month: '2-digit', year: 'numeric', hour: '2-digit', minute: '2-digit' })

// Columnas que comparten las dos tablas.
const columnasBase = [
  { clave: 'estudio', titulo: 'Estudio', render: (a) => <strong>{codigo(a)}</strong> },
  {
    clave: 'tipo',
    titulo: 'Tipo',
    render: (a) => (
      <div className="bio__etiquetas">
        {a.es_pompe_urgente && <Chip tipo="error">Pompe urgente</Chip>}
        {a.es_reanalisis && <Chip tipo="neutro">Re-análisis</Chip>}
        {!a.es_pompe_urgente && !a.es_reanalisis && '—'}
      </div>
    ),
  },
  { clave: 'patologias', titulo: 'Patologías', render: (a) => a.patologias.join(', ') },
  { clave: 'cantidad_genes', titulo: 'Genes' },
]

// Bioinformático: elegir un análisis de la bandeja (escenario "Seleccionar un resultado a analizar")
// y ver los que ya tomó.
export default function EstudiosAAnalizar() {
  const navigate = useNavigate()
  const notificar = useNotificar()
  const [disponibles, setDisponibles] = useState([])
  const [mios, setMios] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const [aTomar, setATomar] = useState(null)       // el análisis que se está por tomar (abre el modal)
  const [procesando, setProcesando] = useState(false)

  const cargar = useCallback(() => {
    setEstado('cargando')
    setError('')
    Promise.all([api.get('/analisis/disponibles'), api.get('/analisis/mios')])
      .then(([d, m]) => {
        // la Tabla identifica las filas por `id`, y el backend manda `analisis_id`
        setDisponibles(d.analisis.map((a) => ({ ...a, id: a.analisis_id })))
        setMios(m.analisis.map((a) => ({ ...a, id: a.analisis_id })))
        setEstado('listo')
      })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  useEffect(cargar, [cargar])

  async function tomar() {
    setProcesando(true)
    try {
      await api.post(`/analisis/${aTomar.id}/tomar`)
      notificar('Análisis tomado: ya figura en tus análisis en curso')
    } catch (e) {
      notificar(mensajeDeError(e), 'error') // por ejemplo ANALISIS_YA_TOMADO si otro llegó antes
    } finally {
      setProcesando(false)
      setATomar(null)
      cargar() // en los dos casos la lista cambió
    }
  }

  async function descargarDatos(a) {
    try {
      await api.descargar(`/estudios/${a.estudio_id}/datos-crudos`, `datos-crudos-${codigo(a)}.txt`)
    } catch (e) {
      notificar(mensajeDeError(e), 'error')
    }
  }

  const columnasDisponibles = [
    ...columnasBase,
    { clave: 'disponible_desde', titulo: 'Disponible desde', render: (a) => formatearFechaHora(a.disponible_desde) },
    {
      clave: 'acciones',
      titulo: <span className="sr-only">Acciones</span>,
      render: (a) => <Boton variante="secundario" onClick={() => setATomar(a)}>Tomar</Boton>,
    },
  ]

  const columnasMios = [
    ...columnasBase,
    { clave: 'tomado_at', titulo: 'Tomado', render: (a) => formatearFechaHora(a.tomado_at) },
    {
      clave: 'acciones',
      titulo: <span className="sr-only">Acciones</span>,
      render: (a) => (
        <div className="bio__acciones">
          <Boton variante="secundario" onClick={() => navigate(`/bioinformatico/analisis/${a.id}`)}>Continuar</Boton>
          <Boton variante="ghost" onClick={() => descargarDatos(a)}>Datos crudos</Boton>
        </div>
      ),
    },
  ]

  return (
    <>
      <EncabezadoPagina etiqueta="Análisis" titulo="Estudios a analizar" />

      {estado === 'cargando' && <p role="status">Cargando estudios…</p>}
      {estado === 'error' && <p role="alert" className="bio__error">{error}</p>}
      {estado === 'listo' && (
        <>
          <section className="bio__seccion">
            <h2 className="bio__subtitulo">Mis análisis en curso</h2>
            <Tabla titulo="Mis análisis en curso" columnas={columnasMios} filas={mios}
              vacio="No tenés análisis en curso. Tomá uno de la lista de disponibles." />
          </section>

          <section className="bio__seccion">
            <h2 className="bio__subtitulo">Disponibles</h2>
            <Tabla titulo="Análisis disponibles" columnas={columnasDisponibles} filas={disponibles}
              vacio="No hay análisis disponibles por ahora." />
          </section>
        </>
      )}

      <ModalConfirmacion
        abierto={aTomar !== null}
        titulo="Tomar este análisis"
        textoConfirmar={procesando ? 'Tomando…' : 'Tomar análisis'}
        onConfirmar={tomar}
        onCancelar={() => !procesando && setATomar(null)}
      >
        {aTomar && (
          <p>
            Vas a tomar el estudio <strong>{codigo(aTomar)}</strong> ({aTomar.patologias.join(', ')}).
            Una vez tomado, el análisis es tuyo y no se puede devolver a la lista.
          </p>
        )}
      </ModalConfirmacion>
    </>
  )
}