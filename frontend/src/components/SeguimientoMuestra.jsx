import { useCallback, useEffect, useState } from 'react'
import { api } from '../api/client.js'
import Boton from './Boton.jsx'
import Chip from './Chip.jsx'
import Mapa from './Mapa.jsx'
import Tarjeta from './Tarjeta.jsx'
import { mensajeDeError } from '../pages/acceso/errores.js'

/**
 * Muestra en un mapa la ubicación actual (GPS simulado) del transportista y el recorrido
 * de un estudio en estado `en_camino_laboratorio_central`.
 */
export default function SeguimientoMuestra({ estudioId, titulo = 'Ubicación de la muestra', onCerrar = null }) {
  const [datos, setDatos] = useState(null)
  const [actualizando, setActualizando] = useState(false)
  const [error, setError] = useState('')

  const cargar = useCallback(async () => {
    if (!estudioId) return
    setActualizando(true)
    setError('')
    try {
      const res = await api.get(`/estudios/${estudioId}/ubicacion`)
      setDatos(res)
    } catch (e) {
      setError(mensajeDeError(e))
    } finally {
      setActualizando(false)
    }
  }, [estudioId])

  useEffect(() => {
    cargar()
  }, [cargar])

  if (!estudioId) return null

  const centrosMapa = (datos?.paradas ?? []).map((p) => ({
    id: p.id,
    nombre: `#${p.posicion} · ${p.nombre}`,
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
              <Boton variante="secundario" disabled={actualizando} onClick={cargar}>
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