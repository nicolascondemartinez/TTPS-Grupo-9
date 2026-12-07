def create_app(config_name: str | None = None):
    from dotenv import load_dotenv
    load_dotenv()

    from flask import Flask
    import click
    from flask_cors import CORS

    from src.config import get_config
    from src.web.controllers import register_controllers
    from src.core.database import init_db, import_all_models
    from src.core.common.errors import register_error_handlers
    from src.core.avisos.mail_service import init_mail

    app = Flask(__name__)
    app.config.from_object(get_config(config_name))
    CORS(app, origins=[app.config["FRONTEND_URL"]], supports_credentials=True)
    import_all_models()
    init_db(app)
    init_mail(app)
    register_error_handlers(app)
    register_controllers(app)
    from src.core.jobs.scheduler import iniciar_scheduler
    iniciar_scheduler(app)

    @app.cli.command("reset-db")
    def _reset_db():
        from src.core.database import reset_db
        reset_db()

    @app.cli.command("seed-db")
    def _seed_db():
        from src.core.database import seed_db
        seed_db()

    @app.cli.command("procesar-inasistencias")
    def _procesar_inasistencias():
        from src.core.avisos.mail_service import get_mail_sender
        from src.core.database import nueva_sesion
        from src.core.turnos.service import procesar_inasistencias

        with nueva_sesion() as session:
            resumen = procesar_inasistencias(session, mail=get_mail_sender())
            print(
                f"Inasistencias procesadas del dia {resumen['fecha_corte']}: "
                f"{resumen['procesados']} turnos y {resumen['pagos_perdidos']} pagos perdidos"
            )
    
    @app.cli.command("ejecutar-tarea")
    @click.argument("nombre")
    @click.option("--fecha", default=None, help="Simular el día de hoy (AAAA-MM-DD)")
    def _ejecutar_tarea(nombre, fecha):
        """Corre una tarea programada ahora: flask ejecutar-tarea recordatorios_turno [--fecha 2026-12-10]"""
        from datetime import date

        from src.core.avisos.mail_service import get_mail_sender
        from src.core.jobs.registro import ejecutar

        corrida = ejecutar(nombre, disparado_por="consola", mail=get_mail_sender(),
                           hoy=date.fromisoformat(fecha) if fecha else None)
        print(f"{nombre}: {'OK' if corrida.ok else 'ERROR'} {corrida.resumen or corrida.error}")
        
    return app