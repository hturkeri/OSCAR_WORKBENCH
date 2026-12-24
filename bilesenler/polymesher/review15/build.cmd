@echo off
cd /d "%~dp0"
call "C:\Program Files (x86)\Microsoft Visual Studio\2022\BuildTools\VC\Auxiliary\Build\vcvars64.bat" >nul
cl /nologo /EHsc /std:c++17 /O2 /MT /openmp /LD src\convex.cpp /Fe:convex.dll

if errorlevel 1 exit /b 1
cl /nologo /EHsc /std:c++17 /O2 /MT /LD src\patch.cpp /Fe:patch.dll
if errorlevel 1 exit /b 1
cl /nologo /EHsc /std:c++17 /O2 /MT /LD src\junction.cpp /Fe:junction.dll

if errorlevel 1 exit /b 1
cl /nologo /EHsc /std:c++17 /O2 /MT /LD src\trace.cpp /Fe:trace.dll
