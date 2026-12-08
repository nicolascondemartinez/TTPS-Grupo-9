import { useId, useState } from 'react'
import Icono from './Icono.jsx'

// Campo de formulario con etiqueta siempre presente (visible u oculta con etiquetaOculta).
// Acepta cualquier prop de <input>. Con `opciones` ([{ valor, texto, deshabilitada? }]) se dibuja un <select>.
// Si el type es "password", agrega un ojo para mostrar u ocultar la contraseña.
export default function Campo({ etiqueta, etiquetaOculta = false, ayuda, error, icono, opciones, id, type, ...props }) {
  const autoId = useId()
  const [verContrasena, setVerContrasena] = useState(false)
  const esContrasena = type === 'password'
  const campoId = id ?? autoId
  const ayudaId = `${campoId}-ayuda`
  const describedBy = error || ayuda ? ayudaId : undefined

  const control = opciones ? (
    <select id={campoId} className="campo" aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...props}>
      {opciones.map((o) => <option key={o.valor} value={o.valor} disabled={o.deshabilitada}>{o.texto}</option>)}
    </select>
  ) : (
    <input id={campoId} className="campo" type={esContrasena && verContrasena ? 'text' : type} aria-invalid={error ? true : undefined} aria-describedby={describedBy} {...props} />
  )

  const controlFinal = esContrasena ? (
    <div className="campo-con-ojo">
      {control}
      <button
        type="button" className="campo-con-ojo__boton"
        aria-label={verContrasena ? 'Ocultar contraseña' : 'Mostrar contraseña'}
        onClick={() => setVerContrasena((v) => !v)}
      >
        <Icono nombre={verContrasena ? 'ojo-tachado' : 'ojo'} tamano={20} />
      </button>
    </div>
  ) : control

  return (
    <div className="campo-grupo">
      <label htmlFor={campoId} className={etiquetaOculta ? 'sr-only' : 'campo-grupo__label'}>{etiqueta}</label>
      {icono ? (
        <div className="campo-con-icono">
          <span className="campo-con-icono__icono"><Icono nombre={icono} tamano={18} /></span>
          {controlFinal}
        </div>
      ) : controlFinal}
      {error && <span id={ayudaId} className="campo-grupo__error">{error}</span>}
      {!error && ayuda && <span id={ayudaId} className="campo-grupo__ayuda">{ayuda}</span>}
    </div>
  )
}