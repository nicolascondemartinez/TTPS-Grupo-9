import { Navigate, Route, Routes } from 'react-router-dom'
import EnConstruccion from './components/EnConstruccion.jsx'
import Design from './design/Design.jsx'
import AppLayout from './layout/AppLayout.jsx'
import { MENU } from './constants/roles.js'
import CambioContrasena from './pages/acceso/CambioContrasena.jsx'
import Cupones from './pages/gerente/Cupones.jsx'
import FormularioPatologia from './pages/gerente/FormularioPatologia.jsx'
import Patologias from './pages/gerente/Patologias.jsx'
import AltaEstudio from './pages/medico/AltaEstudio.jsx'
import Reanalisis from './pages/medico/Reanalisis.jsx'
import EstudiosMedico from './pages/medico/Estudios.jsx'
import EstudioDetalle from './pages/medico/EstudioDetalle.jsx'
import MisEstudios from './pages/paciente/MisEstudios.jsx'
import Consultas from './pages/paciente/Consultas.jsx'
import MisMedicos from './pages/paciente/MisMedicos.jsx'
import FichaPaciente from './pages/medico/FichaPaciente.jsx'
import AltaPaciente from './pages/medico/AltaPaciente.jsx'
import CuponesMedico from './pages/medico/Cupones.jsx'
import PacientesMedico from './pages/medico/Pacientes.jsx'
import Ingreso from './pages/acceso/Ingreso.jsx'
import Registro from './pages/acceso/Registro.jsx'
import Presupuestos from './pages/administrativo/Presupuestos.jsx'
import Turno from './pages/paciente/Turno.jsx'
import PresupuestoPago from './pages/paciente/PresupuestoPago.jsx'
import VerificarCodigo from './pages/acceso/VerificarCodigo.jsx'
import RutaProtegida from './sesion/RutaProtegida.jsx'
import { useSesion } from './sesion/SesionContext.jsx'
import { AvisosProvider } from './avisos/AvisosContext.jsx'
import Avisos from './pages/avisos/Avisos.jsx'
import OrdenDelDia from './pages/transportista/OrdenDelDia.jsx'
import Transportistas from './pages/administrativo/Transportistas.jsx'
import FormularioTransportista from './pages/administrativo/FormularioTransportista.jsx'
import Lotes from './pages/administrativo/Lotes.jsx'
import LogisticaAdmin from './pages/administrativo/Logistica.jsx'
import EstudiosAdmin from './pages/administrativo/Estudios.jsx'
import EstudiosAAnalizar from './pages/bioinformatico/Estudios.jsx'
import Analisis from './pages/bioinformatico/Analisis.jsx'
import ObrasSocialesAdmin from './pages/administrativo/ObrasSociales.jsx'
import TurnosAdmin from './pages/administrativo/Turnos.jsx'
import Movimientos from './pages/administrativo/Movimientos.jsx'
import Tareas from './pages/administrativo/Tareas.jsx'

// Lleva a cada usuario a la primera pantalla de su rol (solo se renderiza con sesión: lo garantiza RutaProtegida).
function Inicio() {
  const { usuario } = useSesion()
  return <Navigate to={MENU[usuario.rol][0].ruta} replace />
}

// Rutas de la aplicación.
// Para sumar una pantalla interna: agregar <Route path="/rol/algo" element={<MiPantalla />} />
// dentro de <AppLayout> (y su ítem en constants/roles.js si va en el menú).
export default function App() {
  const rutasDelMenu = [...new Set(Object.values(MENU).flat().map((i) => i.ruta))]

  return (
    <Routes>
      <Route path="/design" element={<Design />} />
      <Route path="/ingreso" element={<Ingreso />} />
      <Route path="/registro" element={<Registro />} />
      <Route path="/acceso/verificar" element={<VerificarCodigo />} />
      <Route path="/acceso/cambiar-contrasena" element={<CambioContrasena />} />

      <Route element={<RutaProtegida />}>
        <Route element={<AvisosProvider><AppLayout /></AvisosProvider>}>
          <Route index element={<Inicio />} />
          <Route path="/transportista/orden-del-dia" element={<OrdenDelDia />} />
          {/* Pantallas reales: van acá, antes de las rutas provisorias */}
          <Route path="/avisos" element={<Avisos />} />
          <Route path="/gerente/patologias" element={<Patologias />} />
          <Route path="/gerente/cupones" element={<Cupones />} />
          <Route path="/paciente/pagos" element={<PresupuestoPago />} />
          <Route path="/paciente/turno" element={<Turno />} />
          <Route path="/administrativo/presupuestos" element={<Presupuestos />} />
          <Route path="/administrativo/obras-sociales" element={<ObrasSocialesAdmin />} />
          <Route path="/administrativo/turnos" element={<TurnosAdmin />} />
          <Route path="/administrativo/movimientos" element={<Movimientos />} />
          <Route path="/administrativo/tareas" element={<Tareas />} />
          <Route path="/administrativo/lotes" element={<Lotes />} />
          <Route path="/administrativo/logistica" element={<LogisticaAdmin />} />
          <Route path="/administrativo/transportistas" element={<Transportistas />} />
          <Route path="/administrativo/transportistas/nuevo" element={<FormularioTransportista />} />
          <Route path="/administrativo/estudios" element={<EstudiosAdmin />} />
          <Route path="/gerente/patologias/nueva" element={<FormularioPatologia />} />
          <Route path="/gerente/patologias/:id" element={<FormularioPatologia />} />
          <Route path="/medico/pacientes" element={<PacientesMedico />} />
          <Route path="/medico/pacientes/nuevo" element={<AltaPaciente />} />
          <Route path="/medico/pacientes/:id" element={<FichaPaciente />} />
          <Route path="/medico/estudios/nuevo" element={<AltaEstudio />} />
          <Route path="/medico/estudios/:id/reanalisis" element={<Reanalisis />} />
          <Route path="/medico/estudios" element={<EstudiosMedico />} />
          <Route path="/medico/estudios/:id" element={<EstudioDetalle />} />
          <Route path="/paciente/estudios" element={<MisEstudios />} />
          <Route path="/paciente/consultas" element={<Consultas />} />
          <Route path="/paciente/medicos" element={<MisMedicos />} />
          <Route path="/medico/cupones" element={<CuponesMedico />} />
          <Route path="/bioinformatico/estudios" element={<EstudiosAAnalizar />} />
          <Route path="/bioinformatico/analisis/:id" element={<Analisis />} />

          {rutasDelMenu.map((ruta) => <Route key={ruta} path={ruta} element={<EnConstruccion />} />)}
          <Route path="*" element={<EnConstruccion titulo="Página no encontrada" />} />
        </Route>
      </Route>
    </Routes>
  )
}
