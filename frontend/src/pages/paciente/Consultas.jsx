import { useEffect, useId, useRef, useState } from 'react'
import { api } from '../../api/client.js'
import Boton from '../../components/Boton.jsx'
import Chip from '../../components/Chip.jsx'
import EncabezadoPagina from '../../components/EncabezadoPagina.jsx'
import { useSesion } from '../../sesion/SesionContext.jsx'
import { getConversacionChatbot, setConversacionChatbot } from '../../sesion/almacen.js'
import { mensajeDeError } from '../acceso/errores.js'
import './consultas.css'

const LARGO_MAXIMO = 1000 // el mismo que valida el backend

// Respuestas que no contestan la pregunta: se marcan para que no parezcan una respuesta más.
const MARCAS = {
  derivar_medico: { texto: 'Consultalo con tu médico', tipo: 'atencion' },
  fuera_de_alcance: { texto: 'Fuera de tema', tipo: 'neutro' },
  sin_informacion: { texto: 'Sin información', tipo: 'neutro' },
}

const SALUDO = {
  id: 'saludo',
  autor: 'asistente',
  texto: 'Hola, soy el asistente automático de Exoma. Puedo responder preguntas generales sobre estudios genéticos '
    + 'y sobre Fabry, Pompe, Gaucher, mucopolisacaridosis tipo 1 y ASMD.',
}

// Paciente: consultas al chatbot (escenario "Consultar al chatbot"). Escribe una pregunta, el sistema la manda al
// módulo de chatbot y muestra la respuesta tal cual. La conversación sigue con el mismo id y queda guardada en la
// pestaña hasta cerrar sesión, así no se pierde al ir a otra pantalla.
export default function Consultas() {
  const { usuario } = useSesion()
  const ayudaId = useId()
  const [conversacion, setConversacion] = useState(() => getConversacionChatbot(usuario?.id)
    ?? { conversacionId: null, mensajes: [] })
  const [pregunta, setPregunta] = useState('')
  const [esperando, setEsperando] = useState(false)
  const finRef = useRef(null)
  const campoRef = useRef(null)

  useEffect(() => {
    setConversacionChatbot(usuario?.id, conversacion.mensajes.length ? conversacion : null)
  }, [usuario?.id, conversacion])

  useEffect(() => {
    finRef.current?.scrollIntoView?.({ block: 'end', behavior: 'smooth' })
  }, [conversacion.mensajes.length, esperando])

  const agregar = (...mensajes) => setConversacion((c) => ({ ...c, mensajes: [...c.mensajes, ...mensajes] }))

  async function enviar(texto, { repetida = false } = {}) {
    texto = texto.trim()
    if (!texto || esperando) return
    // al reintentar, la pregunta ya está en el chat: solo se saca el error
    if (repetida) setConversacion((c) => ({ ...c, mensajes: c.mensajes.filter((m) => m.autor !== 'error') }))
    else {
      agregar({ id: crypto.randomUUID(), autor: 'paciente', texto })
      setPregunta('')
    }
    setEsperando(true)
    try {
      const r = await api.post('/chatbot', { pregunta: texto, conversacion_id: conversacion.conversacionId })
      setConversacion((c) => ({
        conversacionId: r.conversacion_id,
        mensajes: [...c.mensajes, { id: crypto.randomUUID(), autor: 'asistente', texto: r.respuesta, tipo: r.tipo }],
      }))
    } catch (e) {
      agregar({ id: crypto.randomUUID(), autor: 'error', texto: mensajeDeError(e), pregunta: texto })
    } finally {
      setEsperando(false)
      campoRef.current?.focus()
    }
  }

  function alEnviar(ev) {
    ev.preventDefault()
    enviar(pregunta)
  }

  // Enter envía; Shift+Enter hace un salto de línea
  function alTeclear(ev) {
    if (ev.key === 'Enter' && !ev.shiftKey && !ev.nativeEvent.isComposing) {
      ev.preventDefault()
      enviar(pregunta)
    }
  }

  function nuevaConversacion() {
    setConversacion({ conversacionId: null, mensajes: [] })
    setPregunta('')
    campoRef.current?.focus()
  }

  const mensajes = [SALUDO, ...conversacion.mensajes]
  return (
    <>
      <EncabezadoPagina etiqueta="Paciente" titulo="Consultas">
        {conversacion.mensajes.length > 0 && (
          <Boton variante="secundario" onClick={nuevaConversacion} disabled={esperando}>Nueva conversación</Boton>
        )}
      </EncabezadoPagina>

      <section className="consultas" aria-label="Chat con el asistente">
        <p className="consultas__aviso">
          Es un asistente automático: no reemplaza a tu médico ni da diagnósticos. No escribas tu nombre, tu DNI ni
          tus resultados.
        </p>

        <ol className="consultas__mensajes" role="log" aria-live="polite" aria-relevant="additions">
          {mensajes.map((m) => <Mensaje key={m.id} mensaje={m} alReintentar={() => enviar(m.pregunta, { repetida: true })} esperando={esperando} />)}
          {esperando && (
            <li className="consultas__mensaje consultas__mensaje--asistente">
              <span className="consultas__autor">Asistente</span>
              <span className="consultas__escribiendo" role="status">Escribiendo<span aria-hidden="true">…</span></span>
            </li>
          )}
          <li ref={finRef} aria-hidden="true" className="consultas__fin" />
        </ol>

        <form className="consultas__form" onSubmit={alEnviar}>
          <label htmlFor={`${ayudaId}-campo`} className="sr-only">Tu pregunta</label>
          <textarea
            ref={campoRef}
            id={`${ayudaId}-campo`}
            className="campo consultas__campo"
            rows={2}
            maxLength={LARGO_MAXIMO}
            value={pregunta}
            onChange={(e) => setPregunta(e.target.value)}
            onKeyDown={alTeclear}
            placeholder="Escribí tu pregunta…"
            aria-describedby={ayudaId}
          />
          <div className="consultas__pie">
            <span id={ayudaId} className="campo-grupo__ayuda">
              Enter para enviar, Shift+Enter para otra línea · {pregunta.length}/{LARGO_MAXIMO}
            </span>
            <Boton type="submit" disabled={esperando || !pregunta.trim()}>{esperando ? 'Enviando…' : 'Enviar'}</Boton>
          </div>
        </form>
      </section>
    </>
  )
}

function Mensaje({ mensaje: m, alReintentar, esperando }) {
  if (m.autor === 'error') {
    return (
      <li className="consultas__mensaje consultas__mensaje--error">
        <span role="alert">{m.texto}</span>
        <Boton variante="ghost" onClick={alReintentar} disabled={esperando}>Reintentar</Boton>
      </li>
    )
  }
  const marca = MARCAS[m.tipo]
  return (
    <li className={`consultas__mensaje consultas__mensaje--${m.autor}${marca ? ' consultas__mensaje--marcado' : ''}`}>
      <span className="consultas__autor">{m.autor === 'paciente' ? 'Vos' : 'Asistente'}</span>
      {marca && <Chip tipo={marca.tipo}>{marca.texto}</Chip>}
      <p className="consultas__texto">{m.texto}</p>
    </li>
  )
}
