@echo off
title AegisCloud Sentinel - Plataforma Cloud-Native AWS
echo ==============================================================================
echo   AEGISCLOUD SENTINEL - DESPLIEGUE Y DEMOSTRACION EN VIVO (AWS us-east-1)
echo ==============================================================================
echo.
echo [1/3] Verificando / Desplegando Infraestructura en AWS (DynamoDB, S3, SQS, SNS, Lambda)...
python infra\deploy_aws_infra.py
echo.
echo [2/3] Ejecutando verificacion de Resiliencia...
python tests\resilience_suite.py
echo.
echo [3/3] Iniciando Aplicacion Web Full-Stack en http://127.0.0.1:8050 ...
start http://127.0.0.1:8050
python app.py
pause
