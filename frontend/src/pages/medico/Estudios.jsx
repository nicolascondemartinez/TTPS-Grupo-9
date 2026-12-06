import { useEffect, useState } from 'react'
import { useNavigate } from 'react-router-dom'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import Chip from '../../components/Chip.jsx'
import { fecha } from '../../components/DetalleEstudio.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import EstadoChip from '../../components/EstadoChip.jsx'
import Icono from '../../components/Icono.jsx'
import Tabla from '../../components/Tabla.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './pacientes.css'

const FILTROS = [
  { valor: 'todos', texto: 'Todos' },
  { valor: 'en_curso', texto: 'En curso' },
  { valor: 'finalizado', texto: 'Finalizados' },
]

const normalizar = (texto) => texto.normalize('NFD').replace(/[̀-ͯ]/g, '').toLowerCase()

// Médico tratante: los estudios de sus pacientes (escenario "Consultar el historial de estudios"). Se filtran por
// paciente o DNI y por estado; cada fila abre el detalle, desde donde se pide el re-análisis.
export default function Estudios() {
  const navigate = useNavigate()
  const [estudios, setEstudios] = useState([])
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')
  const [busqueda, setBusqueda] = useState('')
  const [filtro, setFiltro] = useState('todos')

  useEffect(() => {
    api.get('/estudios')
      .then((d) => { setEstudios(d.estudios); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [])

  const texto = normalizar(busqueda.trim())
  const filas = estudios.filter((e) => {
    if (filtro === 'en_curso' && e.estado === 'finalizado') return false
    if (filtro === 'finalizado' && e.estado !== 'finalizado') return false
    if (!texto) return true
    const { nombre, apellido, dni } = e.paciente
    return normalizar(`${apellido} ${nombre} ${nombre} ${apellido}`).includes(texto) || dni.includes(texto)
  })

  const columnas = [
    {
      clave: 'paciente',
      titulo: 'Paciente',
      render: (e) => (
        <div className="pacientes__nombre">
          <strong>{e.paciente.apellido}, {e.paciente.nombre}</strong>
          {!e.a_cargo && <Chip tipo="curso">Autorizado</Chip>}
        </div>
      ),
    },
    { clave: 'dni', titulo: 'DNI', render: (e) => e.paciente.dni },
    {
      clave: 'patologias',
      titulo: 'Patologías',
      render: (e) => (
        <>
          {e.patologias.join(', ')}
          {e.cantidad_reanalisis > 0 && (
            <span className="pacientes__suave"> · {e.cantidad_reanalisis === 1 ? '1 re-análisis' : `${e.cantidad_reanalisis} re-análisis`}</span>
          )}
        </>
      ),
    },
    {
      clave: 'estado',
      titulo: 'Estado',
      render: (e) => (
        <div className="estudios__estado">
          <EstadoChip estado={e.estado} />
          {e.es_pompe_urgente && <Chip tipo="atencion">Pompe urgente</Chip>}
        </div>
      ),
    },
    { clave: 'fecha_alta', titulo: 'Alta', render: (e) => fecha(e.fecha_alta) },
  ]

  const sinFiltros = !texto && filtro === 'todos'
  return (
    <>
      <EncabezadoPagina etiqueta="Médico tratante" titulo="Estudios">
        <Boton icono={<Icono nombre="mas" tamano={18} />} onClick={() => navigate('/medico/estudios/nuevo')}>
          Nuevo estudio
        </Boton>
      </EncabezadoPagina>

      {estado === 'cargando' && <p role="status">Cargando estudios…</p>}
      {estado === 'error' && <p role="alert" className="pacientes__error">{error}</p>}
      {estado === 'listo' && (
        <>
          <div className="estudios__filtros">
            <div className="estudios__buscador">
              <Campo etiqueta="Buscar paciente" etiquetaOculta icono="buscar" placeholder="Buscar por paciente o DNI"
                value={busqueda} onChange={(e) => setBusqueda(e.target.value)} />
            </div>
            <Campo etiqueta="Estado" etiquetaOculta opciones={FILTROS} value={filtro} onChange={(e) => setFiltro(e.target.value)} />
          </div>
          <Tabla titulo="Estudios" columnas={columnas} filas={filas}
            onSeleccionar={(e) => navigate(`/medico/estudios/${e.id}`)}
            vacio={sinFiltros ? 'Todavía no diste de alta estudios.' : 'No hay estudios que coincidan con la búsqueda.'} />
        </>
      )}
    </>
  )
}
