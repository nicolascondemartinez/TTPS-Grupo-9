import { ESTADOS_CUPON } from '../constants/estados.js'
import Chip from './Chip.jsx'
import Tabla from './Tabla.jsx'
import './cupones.css'

export const fecha = (iso) => (iso ? new Date(`${iso.slice(0, 10)}T12:00:00`).toLocaleDateString('es-AR') : '—')
const nombre = (p) => (p ? `${p.apellido}, ${p.nombre}` : '—')
// El código de a 4 caracteres, igual que en el PDF: "2ded2dc3" -> "2ded 2dc3"
export const codigoLegible = (codigo) => codigo.match(/.{1,4}/g).join(' ')
// Se puede imprimir mientras se pueda usar (el backend también lo controla)
export const sePuedeImprimir = (c) => ['disponible', 'medico', 'paciente'].includes(c.estado)

// Cupones de descuento en una tabla (gerente médico y médico). `textos` cambia el nombre de algún estado según quién
// mira (al médico, "Asignado a médico" le dice "Para asignar"); `conMedico` muestra la columna del médico;
// `acciones(cupon)` dibuja los botones de cada fila.
//
//   <TablaCupones cupones={cupones} conMedico acciones={(c) => <Boton>…</Boton>} />
export default function TablaCupones({ cupones, textos = {}, conMedico = false, acciones, vacio }) {
  const estados = { ...ESTADOS_CUPON, ...textos }
  const columnas = [
    { clave: 'codigo', titulo: 'Código', render: (c) => <span className="cupones__codigo">{codigoLegible(c.codigo)}</span> },
    { clave: 'descuento', titulo: 'Descuento', render: (c) => `${c.descuento_porcentaje} %` },
    {
      clave: 'estado',
      titulo: 'Estado',
      render: (c) => {
        const info = estados[c.estado] ?? { texto: c.estado, tipo: 'neutro' }
        return <Chip tipo={info.tipo}>{info.texto}</Chip>
      },
    },
    ...(conMedico ? [{ clave: 'medico', titulo: 'Médico', render: (c) => nombre(c.medico) }] : []),
    { clave: 'paciente', titulo: 'Paciente', render: (c) => nombre(c.paciente) },
    { clave: 'vence', titulo: 'Vence', render: (c) => fecha(c.fecha_vencimiento) },
    { clave: 'acciones', titulo: <span className="sr-only">Acciones</span>, render: (c) => <div className="cupones__acciones">{acciones(c)}</div> },
  ]
  return <Tabla titulo="Cupones" columnas={columnas} filas={cupones.map((c) => ({ ...c, id: c.codigo }))} vacio={vacio} />
}
