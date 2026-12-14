@echo off
setlocal
cd /d "%~dp0"

set "BUILD_PY=..\.venv-local\Scripts\python.exe"
if not exist "%BUILD_PY%" (
  echo Run AVVIA_LOCALE.bat to create the project environment before building.
  goto :error
)

echo Checking pinned build dependencies...
rem CPU and DirectML wheels share files; migrate only this project's venv.
"%BUILD_PY%" -m pip show onnxruntime >nul 2>nul
if not errorlevel 1 (
  "%BUILD_PY%" -m pip uninstall -y onnxruntime onnxruntime-directml
  if errorlevel 1 goto :error
)
"%BUILD_PY%" -m pip install -r requirements.txt -r requirements-build.txt
if errorlevel 1 goto :error

if not exist "models\gesture_recognizer.task" goto :models
if not exist "models\selfie_segmenter_landscape.tflite" goto :models
goto :build

:models
echo Downloading the required MediaPipe models...
"%BUILD_PY%" -c "from vanish_cam import download_models; download_models()"
if errorlevel 1 goto :error

:build
"%BUILD_PY%" -B -c "from model_assets import install_model; install_model()"
if errorlevel 1 goto :error
"%BUILD_PY%" -B -c "from identity_assets import install_models; install_models()"
if errorlevel 1 goto :error
"%BUILD_PY%" -B -c "from pose_assets import install_pose; install_pose()"
if errorlevel 1 goto :error
"%BUILD_PY%" -m PyInstaller --noconfirm --distpath dist --workpath build VanishCam.spec
if errorlevel 1 goto :error

"dist\VanishCam\VanishCam.exe" --self-test
if errorlevel 1 goto :error
"dist\VanishCam\VanishCam.exe" --ui-self-test
if errorlevel 1 goto :error

echo.
echo Ready: dist\VanishCam\VanishCam.exe
exit /b 0

:error
echo.
echo Build failed. Check the messages above.
pause
exit /b 1
