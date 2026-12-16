@echo off
rem Project-local uv: keeps Python, cache and venv inside this folder.
set "ROOT=%~dp0.."
set "UV_PYTHON_INSTALL_DIR=%ROOT%\.tools\python"
set "UV_CACHE_DIR=%ROOT%\.tools\uv-cache"
set "UV_PYTHON_BIN_DIR=%ROOT%\.tools\bin"
set "UV_PYTHON_PREFERENCE=only-managed"
"%ROOT%\.tools\uv\uv.exe" --project "%ROOT%" %*
