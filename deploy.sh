#!/usr/bin/env bash
# ==============================================================================
# AegisCloud Sentinel - Automated Cloud Infrastructure & App Deployment Script
# Author: Julio Angulo | Proyecto Final AWS (Prof. Victor Hugo Vega Fregoso)
# Rule #1 Compliance: 100% Automated Deployment via Shell + Python Boto3 (No GUI clicks)
# ==============================================================================
set -euo pipefail

echo "=============================================================================="
echo "  AEGISCLOUD SENTINEL - AUTOMATED AWS CLOUD DEPLOYMENT PIPELINE"
echo "=============================================================================="

echo "[1/4] Verificando entorno de Python y dependencias..."
python --version
python -m pip install -r requirements.txt --quiet || true

echo "[2/4] Aprovisionando infraestructura completa en AWS (us-east-1) via Boto3 IaC..."
python infra/deploy_aws_infra.py

echo "[3/4] Ejecutando Suite de Pruebas de Resiliencia y Chaos Engineering..."
python tests/resilience_suite.py

echo "[4/4] Iniciando Servidor Web Full-Stack AegisCloud Sentinel en http://127.0.0.1:8050 ..."
python app.py
