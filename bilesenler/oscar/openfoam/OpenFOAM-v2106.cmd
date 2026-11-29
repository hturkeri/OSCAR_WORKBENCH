@echo off
set "WM_PROJECT=OpenFOAM"
set "WM_PROJECT_VERSION=v2106"
set "WM_PROJECT_DIR=%~dp0."
set "WM_OPTIONS=win64MingwDPInt32Opt"
set "WM_PRECISION_OPTION=DP"
set "WM_LABEL_SIZE=32"
set "WM_MPLIB=MSMPI"
set "FOAM_MPI=msmpi"
set "MSMPI_BIN=%~dp0mpi\bin\"
set "FOAM_ETC=%~dp0etc"
set "FOAM_LIBBIN=%~dp0bin"
set "FOAM_APPBIN=%~dp0bin"
set "FOAM_USER_LIBBIN=%~dp0bin"
set "FOAM_USER_APPBIN=%~dp0bin"
set "PATH=%~dp0bin;%~dp0mpi\bin;%PATH%"
if "%~1"=="" (
  cmd /k
  exit /b
)
%*
