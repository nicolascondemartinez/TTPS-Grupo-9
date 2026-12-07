import { useEffect, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Campo from '../../components/Campo.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import Monto from '../../components/Monto.jsx'
import { useNotificar } from '../../components/Notificaciones.jsx'
import Tabla from '../../components/Tabla.jsx'
import Tarjeta from '../../components/Tarjeta.jsx'
import { mensajeDeError } from '../acceso/errores.js'
import './administrativo.css'

const ORIGENES = [
  { valor: '', texto: 'Todos' },
  { valor: 'paciente', texto: 'Paciente' },
  { valor: 'obra_social', texto: 'Obra social' },
]
const CONCEPTOS = [
  { valor: '', texto: 'Todos' },
  { valor: 'estudio', texto: 'Pago del estudio' },
  { valor: 'diferencia_cobertura', texto: 'Diferencia de cobertura' },
  { valor: 'cobertura_obra_social', texto: 'Cobertura de obra social' },
]
const SIN_FILTROS = { desde: '', hasta: '', origen: '', concepto: '' }

const fechaHora = (iso) => new Date(iso).toLocaleString('es-AR', { dateStyle: 'short', timeStyle: 'short' })
const dia = (texto) => new Date(`${texto}T12:00:00-03:00`).toLocaleDateString('es-AR')

// "?desde=...&origen=..." con los filtros que tienen valor.
function parametros(filtros) {
  const texto = new URLSearchParams(Object.entries(filtros).filter(([, v]) => v)).toString()
  return texto ? `?${texto}` : ''
}

// Administrativo: registro financiero ("Ver los movimientos financieros"). Cada pago queda registrado y no
// se modifica nunca; de acá salen la caja, lo cobrado a cada obra social y lo que deben los pacientes.
export default function Movimientos() {
  const notificar = useNotificar()
  const [borrador, setBorrador] = useState(SIN_FILTROS) // lo que se está escribiendo en los filtros
  const [filtros, setFiltros] = useState(SIN_FILTROS) // los filtros aplicados
  const [movimientos, setMovimientos] = useState([])
  const [resumen, setResumen] = useState(null)
  const [estado, setEstado] = useState('cargando') // cargando | listo | error
  const [error, setError] = useState('')

  useEffect(() => {
    const qs = parametros(filtros)
    setEstado('cargando')
    Promise.all([api.get(`/movimientos${qs}`), api.get(`/movimientos/resumen${qs}`)])
      .then(([lista, totales]) => { setMovimientos(lista.movimientos); setResumen(totales); setEstado('listo') })
      .catch((e) => { setError(mensajeDeError(e)); setEstado('error') })
  }, [filtros])

  const cambiar = (campo) => (e) => setBorrador((b) => ({ ...b, [campo]: e.target.value }))
  const aplicar = (e) => { e.preventDefault(); setFiltros(borrador) }
  const limpiar = () => { setBorrador(SIN_FILTROS); setFiltros(SIN_FILTROS) }
  const exportar = () =>
    api.descargar(`/movimientos.csv${parametros(filtros)}`, 'movimientos.csv')
      .catch((e) => notificar(mensajeDeError(e), 'error'))

  const columnas = [
    { clave: 'fecha', titulo: 'Fecha', render: (m) => fechaHora(m.fecha) },
    { clave: 'paciente', titulo: 'Paciente', render: (m) => <>{m.paciente}<span className="admin__detalle">DNI {m.dni}</span></> },
    {
      clave: 'concepto',
      titulo: 'Concepto',
      render: (m) => (
        <>
          {m.concepto_texto}
          {m.cuota && <span className="admin__detalle">Cuota {m.cuota.numero} de {m.cuota.de} (Mercado Pago)</span>}
          {m.obra_social && <span className="admin__detalle">{m.obra_social}</span>}
          {m.cupon && <span className="admin__detalle">Cupón {m.cupon}: −<Monto valor={m.descuento} /></span>}
        </>
      ),
    },
    { clave: 'origen', titulo: 'Origen', render: (m) => (m.origen === 'obra_social' ? 'Obra social' : 'Paciente') },
    { clave: 'monto', titulo: 'Monto', render: (m) => <Monto valor={m.monto} /> },
  ]

  return (
    <>
      <EncabezadoPagina etiqueta="Pagos" titulo="Movimientos">
        <Boton variante="secundario" onClick={exportar} disabled={estado !== 'listo' || movimientos.length === 0}>
          Exportar CSV
        </Boton>
      </EncabezadoPagina>

      <form className="admin__filtros" onSubmit={aplicar}>
        <Campo etiqueta="Desde" type="date" value={borrador.desde} onChange={cambiar('desde')} />
        <Campo etiqueta="Hasta" type="date" value={borrador.hasta} onChange={cambiar('hasta')} />
        <Campo etiqueta="Origen" opciones={ORIGENES} value={borrador.origen} onChange={cambiar('origen')} />
        <Campo etiqueta="Concepto" opciones={CONCEPTOS} value={borrador.concepto} onChange={cambiar('concepto')} />
        <Boton type="submit">Filtrar</Boton>
        <Boton variante="ghost" onClick={limpiar}>Limpiar</Boton>
      </form>

      {estado === 'cargando' && <p role="status">Cargando movimientos…</p>}
      {estado === 'error' && <p role="alert" className="admin__error">{error}</p>}
      {estado === 'listo' && (
        <>
          <div className="admin__resumen">
            {[
              ['Total cobrado', resumen.total],
              ['De pacientes', resumen.de_pacientes],
              ['De obras sociales', resumen.de_obras_sociales],
              ['Descontado con cupones', resumen.descuentos],
            ].map(([texto, valor]) => (
              <Tarjeta key={texto}>
                <dl className="admin__total"><dt>{texto}</dt><dd><Monto valor={valor} /></dd></dl>
              </Tarjeta>
            ))}
          </div>

          <Tabla titulo="Movimientos" columnas={columnas} filas={movimientos} vacio="No hay movimientos con esos filtros." />

          <div className="admin__tablas">
            <section>
              <h2 className="admin__subtitulo">Caja por día</h2>
              <Tabla
                titulo="Caja por día" vacio="Sin movimientos."
                columnas={[
                  { clave: 'fecha', titulo: 'Día', render: (d) => dia(d.fecha) },
                  { clave: 'total', titulo: 'Total', render: (d) => <Monto valor={d.total} /> },
                ]}
                filas={resumen.caja_por_dia.map((d) => ({ ...d, id: d.fecha }))}
              />
            </section>
            <section>
              <h2 className="admin__subtitulo">Cobrado por obra social</h2>
              <Tabla
                titulo="Cobrado por obra social" vacio="Ninguna obra social pagó en este período."
                columnas={[
                  { clave: 'obra_social', titulo: 'Obra social' },
                  { clave: 'cantidad', titulo: 'Estudios' },
                  { clave: 'total', titulo: 'Total', render: (o) => <Monto valor={o.total} /> },
                ]}
                filas={resumen.por_obra_social.map((o) => ({ ...o, id: o.obra_social }))}
              />
            </section>
            <section>
              <h2 className="admin__subtitulo">Pendiente de pago</h2>
              <Tabla
                titulo="Pendiente de pago de los pacientes" vacio="Ningún paciente tiene pagos pendientes."
                columnas={[
                  { clave: 'paciente', titulo: 'Paciente', render: (d) => <>{d.paciente}<span className="admin__detalle">DNI {d.dni}</span></> },
                  {
                    clave: 'cuotas',
                    titulo: 'Cuotas',
                    render: (d) => (d.cuotas ? `${d.cuotas.pagadas} de ${d.cuotas.de} pagadas` : 'Sin plan'),
                  },
                  { clave: 'monto', titulo: 'Debe', render: (d) => <Monto valor={d.monto} /> },
                ]}
                filas={resumen.deuda_por_paciente.map((d) => ({ ...d, id: d.estudio_id }))}
              />
            </section>
          </div>
        </>
      )}
    </>
  )
}