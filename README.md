# ⚡ AegisCloud Sentinel — Plataforma Cloud-Native de Telemetría Industrial IoT, Gestión de Activos y Resiliencia en AWS

> **Proyecto Final — Computación en la Nube (AWS)**  
> **Profesor:** Victor Hugo Vega Fregoso  
> **Alumno:** Julio Angulo (`julio.angulo0549@alumnos.udg.mx`) — Universidad de Guadalajara (UdeG)  
> **Cuenta AWS Desplegada:** `471112618125` | **Región:** `us-east-1` (N. Virginia)

---

## 📌 Descripción General del Proyecto

**AegisCloud Sentinel** es una aplicación web Full-Stack Cloud-Native diseñada para el monitoreo industrial en tiempo real de activos críticos (turbinas de cogeneración, compresores hidráulicos, celdas robóticas CNC, sistemas de enfriamiento criogénico y subestaciones trifásicas), detección automática de anomalías operativas y continuidad de negocio garantizada mediante un **Motor de Resiliencia Multicapa con Auto-Recuperación (Self-Healing)** sobre **Amazon Web Services (AWS)**.

### ✅ Cumplimiento Estricto de las Reglas de Evaluación

1. **Regla #1 — Cero Clics en la Consola Web de AWS (100% Infraestructura como Código):**
   - Toda la infraestructura principal se construye, configura, versiona y puebla automáticamente mediante [`infra/deploy_aws_infra.py`](infra/deploy_aws_infra.py) (en Python con `boto3`) y [`deploy.sh`](deploy.sh) (en Shell Script).
   - También incluye [`infra/teardown_aws_infra.py`](infra/teardown_aws_infra.py) para destruir limpiamente el entorno cuando finalice la evaluación.
2. **Regla #2 — Pruebas de Resiliencia (*"Demuéstrame que no se rompe"*):**
   - Implementa un **Circuit Breaker de 3 estados (`CLOSED` -> `OPEN` -> `HALF_OPEN`)** en [`backend/resilience_engine.py`](backend/resilience_engine.py).
   - Ante la caída o throttling de **Amazon DynamoDB**, las lecturas conmutan en `< 2 ms` hacia una **Caché Local Read-Through** y las escrituras se aseguran simultáneamente en una **Cola de Contingencia en Amazon S3 (`failover-buffer/`)** y en un **Write-Ahead Log local en SQLite (`WAL`)** sin errores HTTP 500.
   - Al restablecerse el servicio, el motor ejecuta **Self-Healing (`recover_and_replay`)**, drenando el 100% de las transacciones retenidas hacia DynamoDB con **0.0% de pérdida de datos**.
   - Incluye aislamiento de tramas corruptas (**Poison Pills**) en una bóveda **Dead-Letter Quarantine (`dlq-quarantine/`)** en Amazon S3 con notificación inmediata por **Amazon SNS**.
3. **Regla #3 — Categoría de Aplicación Web:**
   - Servidor backend asíncrono en Python (**Starlette + Uvicorn**) integrado con un **Dashboard Web SPA interactivo** con gráficas en vivo (Chart.js), CRUD de activos industriales, simulador de telemetría, gestor de snapshots en Amazon S3 y un **Laboratorio Interactivo de Chaos Engineering**.
4. **Regla #4 — Alcance de Ingeniería de 1 Mes:**
   - Arquitectura multicapa que integra **6 servicios reales de AWS en vivo**, suite automatizada de pruebas de caos ([`tests/resilience_suite.py`](tests/resilience_suite.py)), generador automatizado de diagramas y documentación técnica en PDF ([`docs/generate_docs_and_slides.py`](docs/generate_docs_and_slides.py)) y presentación interactiva HTML5 con cronómetro de defensa.

---

## 🏗️ Servicios de AWS Integrados y Aprovisionados Automáticamente

| # | Servicio AWS | Recursos Aprovisionados (`us-east-1`) | Función dentro de la Arquitectura |
|---|---|---|---|
| 1 | **Amazon DynamoDB** | `AegisCloud_Devices_Sensors`<br>`AegisCloud_Telemetry_Events`<br>`AegisCloud_Incidents_Resilience` | Persistencia NoSQL On-Demand (`PAY_PER_REQUEST`) de baja latencia para inventario de nodos IoT, series de tiempo de telemetría e historial de incidentes. |
| 2 | **Amazon S3** | `s3://aegiscloud-sentinel-471112618125-us-east-1` *(Versioning Enabled)* | Bóveda resiliente con versionado activo para Snapshots DR (`backups/`), Cola de Contingencia (`failover-buffer/`), Cuarentena Forense DLQ (`dlq-quarantine/`) y Portal Cloud HTTPS. |
| 3 | **Amazon SNS** | `AegisCloud-CriticalAlerts-Topic` | Bus Pub/Sub para distribución instantánea de alertas críticas por sobrecarga térmica/presión y alertas forenses de tramas corruptas. |
| 4 | **AWS Systems Manager** | `/aegiscloud/sentinel/config`<br>`/aegiscloud/sentinel/resilience_state` | **SSM Parameter Store** para configuración dinámica en la nube y registro centralizado del estado del Circuit Breaker. |
| 5 | **Amazon EventBridge** | `AegisCloud-Watchdog-Heartbeat` | Regla serverless programada (`rate(15 minutes)`) que ejecuta pulsos de auditoría automática hacia el tópico de alertas. |
| 6 | **Amazon CloudWatch** | Namespace `AegisCloud/Operations`<br>LogGroup `/aegiscloud/sentinel/telemetry-engine`<br>Alarm `AegisCloud-CriticalAnomaly-Alarm` | Publicación de métricas operativas en tiempo real, streaming de logs JSON estructurados y alarma automática conectada a SNS. |

---

## 🚀 Guía Rápida de Despliegue desde Cero

### 1. Clonar el repositorio e instalar dependencias
```bash
git clone https://github.com/julio-angulo/aegiscloud-aws-sentinel.git
cd aegiscloud-aws-sentinel
python -m pip install -r requirements.txt
```

### 2. Configurar credenciales de AWS
Configura tus credenciales en `~/.aws/credentials` o crea un archivo `.env` en la raíz del proyecto a partir de `.env.example`:
```bash
cp .env.example .env
```

### 3. Ejecutar el despliegue automatizado y levantar la aplicación web
Puedes ejecutar el pipeline completo con el script en **Shell (Bash)** o en **Windows Batch**:
```bash
bash deploy.sh
```
O bien ejecutar cada fase de manera modular con Python:
```bash
# 1. Aprovisionar los 6 servicios en AWS us-east-1 automáticamente (0 clics en consola)
python infra/deploy_aws_infra.py

# 2. Ejecutar la suite de 5 Pruebas de Resiliencia ("Demuéstrame que no se rompe")
python tests/resilience_suite.py

# 3. Iniciar la aplicación web en http://127.0.0.1:8050
python app.py
```

---

## 📂 Estructura del Repositorio y Entregables

```text
aegiscloud-aws-sentinel/
├── deploy.sh                         # Script Shell (Bash) de despliegue integral automatizado
├── run_demo.bat                      # Script de arranque rápido en Windows para la demostración en vivo
├── app.py                            # Servidor Web Full-Stack (Starlette + Uvicorn REST API & SPA)
├── requirements.txt                  # Dependencias Python del proyecto
├── infra/
│   ├── deploy_aws_infra.py           # Script IaC en Python (Boto3) que construye los 6 servicios en AWS
│   ├── teardown_aws_infra.py         # Script de destrucción limpia de recursos AWS
│   ├── lambda_handler.py             # Módulo procesador serverless de telemetría y anomalías
│   └── aws_manifest.json             # Manifiesto real con ARNs, Tablas, Bucket S3 y URLs desplegadas
├── backend/
│   ├── config.py                     # Cargador de entorno y auto-resolución de credenciales CloudFormation
│   ├── aws_gateway.py                # Cliente unificado multi-servicio AWS con conmutación por error
│   └── resilience_engine.py          # Motor Circuit Breaker (CLOSED/OPEN/HALF-OPEN) + SQLite WAL + Cache
├── frontend/
│   ├── index.html                    # Interfaz Web SPA (Monitoreo, Laboratorio Chaos, Activos, Bóveda S3)
│   ├── styles.css                    # Estilos Enterprise Dark Mode
│   └── app.js                        # Lógica reactiva, gráficas Chart.js y controles de Chaos Engineering
├── tests/
│   ├── resilience_suite.py           # Suite ejecutable de 5 pruebas de resistencia contra AWS en vivo
│   └── resilience_report.json        # Evidencia empírica verificada (5/5 PASSED, 0.0% pérdida de datos)
└── docs/
    ├── Documentacion_Proyecto_Final_AWS_AegisCloud.pdf  # ENTREGABLE PDF: Documentación Técnica Completa
    ├── Presentacion_Defensa_AegisCloud_AWS.pdf          # ENTREGABLE PDF: Diapositivas para Defensa en Clase
    ├── presentacion_interactiva.html                    # Presentación Web HTML5 con cronómetro de 5+5 min
    ├── GUION_DEFENSA_EN_VIVO.md                         # Guion minuto a minuto para la defensa oral en clase
    ├── diagram_architecture.png                         # Diagrama de Arquitectura Cloud-Native
    ├── diagram_resilience.png                           # Diagrama de Estados del Circuit Breaker & Self-Healing
    └── diagram_costs.png                                # Gráfica de Análisis de Costos Anual (Fuera de Free Tier)
```
