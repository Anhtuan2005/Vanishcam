@echo off
setlocal
cd /d "%~dp0\.."
if not exist ".venv-local\Scripts\python.exe" (
  echo Run AVVIA_LOCALE.bat once to create the local Python environment.
  pause
  exit /b 1
)
echo Downloading pinned local person and session-verification models. No camera images are sent.
if not exist "local_app\models\rtmdet-ins_tiny_640x640_top20.onnx" (
  ".venv-local\Scripts\python.exe" -m pip install "onnx==1.17.0"
  if errorlevel 1 exit /b 1
)
".venv-local\Scripts\python.exe" -B -c "from local_app.model_assets import install_model; install_model()"
if errorlevel 1 exit /b 1
".venv-local\Scripts\python.exe" -B -c "from local_app.identity_assets import install_models; install_models()"
if errorlevel 1 exit /b 1
".venv-local\Scripts\python.exe" -B -c "from local_app.pose_assets import install_pose; install_pose()"
if errorlevel 1 exit /b 1
echo Model checksums verified. Ready to run VanishCam.
exit /b 0
