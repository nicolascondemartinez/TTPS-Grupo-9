import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client.js'
import Boton from './Boton.jsx'
import Chip from './Chip.jsx'
import Mapa from './Mapa.jsx'
import { useNotificar } from './Notificaciones.jsx'
import Tarjeta from './Tarjeta.jsx'
import { mensajeDeError } from '../pages/acceso/errores.js'

function formatearHora(iso) {
  if (!iso) return ''
  return new Date(iso).toLocaleTimeString('es-AR', { hour: '2-digit', minute: '2-digit' })
}

export default function SeguimientoMuestra({ estudioId, titulo = 'Ubicación de la muestra', onCerrar = null }) {
  const notificar = useNotificar()
  const [datos, setDatos] = useState(null)
  const [actualizando, setActualizando] = useState(false)
  const [error, setError] = useState('')

  const cargar = useCallback(
    async (mostrarAviso = false) => {
      if (!estudioId) return
      setActualizando(true)
      setError('')
      try {
        const res = await api.get(`/estudios/${estudioId}/ubicacion`)
        setDatos(res)
        if (mostrarAviso) {
          if (res.llego_al_laboratorio_central) {
            const hora = formatearHora(res.llegada_central_at)
            notificar(
              hora
                ? `La muestra ya llegó al laboratorio central (${hora})`
                : 'La muestra ya llegó al laboratorio central'
            )
          } else {
            notificar('Ubicación actualizada: todavía no llegó al laboratorio central', 'info')
          }
        }
      } catch (e) {
        setError(mensajeDeError(e))
      } finally {
        setActualizando(false)
      }
    },
    [estudioId, notificar]
  )

  useEffect(() => {
    cargar(false)
  }, [cargar])

  if (!estudioId) return null

  const centrosMapa = (datos?.paradas ?? []).map((p) => ({
    id: p.id,
    nombre: p.es_central ? `#${p.posicion} · ${p.nombre} (Destino final)` : `#${p.posicion} · ${p.nombre}`,
    direccion: p.direccion,
    latitud: p.latitud,
    longitud: p.longitud,
    recogido: p.recogido,
  }))

  return (
    <Tarjeta
      titulo={titulo}
      subtitulo={
        datos?.transportista
          ? `Transportista: ${datos.transportista.nombre} (${datos.transportista.provincia})`
          : `Estudio ${estudioId.slice(0, 8).toUpperCase()}`
      }
      filo
    >
      {!datos && actualizando && <p role="status">Consultando ubicación del transportista…</p>}
      {error && <p role="alert" style={{ color: '#9F1239' }}>{error}</p>}

      {datos && (
        <div style={{ display: 'flex', flexDirection: 'column', gap: '14px' }}>
          <div>
            {datos.llego_al_laboratorio_central ? (
              <Chip tipo="listo">
                Llegó al laboratorio central
                {datos.llegada_central_at ? ` · ${formatearHora(datos.llegada_central_at)}` : ''}
              </Chip>
            ) : (
              <Chip tipo="curso">En camino al laboratorio central (todavía no llegó)</Chip>
            )}
          </div>

          <Mapa
            centros={centrosMapa}
            recorrido={centrosMapa}
            transportista={datos.transportista}
            altura={320}
          />

          <div style={{ display: 'flex', flexWrap: 'wrap', gap: '8px', alignItems: 'center', justifyContent: 'space-between' }}>
            <div style={{ display: 'flex', flexWrap: 'wrap', gap: '6px' }}>
              {datos.paradas.map((p) => (
                <Chip key={p.id} tipo={p.recogido ? 'listo' : 'neutro'}>
                  #{p.posicion} {p.nombre}
                </Chip>
              ))}
            </div>
            <div style={{ display: 'flex', gap: '8px', alignItems: 'center' }}>
              <Boton variante="secundario" disabled={actualizando} onClick={() => cargar(true)}>
                {actualizando ? 'Actualizando…' : 'Actualizar ubicación'}
              </Boton>
              {onCerrar && (
                <Boton variante="ghost" onClick={onCerrar}>
                  Cerrar mapa
                </Boton>
              )}
            </div>
          </div>
        </div>
      )}
    </Tarjeta>
  )
}