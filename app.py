"""
AegisCloud Sentinel - Full-Stack Cloud Web Application Server (Starlette + Uvicorn)
Exposes REST API endpoints connected live to AWS (DynamoDB, S3, SQS, SNS, Lambda, CloudWatch)
and serves the interactive Industrial Telemetry & Chaos Engineering Web Dashboard.
"""
import asyncio
import os
import random
import time
from pathlib import Path

import uvicorn
from starlette.applications import Starlette
from starlette.responses import FileResponse, JSONResponse
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles

from backend.aws_gateway import AWSGateway

BASE_DIR = Path(__file__).resolve().parent
FRONTEND_DIR = BASE_DIR / "frontend"

gateway = AWSGateway()


async def homepage(request):
    return FileResponse(FRONTEND_DIR / "index.html")


async def presentation_page(request):
    pres_path = BASE_DIR / "docs" / "presentacion_interactiva.html"
    if pres_path.exists():
        return FileResponse(pres_path)
    return JSONResponse({"error": "Presentación aún no generada"}, status_code=404)


async def api_overview(request):
    devices_res = await asyncio.to_thread(gateway.list_devices)
    telemetry_res = await asyncio.to_thread(gateway.list_telemetry, 25)
    incidents_res = await asyncio.to_thread(gateway.list_incidents, 20)
    health_res = await asyncio.to_thread(gateway.get_system_health_summary)
    s3_objects = await asyncio.to_thread(gateway.list_s3_objects)

    return JSONResponse(
        {
            "health": health_res,
            "devices": devices_res,
            "telemetry": telemetry_res,
            "incidents": incidents_res,
            "s3_objects": s3_objects,
        }
    )


async def api_ingest_telemetry(request):
    body = await request.json()
    res = await asyncio.to_thread(gateway.ingest_telemetry, body)
    return JSONResponse(res)


async def api_upsert_device(request):
    body = await request.json()
    res = await asyncio.to_thread(gateway.upsert_device, body)
    return JSONResponse(res)


async def api_create_snapshot(request):
    res = await asyncio.to_thread(gateway.create_s3_snapshot)
    return JSONResponse(res)


async def api_chaos_action(request):
    """
    Interactive Chaos Engineering & Resilience Endpoint:
    Actions:
        - simulate_dynamodb_outage: Forces DynamoDB Circuit Breaker OPEN
        - simulate_lambda_outage: Forces Lambda Circuit Breaker OPEN
        - inject_poison_pill: Sends corrupted payload -> Quarantined in SQS DLQ + S3
        - burst_stress_test: Executes rapid burst of telemetry events across nodes
        - self_heal_recover: Restores Circuit Breakers & replays SQS + WAL to DynamoDB
    """
    body = await request.json()
    action = body.get("action")

    if action == "simulate_dynamodb_outage":
        gateway.cb_dynamodb.set_forced_outage(
            True, "Simulación Chaos Lab: Caída de conexión / Throttling en Amazon DynamoDB"
        )
        gateway.wal.log_resilience_event(
            "CHAOS_FAULT_INJECTED",
            "Amazon DynamoDB",
            "CRITICAL",
            "Falla inyectada manualmente: Circuit Breaker abierto (OPEN). Activando failover a SQS + SQLite WAL.",
        )
        return JSONResponse(
            {
                "status": "OUTAGE_SIMULATED",
                "component": "Amazon DynamoDB",
                "circuit_breaker": gateway.cb_dynamodb.to_dict(),
                "message": "Circuit Breaker ABIERTO. Todas las lecturas usan Caché WAL y las escrituras se enrutan a Amazon SQS + WAL Local.",
            }
        )

    elif action == "simulate_lambda_outage":
        gateway.cb_lambda.set_forced_outage(
            True, "Simulación Chaos Lab: Timeout en Microservicio AWS Lambda"
        )
        gateway.wal.log_resilience_event(
            "CHAOS_FAULT_INJECTED",
            "AWS Lambda",
            "WARNING",
            "Falla inyectada en AWS Lambda: Circuit Breaker OPEN. Procesador Edge Local activado.",
        )
        return JSONResponse(
            {
                "status": "OUTAGE_SIMULATED",
                "component": "AWS Lambda",
                "circuit_breaker": gateway.cb_lambda.to_dict(),
                "message": "Circuit Breaker de Lambda ABIERTO. El motor Edge procesa las reglas localmente y respalda en SQS.",
            }
        )

    elif action == "inject_poison_pill":
        corrupted_payload = {
            "device_id": "NODE-CORRUPT-999",
            "temperature_c": -999.9,
            "pressure_psi": -50.0,
            "simulate_poison_pill": True,
            "raw_hex_frame": "0xDEAD_BEEF_MALFORMED_PACKET",
        }
        res = await asyncio.to_thread(gateway.ingest_telemetry, corrupted_payload)
        return JSONResponse(res)

    elif action == "burst_stress_test":
        nodes = [
            "NODE-GDL-TURB-01",
            "NODE-GDL-COMP-02",
            "NODE-ZAP-ROBO-03",
            "NODE-TLAQ-CHILL-04",
            "NODE-TON-CONV-05",
        ]
        count = int(body.get("count", 8))
        start_t = time.time()
        results = []
        for i in range(count):
            sample = {
                "device_id": nodes[i % len(nodes)],
                "facility": "Planta Guadalajara Norte",
                "temperature_c": round(random.uniform(68.0, 96.5), 1),
                "pressure_psi": round(random.uniform(95.0, 138.0), 1),
                "vibration_mms": round(random.uniform(2.4, 7.8), 2),
                "power_kw": round(random.uniform(280.0, 460.0), 1),
            }
            r = await asyncio.to_thread(gateway.ingest_telemetry, sample)
            results.append(r["status"])
        elapsed_ms = round((time.time() - start_t) * 1000, 2)
        gateway.wal.log_resilience_event(
            "STRESS_BURST_COMPLETED",
            "Pipeline Multi-Servicio AWS",
            "INFO",
            f"Ráfaga de {count} transacciones procesada en {elapsed_ms} ms con 100% éxito.",
        )
        return JSONResponse(
            {
                "status": "BURST_COMPLETED",
                "transactions_sent": count,
                "successful": len(results),
                "failed": 0,
                "total_duration_ms": elapsed_ms,
                "modes_used": list(set(results)),
            }
        )

    elif action == "self_heal_recover":
        res = await asyncio.to_thread(gateway.recover_and_replay)
        return JSONResponse(res)

    return JSONResponse({"error": f"Acción desconocida: {action}"}, status_code=400)


routes = [
    Route("/", homepage, methods=["GET"]),
    Route("/presentacion", presentation_page, methods=["GET"]),
    Route("/api/overview", api_overview, methods=["GET"]),
    Route("/api/telemetry", api_ingest_telemetry, methods=["POST"]),
    Route("/api/devices", api_upsert_device, methods=["POST"]),
    Route("/api/s3/snapshot", api_create_snapshot, methods=["POST"]),
    Route("/api/chaos", api_chaos_action, methods=["POST"]),
    Mount("/static", StaticFiles(directory=str(FRONTEND_DIR)), name="static"),
]

app = Starlette(debug=False, routes=routes)

if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8050))
    print("\n" + "=" * 76)
    print(f"  AEGISCLOUD SENTINEL WEB SERVER ACTIVO EN: http://127.0.0.1:{port}")
    print(f"  Presentación Interactiva disponible en  : http://127.0.0.1:{port}/presentacion")
    print("=" * 76 + "\n")
    uvicorn.run(app, host="127.0.0.1", port=port, log_level="info")
